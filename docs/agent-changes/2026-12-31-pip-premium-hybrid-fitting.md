# Pip Premium · Automatic section fitting and motion checks

- **Date** 2026-12-31
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [681](https://github.com/for-real-labs/brickbuilder-ai/pull/681)

## What changed

- The planner compares rigid structure, shaped stock and possible mechanisms for each feature. The workshop also inspects the actual sections after selection.
- The fitter tests nearby mounts, support plates, compatible bearings from other subjects, socket repairs and complete moving panels. A failed fit keeps the verified original. Balance remains an estimate and no longer disqualifies a model that can be supported during construction.
- Build notes separate offered assemblies from transfers, verified connections and swept loads. LDraw steps carry the approach and preassembly information for the BrickBuilder viewer.

## Why

A mechanically plausible part list could leave a whole section rigid or disconnected. Earlier fitting needed a specific request from the designer. An automatic pass can find a useful interface from a different subject and check it against the complete load.

## What stayed the same

The existing Premium ID, model settings, $2 ceiling, catalogs, Lua sandbox, approval boundary and insertion replay remain in place. The solver makes no AI calls. Visual-only examples cannot supply executable geometry. Pending recipes stay private. Standard is unchanged.

## Results

Six text briefs against main `c04cd2ff1` and the evolving hybrid, with independent repeats and an empty shared recipe snapshot. Keyword retrieval was active. The $32.7035644 total includes failed attempts, all review calls and two early hybrid runs that retained their original selection after a stale worker skipped the final fitting pass. The most expensive generation cost $1.8652316.

| Engine | Eligible | Calls | USD | Minutes per attempt | Ordinary rectangles by piece |
|---|---:|---:|---:|---:|---:|
| Main | 6 of 9 | 70 | 15.8593 | 9.1–11.6 | 64% |
| Hybrid | 10 of 10 | 80 | 16.8443 | 8.3–10.8 | 60% |

| Brief | Main pieces | Hybrid pieces | Observed outcome |
|---|---:|---:|---|
| A scarlet macaw with movable wings | Three failures | 631, 627, 540 | Two hybrid builds moved both wings. The middle one gained two moving 35-piece wings after search prioritization in offline replay. Early variants retained much of a toucan. |
| An ostrich | 298 | 231, 329 | A locking tail moved 22.5°. Another build transferred a tilt mount from a car to the tail tip and moved 30°. |
| A firefighter in full gear | 184 | 167 | Both reused the seated figure and passed four alternate poses. Similar silhouettes and limited novelty. |
| A blue dragonfly with delicate veined wings | 428, 539 | 303, 400 | Four wings moved on the first hybrid and second main. Open plate ribs represented veins. |
| A working yellow dump truck | 593 | 435 | Both beds moved 15°. Full lowering with the prop remains unverified. |
| A classic adjustable green desk lamp | 861 | 906 | Neither demonstrated a complete adjustable arm. Four hybrid end caps rotated. The revised rule rejected these partial fits in offline replay, retaining the 898-piece core. |

Seventeen saved variants also passed offline reconstruction. Controlled fits recovered two failed socket drafts and moved two 32-piece wings on the main ostrich. Local tests replayed exported parts, insertion order, inventory, the frontend instruction parser and standalone guide navigation. These small samples include code changes during testing and unequal repetition. All three main failures came from one subject.

## Not verified

No physical builds, load tests, simultaneous articulation, signed-in deployment or live approval changes. Mesh sampling on ambiguous contacts does not prove continuous travel. No new examples were registered.

## Where it lives

See the [fitting guide](../../backend/pip_premium_chatgpt/ASSEMBLY_EXPERIMENT.md), [opportunity search](../../backend/pip_premium_chatgpt/engine/opportunities.py), [fitter](../../backend/pip_premium_chatgpt/engine/section_fitting.py), [travel checks](../../backend/pip_premium_chatgpt/engine/travel.py) and [regressions](../../backend/tests/test_workshop_section_fitting.py).
