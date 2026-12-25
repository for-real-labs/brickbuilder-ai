# Pip Premium shows verified wheel placements during design

- **Date** 2026-12-25
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#640](https://github.com/for-real-labs/brickbuilder-ai/pull/640)

## What changed

System studies and `measure_joints` now return `verified_pairs` for relevant rims, tyres, covers and mounts. Each entry gives the exact part numbers, relative position and rotation from the fit checker. Pip sees how to place parts even when they have no ordinary stud or socket. With a stock list, both parts must be available.

## Why

During the [inventory trials](2026-12-25-pip-agent-reference-inventories.md), Pip found a five-spoke face (18978a) but tried to fit it 11 LDraw units from the rim center (18976). The measured assembly from set 75892 places it 17 units away. The checker recognized the correct pose, but the joint tool did not expose it.

## What stayed the same

The existing Premium agent uses the same fit rules, stock checks, budget and visual review. No new contact exemptions were added. Pip Standard is unchanged.

## Results

Two local Opus 5.6 High runs used “blue sports car” without a width requirement or saved builders. Both preceded the placement hints.

| Inventories available | Distinct sets | Parts | Insertion steps | Model cost |
|---|---:|---:|---:|---:|
| Three primary sets and two related models | 5 | 216 | 158 | $3.21 |
| Also included the parent sets of all 15 component studies | 15 | 248 | 142 | $3.19 |

Both passed digital checks and visual review. Both used windshield 65632, absent from the original discovery samples. The first substituted star plates for wheel faces. The second found the five-spoke fit on its own.

We replayed the first car's rejected 218-piece draft locally. Applying the returned placement to the four faces moved each 6 LDraw units outward. Four collisions dropped to zero, with one connected assembly and 132 insertion steps. Tests also reconstruct the tyre, cover and axle pin from the returned transforms and keep invalid offsets rejected.

## Not verified

The replay did not receive a new visual review. One generation per inventory configuration cannot establish a quality or cost trend. No physical build or production rollout was performed.

## Where it lives

- [Wheel transforms](../../backend/pip_premium/assembly/wheels.py), [part measurement](../../backend/pip_premium/tools.py) and [system studies](../../backend/pip_premium/systems.py)
- [Regression tests](../../backend/tests/test_pip_premium_assembly.py)
