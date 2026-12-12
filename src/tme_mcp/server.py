"""MCP stdio entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
from typing import Any, Literal

from fastmcp import Context, FastMCP, Skill
from fastmcp.skills.provider import SkillCatalogProvider
from mcp.types import ToolAnnotations

from .bom import BomLine, evaluate_bom
from .catalog import Catalog, ParameterFilter, json_safe
from .client import TMEClient
from .config import Settings


@asynccontextmanager
async def lifespan(server: FastMCP) -> AsyncIterator[dict[str, Catalog]]:
    client = TMEClient(Settings.from_env())
    try:
        yield {"catalog": Catalog(client)}
    finally:
        await client.close()


mcp = FastMCP(
    "TME Components",
    lifespan=lifespan,
    providers=[SkillCatalogProvider([Skill.from_package("tme_mcp", "skills/tme-sourcing")])],
    instructions=(
        "Search and compare TME parts; never assume similar parts are compatible. "
        "Prices are estimates, stock is not reserved, and ordering is manual."
    ),
)
logging.getLogger("httpx").setLevel(logging.WARNING)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)


def catalog(ctx: Context) -> Catalog:
    return ctx.lifespan_context["catalog"]


@mcp.tool(annotations=READ_ONLY)
async def list_categories(
    ctx: Context, root_category_id: int | None = None, manufacturer_id: int | None = None,
    anonymous: bool = False,
) -> dict[str, Any]:
    """List TME categories and their IDs. Omit root_category_id for top-level categories."""
    return await catalog(ctx).categories(root_category_id, manufacturer_id, anonymous)


@mcp.tool(annotations=READ_ONLY)
async def list_manufacturers(
    ctx: Context, category_id: int | None = None, anonymous: bool = False,
) -> dict[str, Any]:
    """List TME manufacturer IDs, optionally limited to a category."""
    return await catalog(ctx).manufacturers(category_id, anonymous)


@mcp.tool(annotations=READ_ONLY)
async def search_products(
    ctx: Context, phrase: str | None = None, category_id: int | None = None,
    manufacturer_id: int | None = None, filters: list[ParameterFilter] | None = None,
    page: int = 1, limit: int = 20, in_stock: bool = False, anonymous: bool = False,
) -> dict[str, Any]:
    """Broad TME search by phrase and/or category, optionally using manufacturer and facet IDs.

    If supplied, the phrase must contain 2 to 40 characters after trimming. The returned
    parameters include filter IDs and value IDs. This is not an exact-match or compatibility
    search; use lookup_products for exact identifiers.
    """
    return await catalog(ctx).search(phrase, category_id, manufacturer_id, filters or [], page, limit, anonymous, in_stock)


@mcp.tool(annotations=READ_ONLY)
async def lookup_products(
    ctx: Context, identifiers: list[str], mode: Literal["symbol", "manufacturer_part_number"] = "symbol",
    anonymous: bool = False,
) -> dict[str, Any]:
    """Look up exact TME symbols or manufacturer part numbers; missing matches remain visible."""
    return await catalog(ctx).lookup(identifiers, mode, anonymous)


@mcp.tool(annotations=READ_ONLY)
async def get_product_details(ctx: Context, symbols: list[str], anonymous: bool = False) -> dict[str, Any]:
    """Get product details, specifications, packaging, images and available document links."""
    return await catalog(ctx).details(symbols, anonymous)


@mcp.tool(annotations=READ_ONLY)
async def get_product_suggestions(
    ctx: Context, symbol: str, kind: Literal["similar", "related"] = "similar", anonymous: bool = False,
) -> dict[str, Any]:
    """Find TME's similar candidates or related accessories; similarity does not establish compatibility."""
    return await catalog(ctx).suggestions(symbol, kind, anonymous)


@mcp.tool(annotations=READ_ONLY)
async def get_stock_and_prices(ctx: Context, symbols: list[str], anonymous: bool = False) -> dict[str, Any]:
    """Get current stock and price breaks for TME symbols. Results are not a final quote."""
    return json_safe(await catalog(ctx).prices(symbols, anonymous))


@mcp.tool(annotations=READ_ONLY)
async def prepare_bom(ctx: Context, lines: list[BomLine], anonymous: bool = False) -> dict[str, Any]:
    """Evaluate a BOM against current stock and price breaks; return structured data plus CSV and JSON.

    Lines have symbol, positive quantity, optional references and notes. Duplicate symbols
    are combined when choosing price tiers and checking minimums, multiples and stock.
    The server does not save files, modify a cart, or place orders.
    """
    return await evaluate_bom(catalog(ctx), lines, anonymous)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
