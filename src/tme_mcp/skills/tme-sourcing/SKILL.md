---
name: tme-sourcing
description: Search TME components thoroughly and prepare BOMs for TME Quick Buy.
---

# TME sourcing and Quick Buy

## Search

- For a broad component search, call `search_products` with `limit: 50` and
  examine pages 1 through 10. Keep the phrase, filters, stock and pricing
  context consistent across pages. Stop earlier only when the results are
  exhausted; use the returned counters and results to determine that.
- Report the pages searched and whether further results may exist. Refine the
  search using returned category and parameter facets where useful. Use
  `lookup_products` for exact TME symbols or manufacturer part numbers.
- Check critical specifications, package and datasheets before recommending a
  part or an alternative. Similar products are not necessarily compatible.
  Verify current availability and pricing; stock is not reserved.
- Unless requested otherwise, prefer suitable general-purpose (jelly-bean)
  parts. When a tolerance is unspecified, prefer a typical tolerance suitable
  for the application instead of a more expensive precision option.
- When a reason is identified to choose a different part or tighter tolerance,
  even if not explicitly stated in the requirements, capture that reason in
  the complementary Markdown BOM review.
- When there is not enough information to identify a required part, explicitly
  ask the user for clarification. Do not assume a typical part is suitable
  when critical requirements are unknown; record the item as unresolved until
  clarified.

## BOMs for TME Quick Buy

- Create a CSV with no header row. The first column must be the TME symbol and
  the second column the requested quantity. Additional columns may follow in
  any order; TME Quick Buy does not interpret them.
- `prepare_bom` evaluates stock, prices and order constraints, but its `csv`
  output is a review report with a header, not a ready-to-upload Quick Buy
  file. Build the upload CSV separately from the structured `bom.lines` data
  using a CSV writer, preserving the original symbol and quantity. Do not copy
  spreadsheet-safety prefixes from the review CSV into product symbols.
- Unless the user requests otherwise, also create a complementary Markdown
  BOM review alongside the Quick Buy CSV:
  - Include a `## Selected TME parts` section with this table:

    | References / item | TME symbol | Quantity in CSV | Unit price (EUR gross) | Line total (EUR gross) | Match / caveat |
    |---|---|---:|---:|---:|---|

  - Match symbols and quantities to the CSV. Describe relevant specifications,
    substitutions and caveats, and explain quantity adjustments such as
    minimums, multiples or spares. Use the applicable quantity price break and
    calculate line totals with decimal arithmetic.
  - Include `## Unresolved before the BOM is complete` for unmatched or omitted
    parts, missing information and outstanding compatibility checks. If none
    remain, state that explicitly rather than inventing unresolved items.
  - Identify the source, pricing context and check date, and label partial BOMs
    and estimates. Include an estimated subtotal only when prices are
    comparable; state exclusions such as shipping. Do not label prices as EUR
    gross unless TME returned that currency and tax basis. Mark unavailable
    prices as such; if another currency or tax basis was requested, label the
    price columns accordingly.
- Tell the user to review substitutions, quantities, order constraints, stock
  and prices before manually uploading and ordering. The server does not
  place orders or modify a cart.
