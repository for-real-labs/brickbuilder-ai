# Pip Premium engineers each construction system before integration

- **Date** 2026-12-25
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#639](https://github.com/for-real-labs/brickbuilder-ai/pull/639)

## What changed

- Opus 5.6 uses high reasoning effort for planning, engineering, integration and review. Each planned system gets its own search and a shared layout with explicit dimensions and interfaces.
- Pip treats a named LDraw subassembly as an editable blueprint. It exposes the original transforms, measured relationships and any parts usable only for shape. Search ranks functional terms, dimensions, colors, stock and parts seen in the example.
- For multi-system jobs, Opus submits separate Python builders. Each runs in a fresh sandbox with inventory, geometry, insertion and preview checks before integration. Separate mounts such as left and right mirrors must join the complete model. Only rechecked functions retained in an approved result qualify for private reuse.
- The checker expands documented rim and tire combinations from the installed parts library. It recognizes specific cover, pin, hub and straight axle fits. The relative position, orientation and insertion direction must match. Other obstructions still count.
- For a disconnected reference, extraction can align loose groups to studs and pin holes. A corrected copy and the translations are available only after it passes both collision grids and insertion planning. The source stays unchanged.
- Opus can replace any portion of the model during revision. The budget governs iterations. Delivery requires an explicit approval based on four views of the candidate and the original request, including any user photos. Unapproved drafts remain separate.

## Why

The earlier experiment concentrated design work on one feature. The wheel from set 75892 also exposed two gaps. The source prefixed a rim and tire shortcut with the set number, and the checker treated the tire as rigid during insertion. This made a useful reference appear unusable.

## What stayed the same

The Premium option, credits, Standard edits, two sword presets and private storage controls remain. The default model allowance in this branch is $4 per generation. Provider, context, stock and user limits apply. No external visual benchmark is used. A downloaded set or a generated script cannot grant a new collision exemption.

## Results

Local trials used high-effort Opus 5.6 throughout. Costs estimate model usage and exclude local compute.

- One staged red car run used 17 calls, about 15 minutes 40 seconds and $3.15 across planning, prototyping and integration. The wheel checks changed between stages. All 18 systems were retained. The approved 638-piece coupe had 914 joined pairs, 359 steps and no collisions detected at either resolution.
- A separate car started before those changes. The four-view reviewer rejected its improvised projecting spokes. After 32 calls and 19 minutes 19 seconds the $3.96 run ended without approval.
- A directed retry from the first rejected 584-piece draft supplied updated fit guidance and explicitly requested real rims and tires. It took another 10 calls, 5 minutes 38 seconds and $1.07. The approved 489-piece car used four 56145 rims and 44309 tires, with a revised roof and lights. It had 676 joined pairs and 234 steps. This branch shares $3.32 of work with the original run.
- A fresh end-to-end request for a blue car eight studs wide took 24 calls, 14 minutes 37 seconds and $3.12. The first integrated candidate submitted for review passed. All 14 systems remained in the 233-piece result, with 282 joined pairs and 149 steps. Transformed part meshes measured exactly 160 LDraw units across, including mirrors. It used 18977 tires from the reference with 66727 rims on 2458 pin bricks.
- The 75892 wheel went from zero measurable rows to four pieces and three joins. Offset tires, misplaced pins, floating covers, misaligned cross axles and obstructing bricks failed the checks. Rotating the complete assembly preserved its fit.
- After the car runs, a test extracted both nine-piece axle assemblies from the same digital set. One rear pin and both front pins sat one LDraw unit away from their bore axes. Moving the rear wheel group or the front carrier 0.4 mm produced eight verified joints and nine steps per assembly. The uncorrected copies still failed.

## Not verified

No physical assembly, clutch strength, wheel motion or production rollout was tested. A directed retry also changed the prompt, so its result cannot isolate the effect of the checker. The sample is too small to predict cost or approval rates across subjects.

## Where it lives

[Workflow](../../backend/pip_premium/refinement.py) · [System prototypes](../../backend/pip_premium/systems.py) · [Reference measurements](../../backend/pip_premium/research.py) · [Part search](../../backend/pip_premium/catalog.py) · [Wheel fits](../../backend/pip_premium/assembly/wheels.py) · [Run guide](../../backend/pip_premium/README.md)
