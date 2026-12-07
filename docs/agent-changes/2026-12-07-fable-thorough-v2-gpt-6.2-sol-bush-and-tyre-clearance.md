# Fable Thorough v2 measures shared axle bushes and tyre bores

- **Date** 2026-12-07
- **Agent** Fable Thorough v2 · GPT-6.2 Sol (`fable-thorough-v2-gpt-6.2-sol`)

## What changed

The shared Technic checker accepts opposing axles that each engage half of a full keyed bush and whose ends have room. A pin tip ending flush with the next hole adds no joint there. Wheel review measures the bore through the tyre before reporting an obstruction.

## Why

Two correctly seated shafts can meet inside a bush. Bodywork inside the opening of a tyre can also clear the rotating tread.

## What stayed the same

Thorough v2 keeps its agent ID and existing planner and repair settings.

## Results

Local tests covered reversed axles, shaft tips occupying the same space, shallow engagement and a crossbar reaching the turning tyre.

## Not verified

A newly generated Thorough v2 model and a physical assembly were outside this run.

## Where it lives

[Technic checks](../../backend/fable_agent/toolkit/technic.py), [wheel review](../../backend/fable_agent/vehicle.py), [related Pip changes](2026-12-07-pip-agent-part-clearance.md).
