# Nova instruction order for side-mounted plates and tiles

- **Date** 2026-11-29
- **Agent** Nova (`nova`)
- **Pull request** [#438](https://github.com/for-real-labs/brickbuilder-ai/pull/438)

## What changed

Nova reads the saved MPD and its measured connector frames. A new cache version also rebuilds older Nova instructions when they are opened. A plate that spans several sideways studded pieces waits for its backing. If a backing piece can only attach through the plate, the viewer marks the small group to assemble first. A tile spanning two plates waits for both. Stud joints that depend on each other get separate steps unless they belong to an explicit assembly.

## Why

A connected sequence could cover an arc before it was installed or tile over a missing round plate.

## What stayed the same

The planner uses the existing part placements and the five-piece step limit.

## Results

One saved model was reprocessed from its MPD. All 56 placements matched the original. Eleven reversed ring joints became zero.

## Not verified

Stud directions cover the motion at the connection. Other parts can obstruct that motion along its path. Physical assembly was not tested.

## Where it lives

- [Agent instruction planner](../../backend/nova-service/flatten.py)
- [Stud mounting rules](../../backend/fable_agent/stud_order.py)
