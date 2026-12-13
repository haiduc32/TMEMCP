# TME Components MCP server

Read-only Python MCP server using [TME API v2](https://developers.tme.eu/en/api-doc/v2) over stdio. Search the catalog, inspect specifications and documents, check price breaks and stock, and prepare BOMs for manual ordering.

## Setup

Python 3.11 or later is required. Create and activate both a TME customer account and a developer account, then register an application and generate its API token and application secret. See [TME's setup instructions](https://developers.tme.eu/en/how-to-start).

On Windows, from this directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

The server requires these settings in its process environment:

| Variable | Meaning |
|---|---|
| `TME_APP_TOKEN` | TME application token |
| `TME_APP_SECRET` | TME application secret |
| `TME_APP_COUNTRY` | Two-letter country code, e.g. `RO` |
| `TME_APP_CURRENCY` | Three-letter currency code, e.g. `EUR` |
| `TME_APP_LANGUAGE` | Optional language code; defaults to `en` |

Never commit credentials or paste them into tracked configuration. The server reads process environment variables; it does not automatically load `.env`.

### Build and test a local package

Install [uv](https://docs.astral.sh/uv/) if it is not already available. From the repository root, build a wheel and source archive:

```powershell
# Set the next package version in pyproject.toml first, for example 0.1.1.
uv build --out-dir .\dist
Get-ChildItem .\dist
```

The package version is the `version` field in `pyproject.toml`; `uv build` reads it and uses it in both artifact filenames. Increment it before each build (for example, change `0.1.0` to `0.1.1` for a patch release, `0.2.0` for a backwards-compatible feature release, or `1.0.0` for a major release). The build does not choose or increment versions automatically. Existing files in `.\dist` are not replaced when their filenames have a different version, so select the artifact matching the version you just set.

The wheel includes the `tme-mcp` command and the `tme-sourcing` skill. Run the normal tests as well:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

To try the wheel with `uvx`, point an MCP client at the local wheel instead of the editable `.venv` install. For example, in the VS Code server configuration below, use:

```json
"command": "uvx",
"args": [
  "--from",
  "C:\\path\\to\\TMEMCP\\dist\\tme_mcp-0.1.1-py3-none-any.whl",
  "tme-mcp"
]
```

Replace the path and version with the wheel you built. `uvx` installs the wheel and its dependencies in an isolated environment; the first launch may take a little longer. Keep the existing `env` entries so the server receives your own TME credentials. The server uses stdio, so launch it through an MCP client and verify its tools there; do not invoke a live TME tool unless you intend to make an API request.

### Consumer configuration: VS Code prompts

The workspace's `.vscode\mcp.json` uses **VS Code editor-managed** input prompts and starts the project's Windows `.venv`. Consumers can use the following configuration with the absolute path to their Python executable:

```json
{
  "inputs": [
    { "type": "promptString", "id": "tme-token", "description": "TME application token", "password": true },
    { "type": "promptString", "id": "tme-secret", "description": "TME application secret", "password": true },
    { "type": "promptString", "id": "tme-country", "description": "TME country code (e.g. RO)" },
    { "type": "promptString", "id": "tme-currency", "description": "TME currency code (e.g. EUR)" }
  ],
  "servers": {
    "tme-components": {
      "type": "stdio",
      "command": "C:\\path\\to\\python.exe",
      "args": ["-m", "tme_mcp.server"],
      "env": {
        "TME_APP_TOKEN": "${input:tme-token}",
        "TME_APP_SECRET": "${input:tme-secret}",
        "TME_APP_COUNTRY": "${input:tme-country}",
        "TME_APP_CURRENCY": "${input:tme-currency}"
      }
    }
  }
}
```

VS Code prompts when the server starts, masks the token and secret, and stores the inputs for later use. No `.env` file is required for this setup.

### User-scope configuration

To use the server across workspaces, choose the configuration destination that matches the VS Code chat harness:

- **VS Code editor-managed profile:** run **MCP: Open User Configuration** from the Command Palette, then add the `inputs` and `servers` entries from the prompted configuration above. For a local package test, use the `uvx` command and wheel path shown in [Build and test a local package](#build-and-test-a-local-package). This configuration is associated with the current VS Code profile.
- **Copilot harness (recommended for Copilot sessions):** open **Chat: Open Customizations**, select **MCP Servers** > **Add Server**, and choose **Global** > **Copilot Global**. Its native configuration uses `mcpServers`, not `servers` or `inputs`. A local-wheel entry looks like this:

  ```json
  {
    "mcpServers": {
      "tme-components": {
        "type": "stdio",
        "command": "uvx",
        "args": [
          "--from",
          "C:\\path\\to\\TMEMCP\\dist\\tme_mcp-0.1.0-py3-none-any.whl",
          "tme-mcp"
        ],
        "env": {
          "TME_APP_TOKEN": "${TME_APP_TOKEN}",
          "TME_APP_SECRET": "${TME_APP_SECRET}",
          "TME_APP_COUNTRY": "${TME_APP_COUNTRY}",
          "TME_APP_CURRENCY": "${TME_APP_CURRENCY}"
        }
      }
    }
  }
  ```

  Replace the wheel path and provide those environment variables to the Copilot host before it starts. Native Copilot configuration does not support VS Code's `${input:...}` prompts or read values from VS Code SecretStorage; do not put literal credentials in the JSON file.

### Skills over MCP

The server exposes the `tme-sourcing` skill through the MCP Skills extension
(`skill://tme-sourcing/SKILL.md`). Compatible clients can discover and load it
with their normal skill approval flow. In VS Code, skills over MCP require a
supporting version and the `chat.agentHost.mcpSkills.enabled` setting. The
skill guides broad searches through up to 10 pages of 50 results and explains
how to prepare a headerless TME Quick Buy CSV with a complementary Markdown
BOM review by default.

### GitHub Copilot configuration

VS Code input prompts and `envFile` are editor-managed features; native Copilot configuration supports neither. The prompted configuration above cannot be forwarded to the Copilot harness. Native configuration can use environment-variable references, with values supplied in the host environment. See the [MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration). The server communicates only on stdin/stdout; logs go to stderr.

## Tools and workflows

- `list_categories`, `list_manufacturers`: discover catalog IDs.
- `search_products`: broad name/family search or category/parameter filtering, with an optional in-stock filter. The response includes available facets and value IDs, pagination counters, and matches. Supply returned IDs to refine subsequent searches.
- `lookup_products`: exact TME symbols or manufacturer part numbers. An unmatched identifier remains in the response with an empty product list.
- `get_product_details`: specifications, ordering units and packaging, plus images and documents when available.
- `get_product_suggestions`: TME's `similar` candidates or `related` accessories. Similarity is **not** proof of electrical, mechanical, footprint, or functional compatibility.
- `get_stock_and_prices`: current stock and price breaks for up to 500 input symbols, batched into TME's 50-symbol request limit.
- `prepare_bom`: submit lines such as `{"symbol":"1N4007-DIO","quantity":"10","references":"D1-D10","notes":"rectifier"}`. The tool returns structured results and CSV/JSON text. The agent or user can save the returned text; the server does not create files or maintain BOM state. Duplicate symbols are combined when selecting price breaks and checking stock and order constraints. The CSV is a review report with a header, not a Quick Buy upload file, and prefixes potentially spreadsheet-active cells with an apostrophe. For Quick Buy, create a separate headerless CSV from the structured lines, with TME symbol first and quantity second; additional columns are ignored by TME.

For example, ask an agent to find LM358 parts, compare their package and specifications, inspect stock and quantity prices, then prepare a BOM. For alternatives, verify every critical rating and footprint against the datasheets before ordering.

## Pricing and limitations

Customer-account pricing is the default. Set a tool's `anonymous` argument to `true` for public data or when querying a country other than the account's country. TME applies the account country in customer context; `TME_APP_COUNTRY` is the requested country and is not proof of the account country. Responses identify the context and requested country/currency and retain returned currency and NET/GROSS tax basis. TME validates supported country/currency combinations.

BOM prices are estimates using returned price breaks; stock is not reserved, and shipping and other unprovided charges are excluded. Incomplete lines and ordering constraints are flagged, and a partial subtotal is not a final order total. Prices, availability, discounts, and delivery may change. The agent must review suitability and the user must complete the purchase on TME.

TME's v2 API does not document product-page links, so the server returns TME symbols for manual lookup and any document links TME provides. Cart changes and order placement are not supported. No legacy API or browser automation is used.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The normal suite uses mocked TME responses. To also run opt-in read-only live tests, place the settings in `.env`, then run:

```powershell
$env:TME_RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -q
```

The live test uses the account in `.env`; it does not modify a cart or place an order. Avoid publishing test logs or environment files.
