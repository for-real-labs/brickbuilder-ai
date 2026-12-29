# Brickwith stock coverage for Pip Standard and Premium

The December 28 public storefront snapshot contains 41,665 SKUs. Eight are
cards, packaging samples or project services. The remaining 41,657 appear in
design search across 1,713 entries. Entries group finishes by canonical part
number when known. Search results expose no prices or supplier order codes.

| Capability | Entries | Finishes across entries |
| --- | ---: | ---: |
| Premium core profile | 201 | 9,500 |
| Premium stud fixture | 575 | 14,631 |
| Premium mechanical fixture | 897 | 17,212 |
| Premium foundation | 3 | 24 |
| Gravity-supported display | 9 | 95 |
| Integral assembly | 1 | 2 |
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
| 186 pending mounts | 186 | 0 | 0 |
| 9 missing production meshes | 8 | 0 | 1 |
| 94 missing supplier mappings | 68 | 0 | 26 |

Standard has geometry for 1,686 designs and 41,464 finishes. Premium has a
tested placement for each of those designs. The final 58 each passed saved
assembly replay at four quarter turns. They include 48 mechanical fixtures,
nine gravity-supported displays and one integral windscreen.

The seven display seats check a downward stop and resistance in 16 lateral
directions. The laptop rests on a tile and the pane sits by its tab in a
vertical opening. Keep these nine upright and unloaded. The analysis reports
them separately from clutch connections. It does not simulate tipping or
vibration. The 13756 windscreen goes in with 13760 as one preassembled unit.
The simulation assumes local flex during some insertions, including cockpit
tabs. These are digital placement tests. No physical fit tests were run.

The 68 new local product IDs come from matching Brickwith descriptions and
photos to reference geometry or building local models from those dimensions.
They are provisional models. Brickwith supplied no CAD ID for these products.
See [geometry provenance and limitations](../../backend/supplier_parts/README.md).
The visor 11269 still lacks a verified distributable mesh. The other 26
search-only entries include printed sets, electrical parts and special molds.

The fixture generator now checks half-width pin holes, unmarked axle bores,
hollow stems, side-loaded clips, selected pane tabs and matched tire beads.
The earlier pass added 65 mechanical fixtures and three foundations.
The latter have solid bottoms. Place the core at y=1 and request the
foundation at y=0 beneath it. Its x and z identify a central stud.
The engine rejects elevated or inverted foundations.

The extra mechanical checks cover short axles, paired pins, sliding drawers
and forks, bearings, recessed bar sockets, two sizes of snap socket,
window tabs and tire beads. A fixture establishes one static configuration.
It does not verify steering, loaded rotation, repeated flex or manufacturing
tolerances. The fixture generator models small radial allowances on selected
mating faces. The two ball sizes use up to 0.5 LDU at rest and 0.8 during
entry. Selected tires use up to 0.8 LDU of preload, with separate insertion
limits for local rib compression and overall stretch. These allowances
are simulation assumptions. The rendered parts keep their original geometry.
Mesh signatures, offset, orientation, withdrawal direction and host identity
remain pinned. Other placements still need independent verification.

Standard staggers bonded plate layers at exposed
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
