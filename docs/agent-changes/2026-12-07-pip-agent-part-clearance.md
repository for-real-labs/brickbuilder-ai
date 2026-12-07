# Pip measures part surfaces before trimming a build

- **Date** 2026-12-07
- **Agent** Pip (`pip-agent`)

## What changed

- Pip compares the actual LDraw surfaces of parts whose simplified shapes appear to intersect. A stud can occupy a measured socket. The rest of both bodies still has to clear. Missing geometry and unresolved intersections remain on the report.
- Automatic trimming now requires a measured intersection of solid material.
- A stud probe inside a hollow detail needs a nearby side wall or a matching socket to count as a connection. This also improves how Pip chooses insertion directions.
- The Technic checks measure how much of a shared bush each shaft occupies. Wheel clearance accounts for the hole through the tyre.
- If the first sequence fails, Pip tries two more placement orders and checks each with the same insertion rules.

## Why

On a detailed 1,332-piece car, the original repair trimmed 58 placements and removed 23. Simplified boxes also made the planner infer that some studs entered a nearby bracket in two directions.

## What stayed the same

Pip keeps its agent ID, model selection and Brickwith palette. A build still needs a verified instruction sequence to pass.

## Results

On one local car model the finished assembly passed the geometry, inventory and connectivity checks with all 1,332 placements retained. Two measured axle joints and 454 surface comparisons resolved the original 456 overlap flags. A separate replay of the supplied bench order went from 19 stud-direction conflicts to zero. Tests also exercised parts pushed into each other, a partially seated pin, intersecting shaft ends and an obstructed wheel.

## Not verified

Pip's flat planner could not reproduce the supplied nested sequence. Its connector data describes the articulated steering joint as a fixed seat. The isolated build pipeline ran locally without an AI generation or a physical build.

## Where it lives

[Part clearance](../../backend/fable_agent/clearance.py), [automatic repair](../../backend/fable_agent/repair.py), [sequence planning](../../backend/fable_agent/sequence.py), [regression tests](../../backend/tests/test_pip_surface_clearance.py).
