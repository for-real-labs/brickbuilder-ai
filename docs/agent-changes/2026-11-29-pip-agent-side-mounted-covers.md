# Pip agent instruction order for side-mounted plates and tiles

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#438](https://github.com/for-real-labs/brickbuilder-ai/pull/438)

## What changed

Pip runs the check when it reviews the placements from its build script. All Pip model choices use this planner. A plate that spans several sideways studded pieces waits for its backing. If a backing piece can only attach through the plate, the viewer marks the small group to assemble first. A tile spanning two plates waits for both. Stud joints that depend on each other get separate steps unless they belong to an explicit assembly.

## Why

A connected sequence could cover an arc before it was installed or tile over a missing round plate.

## What stayed the same

The planner uses the existing part placements and the five-piece step limit.

## Results

A regression exercises the publication planner with a loose backing piece, two side-mounted covers and a spanning face tile.

## Not verified

Stud directions cover the motion at the connection. Other parts can obstruct that motion along its path. Physical assembly was not tested.

## Where it lives

- [Agent instruction planner](../../backend/fable_agent/sequence.py)
- [Stud mounting rules](../../backend/fable_agent/stud_order.py)
