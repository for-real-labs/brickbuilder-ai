# Pip Premium ChatGPT · Brickwith parts and colors

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)
- **Pull request** [#654](https://github.com/for-real-labs/brickbuilder-ai/pull/654)

## What changed

- Pip checks each physical part and color against the same Brickwith CSV as Pip Standard. It uses only LDraw IDs with workshop connection profiles. The site checks the expanded model again before accepting it.
- Existing design commands can build a footprint from several stocked pieces. For example, a row of panes supports the windshield measurement, and pairs of narrower brackets carry the side panels. Unsupported printed decorations use plain trim.
- The eight measured builds and their section indices, previews, inventories and lessons have been refreshed together. The Standard importer and the new study checks reject unavailable stock. Some public donor studies are excerpts with unavailable details omitted. The archive keeps the donor attribution.
- The engine still retrieves a model, sections and methods separately. The actual parts and their colors are checked before assembly replay and export.

## Why

The old palette used observed set inventories. Thirty-seven part IDs in that vocabulary had no direct match in the supplier catalog. Simple swaps exposed disconnected panels, weak brackets, a blocked claw and a windshield measurement that depended on a single part ID. A teal wing tie also split into loose pieces. The replacement construction keeps that plate intact in an available finish.

## What stayed the same

Pip Standard, Current Pip Premium and the separate Claude version retain their existing behavior. This change keeps the workshop's agent ID, model selection, spending limit, retrieval algorithm, visual refinement and assembly acceptance criteria. Previously saved customer files are unchanged.

## Results

- All 60,029 placements in the searchable archives passed the Pip Standard part and color check. All 1,082 search IDs remain, including 73 models, 386 sections, 481 techniques and 142 catalog studies. The changed text of 114 records will use new embedding cache keys.
- Three offline searches with saved feature lists for a lakehouse, A-frame and coupe returned the same model, section, technique and catalog reference IDs as the prior version. The two workshop coupe programs each won their own geometry-only comparison.
- Twenty local exports passed assembly replay and had no reported weak links. These included the ten workshop examples, five additional vehicle studies and five local exercises. The parts CSVs and supplier import files matched the 16,105 exported placements. The seven car builds also passed the opening hood checks. The Mustang retains its projecting arches and has plain trim in place of the printed badge. Its part count rose from 934 to 980.
- Across front, side, rear, top and oblique projections of the fifteen main builds, a taller substitute for the pheasant crown stood out. A lower green assembly raised its side-view silhouette overlap with the original from 85.35% to 98.74%. A stocked printed round tile preserves the eye highlights.
- The first full run with the geometry library passed 361 checks. A follow-up test protects the height and color of the small bird crown. The Linux-only system call filter test skipped on macOS. No model calls or AI credits were used.

## Not verified

These were digital tests. No physical kits were ordered or assembled. No paid generation or production release was run for this comparison. Search results can change when a query names a retired part or when a model chooses between candidates.

## Where it lives

- [Workshop palette and assemblies](../../backend/pip_premium_chatgpt/engine/brickwith.py)
- [Part profiles and finishes](../../backend/pip_premium_chatgpt/engine/parts.py)
- [Stocked studies](../../backend/pip_premium_chatgpt/reference/)
- [Importer](../../backend/scripts/build_pip_portfolio.py) and [retrieval and replay tests](../../backend/tests/test_workshop_portfolio.py)
