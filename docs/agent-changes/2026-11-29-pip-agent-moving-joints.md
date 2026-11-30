# Pip agent plans defining movements before building

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#447](https://github.com/for-real-labs/brickbuilder-ai/pull/447)

## What changed

Pip identifies where the subject naturally moves, then plans the joint, its two attachment points, and the space around it before building the rest of the model. This applies even when the reference shows the subject at rest. The prompt gives examples for insect wings, doors, and crane booms.

## Why

A build can read clearly in a render with a fixed connection. Early joint planning makes it easier to build motion into the model while there is still room for both mounts.

## Build configuration

Pip keeps its agent ID and uses the existing parts catalog and build checks.

## Results

One local Pip run for “a cicada” published a freestanding, 169-piece build in seven rounds at an estimated AI cost of $0.25. Jev supplied a hinged dragonfly reference. The finished build used two seated 3679/3680 turntables at the wing roots. The digital checks passed with the wings folded and at sampled outward rotations of 15°, 30°, 45°, 60°, and 90°.

## Not verified

Physical assembly, clearance between the sampled poses, and durability were not tested.

## Where it lives

- [Pip system prompt](../../backend/fable_agent/prompts.py)
- [Prompt tests](../../backend/tests/test_fable_agent_assist.py)
