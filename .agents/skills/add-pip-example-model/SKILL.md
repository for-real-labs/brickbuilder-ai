---
name: add-pip-example-model
description: Add, replace, or register a complete LEGO model as a BrickBuilder Pip starting model or searchable reference. Use for requests to add Pip examples, approved Brickwith donor cars, or curated vehicle starters.
---

# Add a Pip example model

When Jake asks to add a complete validated model for Pip to find and reuse, register it as a **starting model** through the matching existing loader. An example script in `examples/library` supplies guidance for a fresh build. Use that path for reference-only requests, or when also supplying construction guidance.

## Choose the registry

- **Complete cars.** Use `backend/fable_agent/examples/vehicles/catalog-cars.json` and the matching `<set>-brickwith.mpd`. Follow the [approved Vintage Car](../../../backend/fable_agent/examples/vehicles/40448-1-brickwith.mpd) and [vehicle registry notes](../../../backend/fable_agent/examples/vehicles/README.md). Use the existing complete-car editor so Pip loads the approved placements before applying changes.
- **Other complete vehicles.** Inspect `backend/fable_agent/vehicle_models.py` and `backend/fable_agent/data/vehicle_models/` for the existing starting-model registry. Use its type, subject aliases, named sections, and exact piece count. Verify requests reach that loader. For other subjects, check the named starter mechanism under `backend/fable_agent/recipes/` and its eligibility rules before choosing a route.
- **Search references.** Add the build script to `backend/fable_agent/examples/library/`, add its row to `index.jsonl`, and record the source in `SOURCES.md`. Set the actual script character and piece counts. Put additional search terms in `keywords` and check that the example fits the active Pip prompt budget. Use `checked` only for verified examples.

## Register the approved geometry

1. Start with the exact approved export. Preserve the part, color, position, and rotation of every placement. Carry over source attribution and the reuse license. Check exact part/color pairs against Pip's Brickwith catalog and revalidate road geometry and assembly after packaging.
2. For a flat catalog car, include the MPD root and use stable placement comments such as `0 // wheels` and `0 // bodywork`. The approved catalog row carries the title, set ID, piece count, year, source, and visual description. Use `aliases` for specific names, `description_aliases` for intentionally supported short briefs, and `open_top` for a donor that already is a convertible. Give named cars priority over generic descriptions. Register measured fittings only when they have been checked against that exact MPD revision.
3. Use existing loaders rather than adding a new path for an individual model. Inspect the normal dispatch in `backend/fable_agent/app.py`. A match must keep the user's configured and prompt-derived piece limits. The full-car editor applies to eligible new Pip builds on the default Sol model with examples enabled and no selected parts inventory.

## Verify on the build path

- Run the closest tests in `backend/tests/test_pip_full_vehicle.py` or `backend/tests/test_pip_vehicle_models.py`. For a search reference, run the relevant `backend/tests/test_fable_examples.py` tests. Use the official LDraw library for physical checks.
- Exercise the user's exact representative prompt and a version with a realistic piece cap through `start_build`. Assert the expected `vehicle_start` or the relevant starter metadata. Also test rejection below the donor’s count and check that generic wording leaves specific named models selectable.
- For a request the donor already satisfies, use scripted provider replies to verify publication with unchanged part/color/pose data and replayable instructions. An index or keyword test alone only verifies discovery. Compare the asset with the approved export and distinguish simulated provider checks from a live build.
- Record agent behavior changes using the repo's agent-change-log skill. Report what was registered, what prompt reached it, and what was verified.
