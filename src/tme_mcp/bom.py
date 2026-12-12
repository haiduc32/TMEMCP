"""Stateless BOM evaluation and export."""

import csv
from decimal import Decimal
import io
import json
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .catalog import Catalog, checked_names, json_safe


class BomLine(BaseModel):
    symbol: str = Field(min_length=1)
    quantity: Decimal = Field(gt=0, allow_inf_nan=False)
    references: str = ""
    notes: str = ""

    @field_validator("symbol")
    @classmethod
    def clean_symbol(cls, value: str) -> str:
        return checked_names([value])[0]


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (ValueError, ArithmeticError):
        return None
    return number if number.is_finite() else None


def _csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


async def evaluate_bom(catalog: Catalog, lines: list[BomLine], anonymous: bool) -> dict[str, Any]:
    if not lines or len(lines) > 500:
        raise ValueError("Provide between 1 and 500 BOM lines")

    totals: dict[str, Decimal] = {}
    symbols: dict[str, str] = {}
    for line in lines:
        key = line.symbol.casefold()
        symbols.setdefault(key, line.symbol)
        totals[key] = totals.get(key, Decimal(0)) + line.quantity

    unique = list(symbols.values())
    products = await catalog._batch("/products", unique, "symbols[]", anonymous)
    pricing = await catalog.prices(unique, anonymous, [totals[key] for key in symbols])
    product_map = {
        p["symbol"].casefold(): p for p in products
        if isinstance(p, dict) and isinstance(p.get("symbol"), str)
    }
    price_map = {
        p["symbol"].casefold(): p for p in pricing["items"]
        if isinstance(p, dict) and isinstance(p.get("symbol"), str)
    }

    output = []
    subtotal = Decimal(0)
    bases: set[tuple[str, str]] = set()
    complete = True
    for line in lines:
        key = line.symbol.casefold()
        product = product_map.get(key)
        quote = price_map.get(key)
        issues: list[str] = []
        if product is None:
            issues.append("Product not found")
        requested_total = totals[key]
        if product:
            minimum = _decimal(product.get("minimal_amount"))
            multiple = _decimal(product.get("multiples"))
            if minimum is None or minimum <= 0:
                issues.append("Minimum order quantity is unavailable")
            elif requested_total < minimum:
                issues.append(f"Combined quantity is below the minimum order quantity ({minimum})")
            if multiple is None or multiple <= 0:
                issues.append("Order quantity multiple is unavailable")
            elif requested_total % multiple != 0:
                issues.append(f"Combined quantity is not a multiple of {multiple}")
            status = product.get("product_status", [])
            if isinstance(status, list):
                for code in ("CANNOT_BE_ORDERED", "NOT_IN_OFFER", "PRODUCT_BLOCKED", "ONLY_FOR_SPECIAL_ORDER"):
                    if code in status:
                        issues.append(f"Product status: {code}")
        stock = _decimal(quote.get("stock_quantity")) if quote else None
        if stock is None:
            issues.append("Stock is unavailable or unknown")
        elif stock < requested_total:
            issues.append("Insufficient current stock for the combined quantity")

        prices = quote.get("prices") if quote else None
        prices = prices if isinstance(prices, dict) else {}
        tiers = prices.get("elements", [])
        eligible = []
        if isinstance(tiers, list):
            for tier in tiers:
                if isinstance(tier, dict):
                    amount, price = _decimal(tier.get("amount")), _decimal(tier.get("price"))
                    if amount is not None and price is not None and amount <= requested_total and price >= 0:
                        eligible.append((amount, price, tier.get("special")))
        selected = max(eligible, key=lambda x: x[0]) if eligible else None
        currency, price_type = prices.get("currency"), prices.get("type")
        if isinstance(currency, str) and currency != catalog.client.settings.currency:
            issues.append("Returned currency differs from requested currency")
        line_total = None
        if selected and isinstance(currency, str) and price_type in ("NET", "GROSS"):
            line_total = selected[1] * line.quantity
            subtotal += line_total
            bases.add((currency, price_type))
        else:
            complete = False
            issues.append("No applicable price with currency and tax basis")
        if issues:
            complete = False
        output.append({
            "symbol": line.symbol,
            "quantity": line.quantity,
            "combined_symbol_quantity": requested_total,
            "references": line.references,
            "notes": line.notes,
            "product": product,
            "stock_quantity": stock,
            "deliveries": quote.get("deliveries") if quote else None,
            "unit_price": selected[1] if selected else None,
            "price_break_quantity": selected[0] if selected else None,
            "special_price": selected[2] if selected else None,
            "currency": currency,
            "price_type": price_type,
            "tax": prices.get("tax"),
            "line_estimate": line_total,
            "issues": issues,
        })

    comparable = len(bases) == 1
    safe = json_safe({
        "lines": output,
        "priced_subtotal": subtotal if comparable else None,
        "subtotal_currency": next(iter(bases))[0] if comparable else None,
        "subtotal_price_type": next(iter(bases))[1] if comparable else None,
        "complete": complete and comparable,
        "retrieved_at": pricing["retrieved_at"],
        "context": pricing["context"],
        "notice": (
            "Estimate only; incomplete lines may be omitted from the priced subtotal. "
            "Shipping and other unprovided charges are excluded. Stock is not reserved; "
            "review alternatives and complete the order manually on TME."
        ),
    })
    csv_columns = [
        "symbol", "quantity", "combined_symbol_quantity", "references", "notes",
        "stock_quantity", "unit_price", "price_break_quantity", "currency",
        "price_type", "line_estimate", "issues",
    ]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=csv_columns, lineterminator="\n")
    writer.writeheader()
    for line in safe["lines"]:
        writer.writerow({
            col: _csv_cell("; ".join(line[col]) if col == "issues" else line.get(col))
            for col in csv_columns
        })
    return {
        "bom": safe,
        "csv": buffer.getvalue(),
        "json": json.dumps(safe, ensure_ascii=False, indent=2),
    }
