# Supplier parts restrictions and pricing

Pip builds with the Brickwith parts catalog. The runtime checks part and color availability, and the supplier catalog supplies pricing for BrickBuilder orders.

## Source and refresh

Brickwith publishes an [official Studio palette](https://www.brickwith.com/en/about/help/article/how-do-i-reference-your-part-library-in-a-design-application-like-studio).
Its March 2026 file contains 36,912 part/color entries. No documented developer
API was found. Its public storefront uses anonymous read endpoints:

- `POST https://server.brickwith.com/medusa_api/store_v2/part_main/find_list`
  with `sql_category=getTotal` or `getList`.
- `POST https://server.brickwith.com/medusa_api/store_v2/part_main/find_map_array`
  with `spu_code_array` and `part_sub_len` for complete color variants.

These POSTs read catalog data; they do not create carts, orders or accounts.
Color references come from the JSON embedded in a public product page. The
refresh script reads this data without executing downloaded scripts.

Run from the repository root:

```sh
python backend/scripts/refresh_brickwith_catalog.py
```

Commit the resulting `backend/src/data/brickwith_parts.csv` and
`brickwith_parts.metadata.json`, then deploy the API. Refresh is an explicit
operation, so normal generation and price requests make no supplier network
calls. Metadata records fetch time, sources, counts and a SHA-256 digest. The
script verifies the total product count, unique SKUs, complete variants, valid
prices and unambiguous LDraw mappings before replacing the existing CSV.
Undocumented endpoint or schema changes stop the refresh.

The October 7, 2026 snapshot includes 1,721 products and 41,664 variants. Of these,
36,374 map to exact LDraw part/color pairs. The remaining 5,290 variants retain
their SKU, price and weight in the CSV but cannot authorize a generation. This
includes Gobricks-only molds/colors and sample items without official mappings.
Only the storefront's canonical LDraw part IDs are used; no approximate mold,
alias or color substitutions are inferred from a similar name or RGB value.

## Catalog in use

Pip receives the available part and color pairs from BrickBuilder. Supplier prices
and weights remain in the backend. When a build uses a finite parts inventory,
Pip also checks its placements against the available counts.

## Cost estimates

Both `/getPrice` and `/estimatePrice` now use exact part/color prices from the
selected snapshot for every generation mode. `/getPrice` retains color in its
breakdown and uses actual supplier weights instead of the old generic weights.
The old flat ten-cent fallback and the old 20% estimate markup are removed.
Decimal arithmetic rounds only the final subtotal to cents.

Missing mappings, unavailable combinations and missing pricing information
return HTTP 422 rather than a partial or invented total; missing catalog files
return HTTP 503. Legacy models may therefore have no quote until repaired. The
returned amount is a supplier parts subtotal, excluding shipping, taxes, customer
discounts and quantity-specific promotions. It reflects the recorded snapshot
time, not a live checkout guarantee. The BrickBuilder checkout shipping formula remains in `orderCheckout.ts`/`createCheckoutSession.py` and
consumes this new subtotal; checkout policy should be reviewed separately if a
different retail margin or shipping policy is desired.

## Validation

The backend's supplier-pricing tests cover catalog lookup, exact colors and order
pricing. Pip's real-part tests check that its examples use available parts.
