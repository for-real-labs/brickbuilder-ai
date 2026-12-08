# Pip agent · Convert the Mustang hardtop and edit its seats and hood

**December 7, 2026 · Pip agent (`pip-agent`) · Local integration**

## What changed

Matching Mustang requests now retrieve Ulrich Röder’s 1,357-piece dark-blue 10265-1 hardtop. Sol sees the original car, chooses sections and individual mounts to remove, selects the body color and reviews the result. Both finished Mustang convertibles were removed from the runtime library. The saved generation records its source, edit plan and measured changes.

Pip applies supplier substitutions and fit corrections in the coordinate frame of each retained donor piece. It uses the reviewed bench order and steering installation sequence to assemble that selection. The donor checksum protects against applying those corrections to a different model. Requesting a different cut can retain different mounts.

For removal edits to a recognized Mustang, Pip reads the actual saved export and matches the installed pieces by part and pose. It can remove a rear seat and hood scoop as complete assemblies. On this hood, six longer tiles span the opening at the height of the surrounding stripe. Pip derives their positions from the existing tile edges and validates their color and assembly sequence.

## Why

The previous Mustang library entry already contained a convertible. Repeated red requests could return the completed geometry. Separately, an edit to remove the rear seat and raised scoop deleted their supports while leaving four pieces floating. An early assembly-removal trial passed replay but left an opening in the hood. Comparing the front views exposed it.

## Compatibility

This change keeps the Pip agent ID, Sol model and 40¢ generation ceiling. Saved cars can still be opened and edited. The Mustang uses the authored-instruction and clearance checks from PR #502. Other edits can use Pip’s general editing path.

## Results

Each row is one completed request through the local app endpoint. Costs use reported tokens, including cache reads, cache writes and every model call. Retrieval, rendering, supplier reconciliation and replay run locally.

| Request | Pieces | Supplier SKUs | Viewer steps | Replayed motions | Sol calls | AI cost |
|---|---:|---:|---:|---:|---:|---:|
| red convertible Mustang | 1,330 | 325 | 1,411 | 1,429 | 3 | 7.44¢ |
| make me a red 1967 Ford Mustang convertible | 1,332 | 326 | 1,413 | 1,431 | 3 | 5.27¢ |
| blue 1967 Mustang convertible with white stripes | 1,326 | 325 | 1,407 | 1,425 | 3 | 5.12¢ |
| Two seats and flush hood on a saved 1,332-piece car | 1,293 | 317 | 1,372 | 1,390 | 2 | 0.95¢ |
| Same edit on the newly converted 1,330-piece car | 1,291 | 316 | 1,370 | 1,388 | 2 | 0.98¢ |

The fresh plans selected 68, 66 and 70 donor placements for removal respectively and repainted 340 donor placements each. An independent comparison found 227 dark-blue donor pieces in the blue export with the same mold and pose and bright-blue paint. All 53 white placements matched the red export. The blue steering checks rejected both reversed insertion and a cup rolled 90°. Each final CSV reconciled against the export and supplier SKUs. Each final export passed replay and its guide advanced and reversed in the browser.

## Verification limits

Eight informational Technic findings per car concern rotating bearings and axial retention. Physical hand clearance, tolerances and steering under load still require a physical build. The storefront lookup verifies priced part/color variants and the required quantities in the CSV. It supplies no on-hand unit counts.

## Where it lives

- [Original set, source attribution and workshop data](../../backend/fable_agent/examples/vehicles/README.md)
- [Sol planning and visual review](../../backend/fable_agent/vehicle_edit.py)
- [Stock substitutions, revision matching and bench assembly](../../backend/fable_agent/examples/vehicle_workshop.py)
- [Full-vehicle and revision regressions](../../backend/tests/test_pip_full_vehicle.py)
