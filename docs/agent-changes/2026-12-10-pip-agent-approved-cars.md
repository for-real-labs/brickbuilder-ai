# Pip agent: use approved Brickwith cars and fit curved wheel arches

- **Date:** 2026-12-10
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#540](https://github.com/for-real-labs/brickbuilder-ai/pull/540)

## What changed

Pip can start a named build from 15 additional Brickwith cars. It can repaint eligible body parts in a stocked finish while preserving wheels and glazing. Edited models retain the original author and license.

The wheel-arch recipe demonstrates a molded fender and a brick-built fallback. The clearance checker measures the inside of the 18974 mudguard to distinguish a tire in the opening from one intersecting the crown or sidewall.

## Why

Separate conversion attempts produced multiple versions of the cars. The catalog uses the selected exports and binds each measured accessory mount to its placement in that export.

## What stayed the same

The Mustang continues to use its existing hardtop and workshop instructions. The Sián and Beetle retain their registrations.

## Results

The 15 cars contain 9,245 placements. Each model matches the selected export in parts, colors and poses. All 15 inventories passed the Brickwith stock check. With scripted model replies and the official LDraw library, Pip published all 15 cars locally and replayed 4,422 instruction steps. Tests cover lookup, piece limits, export licensing, accessory mounts and the two fender builds.

## Not verified

No physical assemblies or live paid generations were used for these checks.

## Where it lives

[Vehicle catalog](../../backend/fable_agent/examples/vehicles/catalog-cars.json) · [Wheel-arch recipe](../../backend/fable_agent/recipes/wheel_arch.md) · [Vehicle regressions](../../backend/tests/test_pip_full_vehicle.py)
