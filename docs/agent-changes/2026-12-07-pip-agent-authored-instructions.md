# Pip agent checks supplied bench instructions and an articulated steering joint

- **Date** December 7, 2026
- **Agent** Pip agent (`pip-agent`)

## What changed

Pip can replay an LDraw guide that supplies insertion directions and bench submodels. It checks each part against the pieces already on its bench, then checks the assembled unit moving onto its parent. It follows staged approaches, temporary supports and retaining steps. A passing guide is exported with its original text, submodels and colors. An imported guide gets enough room for its existing pieces when the request has no explicit piece limit. Generated builds and geometry edits without a matching guide use the existing sequence planner.

Pip measures the ball, drive lugs and neck of the 32494 spindle in the 92906 cup’s coordinate system. This accounts for the joint’s angle, axial position and roll.

## Why

Flattening a guide discarded its mounting order and all its bench work. The steering connector’s fixed orientation also rejected a seated spindle when the two shafts met at an angle.

## Results

The local Brickwith build pipeline accepted all 1,332 pieces and 99 bench mounts in the reference convertible. It verified 1,431 motions grouped into 1,413 steps, including a 31.4° steering fit. The exported LDraw file matched the input byte for byte. In two copies of the full car, Pip rejected a reversed cup entry and a cup rolled 90° out of its slots.

The checks used local part geometry. No new physical assembly, load test or powered steering test was performed.

## Implementation

[Instruction replay](../../backend/fable_agent/authored_guide.py), [insertion clearance](../../backend/fable_agent/guide_reach.py), [steering fit](../../backend/fable_agent/steering_fit.py), [regression tests](../../backend/tests/test_pip_authored_guide.py).
