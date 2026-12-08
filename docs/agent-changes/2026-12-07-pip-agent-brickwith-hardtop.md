# Pip agent · Start classic Mustang builds from a verified Brickwith hardtop

**December 7, 2026 · Pip agent (`pip-agent`)** · [PR #505](https://github.com/for-real-labs/brickbuilder-ai/pull/505)

## What changed

Normal classic Mustang requests retrieve a 1,381-piece dark-blue hardtop. All 338 mold/color combinations have Brickwith SKUs. The roof is installed and has its own bench instructions. Two smoke-tinted windscreen pieces form the rear window, with dark-blue quarter panels held by side-stud bricks. The white stripe uses unprinted catalog pieces. The 1,357-piece LEGO source lives in the historical test fixtures.

Sol receives the registered car’s geometry and named sections, chooses the cut and paint, and reviews the edited car. Pip reads the bench directions, insertion paths and temporary holds directly from the registered MPD. It resolves requested paint colors and validates the edited instructions before publication. Saved runs include the starter filename and SHA-256.

## Why

The earlier path applied supplier and fit repairs while converting the LEGO hardtop. The complete roof, rear glass and fittings also needed catalog equivalents and a verified installation sequence. Preparing and checking the intact hardtop makes it usable for closed-roof requests and provides a complete starting point for conversions.

## Compatibility

The build uses the existing Pip agent ID, Sol and the PR #502 assembly checker. New single-model Sol Mustang requests and catalog vehicle conversions share a 40¢ per-run ceiling across calls. Other web requests keep their configured budgets. The classic vehicle year filter still applies. Previously saved convertible exports matched their installed pieces against the new source, including a blue convertible and a two-seat, flush-hood edit.

## Results

The hardtop passed the digital road-vehicle checks and replayed 1,481 motions in 1,463 viewer steps. Reversing its final roof installation was rejected because the studs could not seat along that direction. The official November 2026 LDraw library represents some axle ends with a separate bevel and cross-profile barrel. Pip measures one-ended shafts from their closed profile root to that bevel. With the updated library the complete hardtop passed again.

Two fresh local app requests for “red convertible Mustang” selected the same catalog MPD. The first removed 55 pieces and finished with 1,326. The second removed 51 and finished with 1,330. Both repainted 339 pieces. The first cost 8.1243¢ and the second cost 6.00851¢. Each cost covers three model calls at the application’s rates using reported tokens, including cache usage. Named-model retrieval, the SKU check and replay run locally.

## Verification limits

The hardtop retains eight Technic advisories about rotating bearings and axle retention. Hand clearance, physical tolerances and steering under load require a physical build.

## Where it lives

- [Registered hardtop and source attribution](../../backend/fable_agent/examples/vehicles/README.md)
- [Catalog vehicle edits and assembly](../../backend/fable_agent/examples/vehicle_workshop.py)
- [Donor and replay regression tests](../../backend/tests/test_pip_full_vehicle.py)
