# Project guide

Python 3.11+ read-only MCP server using TME API v2 over stdio. See `README.md` for setup, configuration, and tool usage.

It helps AI agents sourcing parts for electronics projects: search TME's catalog, inspect specifications and datasheets, check availability and pricing, find candidate alternatives, and prepare a bill of materials for manual ordering. Alternative suitability and final purchasing decisions remain with the user.

- `src/tme_mcp/server.py`: MCP tools and server lifecycle.
- `src/tme_mcp/client.py`: OAuth, HTTP requests, rate limits, and errors.
- `src/tme_mcp/catalog.py`: search, product details, availability, and pricing.
- `src/tme_mcp/bom.py`: stateless BOM evaluation and CSV/JSON export.
- `tests/`: mocked API tests and MCP stdio tests.

Run tests on Windows with `.\.venv\Scripts\python.exe -m pytest -q`. Live read-only tests are opt-in via `TME_RUN_LIVE_TESTS=1` and use `.env`; see the README.

Keep stdout reserved for MCP, credentials out of logs and committed files, and TME requests within documented limits. The local VS Code MCP configuration uses input prompts; the server reads environment variables. Preserve explicit customer/anonymous pricing context, decimal price calculations, and warnings that alternatives, stock, and prices require review. Cart writes and ordering are not supported.
