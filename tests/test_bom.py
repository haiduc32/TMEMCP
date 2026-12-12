import asyncio
from decimal import Decimal
import json
from types import SimpleNamespace

from tme_mcp.bom import BomLine, evaluate_bom


class FakeCatalog:
    client = SimpleNamespace(settings=SimpleNamespace(currency="EUR"))

    async def _batch(self, path, identifiers, key, anonymous):
        return [
            {"symbol": "A", "minimal_amount": 2, "multiples": 2, "product_status": []},
            {"symbol": "B", "minimal_amount": None, "multiples": None, "product_status": []},
        ]

    async def prices(self, symbols, anonymous, quantities):
        assert symbols == ["A", "B", "MISSING"]
        assert quantities == [Decimal(4), Decimal(1), Decimal(1)]
        return {
            "items": [
                {"symbol": "A", "stock_quantity": 4, "prices": {
                    "currency": "EUR", "type": "GROSS", "tax": {"rate": 19},
                    "elements": [{"amount": 1, "price": Decimal("0.3")}, {"amount": 4, "price": Decimal("0.1")}]},
                 "deliveries": {"elements": []}},
                {"symbol": "B", "stock_quantity": 0, "prices": {"currency": "EUR", "type": "GROSS", "elements": []}},
            ],
            "retrieved_at": "test", "context": {"pricing_context": "customer_account"},
        }


def test_bom_aggregates_duplicates_preserves_missing_and_exports():
    lines = [
        BomLine(symbol="A", quantity=1, references="R1", notes="=danger"),
        BomLine(symbol="a", quantity=3, references="R2,R3"),
        BomLine(symbol="B", quantity=1),
        BomLine(symbol="MISSING", quantity=1),
    ]
    result = asyncio.run(evaluate_bom(FakeCatalog(), lines, False))
    bom = result["bom"]
    assert [line["unit_price"] for line in bom["lines"][:2]] == ["0.1", "0.1"]
    assert [line["line_estimate"] for line in bom["lines"][:2]] == ["0.1", "0.3"]
    assert bom["priced_subtotal"] == "0.4"
    assert not bom["complete"]
    assert "Insufficient current stock" in " ".join(bom["lines"][2]["issues"])
    assert "Minimum order quantity is unavailable" in bom["lines"][2]["issues"]
    assert "Order quantity multiple is unavailable" in bom["lines"][2]["issues"]
    assert "Product not found" in bom["lines"][3]["issues"]
    assert "'=danger" in result["csv"]
    assert '"R2,R3"' in result["csv"]
    assert json.loads(result["json"]) == bom
