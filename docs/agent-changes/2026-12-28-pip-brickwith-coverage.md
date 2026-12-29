# Brickwith stock coverage for Pip Standard and Premium

The December 28 public storefront snapshot contains 41,665 SKUs. Eight are
cards, packaging samples or project services. The remaining 41,657 appear in
design search across 1,713 entries. Entries group finishes by canonical part
number when known. Search results expose no prices or supplier order codes.

| Capability | Entries | Finishes across entries |
| --- | ---: | ---: |
| Premium core profile | 201 | 9,500 |
| Premium stud fixture | 575 | 14,631 |
| Premium mechanical fixture | 784 | 15,682 |
| Standard geometry, Premium mount pending | 126 | 1,651 |
| CAD ID without production mesh | 1 | 4 |
| No confirmed CAD mapping | 26 | 189 |

[Part-level evidence](2026-12-28-pip-brickwith-coverage.csv) lists search
coverage, stock, mounts and required adapters. A passing fixture verifies one
pose. A finished build still needs a collision, support and assembly check.
The fallback and flagMount paths record unsupported choices for review.
Search-only entries cannot enter a generated kit through the search API.

## Follow-up on the 289 previously unresolved designs

| Original gap | Newly replayed | Geometry only | Search only |
| --- | ---: | ---: | ---: |
| 186 pending mounts | 70 | 116 | 0 |
| 9 missing production meshes | 5 | 3 | 1 |
| 94 missing supplier mappings | 61 | 7 | 26 |

Standard has geometry for 1,686 designs and 41,464 finishes. Premium has a
tested placement for 1,560 designs and 39,813 finishes. The remaining 126
mounts include flexible tires, angled sockets, hinges, window inserts and
other connections without a passing insertion and replay fixture.

The 68 new local product IDs come from matching Brickwith descriptions and
photos to reference geometry or building local models from those dimensions.
They are provisional models. Brickwith supplied no CAD ID for these products.
See [geometry provenance and limitations](../../backend/supplier_parts/README.md).
The visor 11269 still lacks a verified distributable mesh. The other 26
search-only entries include printed sets, electrical parts and special molds.

The fixture generator now checks half-width pin holes, unmarked axle bores,
hollow stems, side-loaded clips, selected pane tabs and matched tire beads.
The clip and tire flex limits are simulation assumptions. Installed meshes
must clear before flex is applied. Fractional offsets require an exact
registered receiver. Standard staggers bonded plate layers at exposed
one-row seams, including the 16 by 55 ice base used by two ship recipes.

## Initial catalog update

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

## Reproduction

Run backend/setup_ldraw.py with the production library before exercising
the physical tests. The supplier snapshot comes from
backend/scripts/refresh_brickwith_catalog.py. Review any changed supplier
references before updating profiles. Run tests/test_workshop_backfill.py
and tests/test_pip_stock_coverage.py with LDRAW_DIR set. Regenerate previews
and names with the frontend generation and parts-list catalog scripts against
the same library. This is a manual backfill with no automatic learning.
