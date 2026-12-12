import asyncio
import hashlib
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from fastmcp.skills.client import SkillsClientExtension
import pytest


ROOT = Path(__file__).resolve().parents[1]


async def exercise_stdio(env, live=False):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tme_mcp.server"],
        env={**os.environ, **env, "PYTHONPATH": str(ROOT / "src")},
        cwd=str(ROOT),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert {"search_products", "lookup_products", "get_product_details", "get_stock_and_prices", "prepare_bom"} <= {tool.name for tool in tools.tools}
            result = await session.call_tool("search_products", {"phrase": "x"})
            assert result.is_error
            if not live:
                return
            search = await session.call_tool("search_products", {"phrase": "LM358", "limit": 2})
            assert not search.is_error
            assert search.structured_content["match_type"] == "broad_tme_search"
            available = await session.call_tool("search_products", {"phrase": "LM358", "in_stock": True})
            assert not available.is_error
            assert available.structured_content["counters"]["count"] <= search.structured_content["counters"]["count"]
            facets = search.structured_content["parameters"]["elements"]
            usable = next((f for f in facets if f.get("values")), None)
            if usable:
                filtered = await session.call_tool("search_products", {
                    "phrase": "LM358",
                    "filters": [{"id": usable["id"], "values": [usable["values"][0]["id"]]}],
                })
                assert not filtered.is_error
            categories = await session.call_tool("list_categories", {})
            assert not categories.is_error
            assert categories.structured_content["elements"]
            manufacturers = await session.call_tool("list_manufacturers", {})
            assert not manufacturers.is_error
            exact = await session.call_tool("lookup_products", {"identifiers": ["1N4007-DIO", "NOTEXIST99999999"]})
            assert not exact.is_error
            assert exact.structured_content["matches"][0]["products"]
            assert exact.structured_content["matches"][1]["products"] == []
            mpn = await session.call_tool("lookup_products", {"identifiers": ["1N4007"], "mode": "manufacturer_part_number"})
            assert not mpn.is_error
            assert mpn.structured_content["matches"][0]["products"]
            details = await session.call_tool("get_product_details", {"symbols": ["1N4007-DIO"]})
            assert not details.is_error
            assert details.structured_content["items"][0]["product"]["symbol"] == "1N4007-DIO"
            for kind in ("similar", "related"):
                suggestions = await session.call_tool("get_product_suggestions", {"symbol": "1N4007-DIO", "kind": kind})
                assert not suggestions.is_error
                assert suggestions.structured_content["kind"] == kind
            quote = await session.call_tool("get_stock_and_prices", {"symbols": ["1N4007-DIO"]})
            assert not quote.is_error
            assert quote.structured_content["items"][0]["symbol"] == "1N4007-DIO"
            bom = await session.call_tool("prepare_bom", {"lines": [
                {"symbol": "1N4007-DIO", "quantity": "10", "references": "D1-D10"},
                {"symbol": "NOTEXIST99999999", "quantity": "1"},
            ]})
            assert not bom.is_error
            assert bom.structured_content["bom"]["lines"][0]["symbol"] == "1N4007-DIO"
            assert "Product not found" in bom.structured_content["bom"]["lines"][1]["issues"]
            assert "symbol,quantity" in bom.structured_content["csv"]


async def exercise_skill_stdio():
    uri = "skill://tme-sourcing/SKILL.md"
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", "tme_mcp.server"],
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "TME_APP_TOKEN": "dummy",
            "TME_APP_SECRET": "dummy",
            "TME_APP_COUNTRY": "RO",
            "TME_APP_CURRENCY": "EUR",
        },
        cwd=str(ROOT),
    )
    async with Client(transport, extensions=[SkillsClientExtension()]) as client:
        skills = await client.list_skills_mcp()
        skill = next(skill for skill in skills.skills if skill.uri == uri)
        assert skill.frontmatter.name == "tme-sourcing"
        assert (await client.get_skill_mcp(uri)).skill == skill
        contents = await client.read_resource(uri)
        text = contents[0].text
        manifest = skill.resources[0]
        assert manifest.size == len(text.encode("utf-8"))
        assert manifest.digest == "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        assert "pages 1 through 10" in text
        assert "limit: 50" in text
        assert "no header row" in text
        assert "first column must be the TME symbol" in text
        assert "second column the requested quantity" in text


def test_stdio_skill_discovery_and_resource_integrity():
    asyncio.run(exercise_skill_stdio())


def test_search_tool_keeps_schema_and_structured_result(monkeypatch):
    from tme_mcp.catalog import Catalog
    from tme_mcp.server import mcp

    for key, value in {
        "TME_APP_TOKEN": "dummy",
        "TME_APP_SECRET": "dummy",
        "TME_APP_COUNTRY": "RO",
        "TME_APP_CURRENCY": "EUR",
    }.items():
        monkeypatch.setenv(key, value)

    async def fake_get(self, path, params, anonymous):
        assert path == "/products/search"
        assert ("page", 2) in params
        assert ("limit", 50) in params
        assert anonymous
        return {"products": {"elements": [{"symbol": "TEST"}]}, "counters": {"page": 2}}

    monkeypatch.setattr(Catalog, "_get", fake_get)

    async def exercise():
        async with Client(mcp) as client:
            tools = await client.list_tools_mcp()
            search = next(tool for tool in tools.tools if tool.name == "search_products")
            assert "ctx" not in search.input_schema["properties"]
            assert search.annotations.read_only_hint
            result = await client.call_tool_mcp(
                "search_products", {"phrase": "test", "page": 2, "limit": 50, "anonymous": True}
            )
            assert not result.is_error
            assert result.structured_content["products"]["elements"] == [{"symbol": "TEST"}]
            assert result.structured_content["context"]["pricing_context"] == "anonymous"

    asyncio.run(exercise())


def test_stdio_tool_discovery_and_validation():
    asyncio.run(exercise_stdio({
        "TME_APP_TOKEN": "dummy",
        "TME_APP_SECRET": "dummy",
        "TME_APP_COUNTRY": "RO",
        "TME_APP_CURRENCY": "EUR",
    }))


@pytest.mark.skipif(os.environ.get("TME_RUN_LIVE_TESTS") != "1", reason="Live TME test is opt-in")
def test_live_tme_read_only():
    from dotenv import dotenv_values

    values = dotenv_values(ROOT / ".env")
    env = {k: v for k, v in values.items() if k.startswith("TME_APP_") and v is not None}
    asyncio.run(exercise_stdio(env, live=True))
