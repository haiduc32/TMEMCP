"""Catalog operations and API-specific request construction."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from .client import TMEClient, TMEError


class ParameterFilter(BaseModel):
    id: int = Field(gt=0, description="TME parameter ID from search facets")
    values: list[int] = Field(min_length=1, description="TME value IDs from search facets")


def json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    return value


def checked_names(names: list[str]) -> list[str]:
    if not names or len(names) > 500:
        raise ValueError("Provide between 1 and 500 identifiers")
    cleaned = [name.strip() for name in names]
    if any(not name for name in cleaned):
        raise ValueError("Identifiers cannot be blank")
    return cleaned


def elements(data: dict[str, Any]) -> list[Any]:
    result = data.get("elements")
    if not isinstance(result, list):
        raise TMEError("TME returned an unexpected elements structure")
    return result


class Catalog:
    def __init__(self, client: TMEClient):
        self.client = client

    def context(self, anonymous: bool) -> dict[str, str]:
        return {
            "pricing_context": "anonymous" if anonymous else "customer_account",
            "requested_country": self.client.settings.country,
            "requested_currency": self.client.settings.currency,
            "country_note": (
                "The account country applies to customer-context requests; "
                "use anonymous context for a different country."
            ),
        }

    async def _get(
        self, path: str, params: list[tuple[str, Any]], anonymous: bool
    ) -> dict[str, Any]:
        return await self.client.get(
            path, [*params, ("country", self.client.settings.country)], anonymous=anonymous
        )

    async def _batch(
        self, path: str, identifiers: list[str], key: str, anonymous: bool,
        extra: list[tuple[str, Any]] | None = None,
    ) -> list[Any]:
        output: list[Any] = []
        for start in range(0, len(identifiers), 50):
            batch = identifiers[start : start + 50]
            params = [(key, value) for value in batch]
            output.extend(elements(await self._get(path, params + (extra or []), anonymous)))
        return output

    async def categories(
        self, root_category_id: int | None, manufacturer_id: int | None, anonymous: bool
    ) -> dict[str, Any]:
        params = []
        if root_category_id is not None:
            params.append(("root_category_id", root_category_id))
        if manufacturer_id is not None:
            params.append(("manufacturer_id", manufacturer_id))
        return json_safe(await self._get("/products/categories/list", params, anonymous))

    async def manufacturers(self, category_id: int | None, anonymous: bool) -> dict[str, Any]:
        params = [("category_id", category_id)] if category_id is not None else []
        return json_safe(await self._get("/products/manufacturers", params, anonymous))

    async def search(
        self, phrase: str | None, category_id: int | None, manufacturer_id: int | None,
        filters: list[ParameterFilter], page: int, limit: int, anonymous: bool,
        in_stock: bool = False,
    ) -> dict[str, Any]:
        if phrase is not None:
            phrase = phrase.strip()
            if not 2 <= len(phrase) <= 40:
                raise ValueError("Search phrase must contain 2 to 40 characters")
        if not phrase and category_id is None:
            raise ValueError("Provide a search phrase or category ID")
        if page < 1 or not 1 <= limit <= 100:
            raise ValueError("Page must be positive and limit must be between 1 and 100")
        params: list[tuple[str, Any]] = [
            ("scope[]", "products"), ("scope[]", "parameters"), ("scope[]", "counters"),
            ("page", page), ("limit", limit),
        ]
        if phrase:
            params.append(("phrase", phrase))
        if category_id is not None:
            params.append(("category_id", category_id))
        if manufacturer_id is not None:
            params.append(("manufacturer_id", manufacturer_id))
        if in_stock:
            params.append(("filter[in_stock]", "true"))
        for index, item in enumerate(filters):
            params.append((f"parameters[{index}][id]", item.id))
            params.extend((f"parameters[{index}][values][]", value) for value in item.values)
        data = await self._get("/products/search", params, anonymous)
        return json_safe({"match_type": "broad_tme_search", "context": self.context(anonymous), **data})

    async def lookup(
        self, identifiers: list[str], mode: Literal["symbol", "manufacturer_part_number"],
        anonymous: bool,
    ) -> dict[str, Any]:
        identifiers = checked_names(identifiers)
        if mode not in ("symbol", "manufacturer_part_number"):
            raise ValueError("Invalid lookup mode")
        key = "symbols[]" if mode == "symbol" else "mpns[]"
        products = await self._batch("/products", identifiers, key, anonymous)
        def matches(identifier: str, product: Any) -> bool:
            if not isinstance(product, dict):
                return False
            values = [product.get("symbol")] if mode == "symbol" else product.get("manufacturer_symbols", [])
            return isinstance(values, list) and any(
                isinstance(value, str) and value.casefold() == identifier.casefold() for value in values
            )
        return json_safe({
            "match_type": "exact",
            "matches": [
                {"identifier": identifier, "products": [p for p in products if matches(identifier, p)]}
                for identifier in identifiers
            ],
            "context": self.context(anonymous),
        })

    async def details(self, symbols: list[str], anonymous: bool) -> dict[str, Any]:
        symbols = checked_names(symbols)
        unique = list(dict.fromkeys(symbols))
        products = await self._batch("/products", unique, "symbols[]", anonymous)
        parameters = await self._batch("/products/parameters", unique, "symbols[]", anonymous)
        files = await self._batch("/products/files", unique, "symbols[]", anonymous)
        product_map = {p["symbol"].casefold(): p for p in products if isinstance(p, dict) and isinstance(p.get("symbol"), str)}
        parameter_map = {p["symbol"].casefold(): p for p in parameters if isinstance(p, dict) and isinstance(p.get("symbol"), str)}
        file_map = {p["symbol"].casefold(): p for p in files if isinstance(p, dict) and isinstance(p.get("symbol"), str)}
        return json_safe({
            "items": [
                {"requested_symbol": symbol, "product": product_map.get(symbol.casefold()),
                 "parameters": parameter_map.get(symbol.casefold()), "files": file_map.get(symbol.casefold())}
                for symbol in symbols
            ],
            "context": self.context(anonymous),
        })

    async def suggestions(
        self, symbol: str, kind: Literal["similar", "related"], anonymous: bool
    ) -> dict[str, Any]:
        symbol = checked_names([symbol])[0]
        if kind not in ("similar", "related"):
            raise ValueError("Kind must be similar or related")
        data = await self._get(f"/products/{kind}", [("symbol", symbol)], anonymous)
        return json_safe({
            "symbol": symbol, "kind": kind, "suggestions": elements(data),
            "notice": (
                "Similar products are unverified alternatives; check all critical specifications."
                if kind == "similar" else "Related products can be accessories, not alternatives."
            ),
        })

    async def prices(
        self, symbols: list[str], anonymous: bool,
        quantities: list[Decimal] | None = None,
    ) -> dict[str, Any]:
        symbols = checked_names(symbols)
        if quantities is not None and (len(quantities) != len(symbols) or any(q <= 0 for q in quantities)):
            raise ValueError("Provide one positive quantity per symbol")
        output = []
        for start in range(0, len(symbols), 50):
            part = symbols[start : start + 50]
            params: list[tuple[str, Any]] = [
                *(("symbols[]", symbol) for symbol in part),
                ("scope[]", "prices"), ("scope[]", "stock"),
                ("currency", self.client.settings.currency),
            ]
            if quantities is not None:
                params.append(("scope[]", "delivery"))
                params.extend(("amounts[]", str(q)) for q in quantities[start : start + 50])
            output.extend(elements(await self._get("/products/data", params, anonymous)))
        found = {item["symbol"].casefold() for item in output if isinstance(item, dict) and isinstance(item.get("symbol"), str)}
        return {
            "items": output,
            "missing_symbols": [s for s in symbols if s.casefold() not in found],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "context": self.context(anonymous),
            "notice": "Prices and stock can change; stock is not reserved and checkout may include additional charges.",
        }
