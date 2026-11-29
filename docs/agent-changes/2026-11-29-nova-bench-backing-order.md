# Nova bench assembly order for recessed backing pieces

- **Date** 2026-11-29
- **Agent** Nova
- **Pull request** [#442](https://github.com/for-real-labs/brickbuilder-ai/pull/442)

## What changed

The shared stud planner tests the possible orders for seating up to four loose backing pieces on a cover. The verified order is recorded in the instruction step.

## Why

One mudguard carries a recessed plate. Installing the plate and mudguard in source order at the bench can trap the plate between the cover and the mudguard.

## What stayed the same

Nova uses its existing connector evidence, foundation rules and five-piece limit.

## Results

A shared planner regression exercises the formerly rejected order and verifies the printable assembly.

## Not verified

Physical assembly and a new AI generation were outside this check.

## Where it lives

[Stud planner](../../backend/fable_agent/stud_order.py).
