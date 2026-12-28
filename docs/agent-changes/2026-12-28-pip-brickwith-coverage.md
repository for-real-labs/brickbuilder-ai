# Brickwith stock coverage for Pip Standard and Premium

The December 28 public storefront snapshot contains 41,665 SKUs. Eight are
cards, packaging samples or project services. The remaining 41,657 appear in
design search across 1,713 entries. Entries group finishes by canonical part
number when known. Search results expose no prices or supplier order codes.

| Capability | Entries | Finishes across entries |
| --- | ---: | ---: |
| Premium core profile | 201 | 9,500 |
| Premium stud fixture | 555 | 13,969 |
| Premium mechanical fixture | 668 | 13,455 |
| Standard geometry, Premium mount pending | 186 | 2,766 |
| CAD ID without production mesh | 9 | 73 |
| No confirmed CAD mapping | 94 | 1,894 |

[Part-level evidence](2026-12-28-pip-brickwith-coverage.csv) lists search
coverage, stock, mounts and required adapters. A passing fixture verifies one
pose. A finished build still needs a collision, support and assembly check.
The fallback and flagMount paths record unsupported choices for review.
Search-only entries cannot enter a generated kit through the search API.

## Changes since the previous assessment

- Premium uses the exact canonical stock colors. Seven finishes have distinct
  application codes and RGB definitions in the exported LDraw files. Orders
  retain the original SKU. Studio palette coverage is tracked separately.
- The corrected white printed eye, pointed wedge and short-ridge pin are
  available. The pin shares a supplier ID across older palette variants.
  The saved mapping uses 2780. Its tested connection uses a bar and clip.
- Among the previous 218 gaps, 12 meshes were resolved via official part
  keywords and nine via licensed Parts Tracker files. Sixteen of these now
  have a replayed mount. Seven other designs passed a top-stud test that
  distinguishes overhanging studs from material entering the plate. The
  swept collision and transverse engagement checks remain in force.
- The 195 outstanding mapped designs include nine missing production meshes
  and 186 without a validated attachment. Alternative meshes measured for
  research do not authorize production placement.

## Reproduction

Run backend/setup_ldraw.py with the production library before exercising
the physical tests. The supplier snapshot comes from
backend/scripts/refresh_brickwith_catalog.py. Review any changed supplier
references before updating profiles. Run tests/test_workshop_backfill.py
and tests/test_pip_stock_coverage.py with LDRAW_DIR set. Regenerate previews
and names with the frontend generation and parts-list catalog scripts against
the same library. This is a manual backfill with no automatic learning.
