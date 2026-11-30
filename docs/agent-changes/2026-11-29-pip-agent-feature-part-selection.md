# Pip agent chooses parts for defining features before building

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#447](https://github.com/for-real-labs/brickbuilder-ai/pull/447)

## What changed

- Before scripting, Pip identifies the defining features and plans the shape, orientation, and mount for each.
- Pip uses stocked parts suited to those features and adapts relevant construction techniques when examples are available. The first render is a chance to correct awkward approximations.

## Why

For short requests, it was easy to fill familiar shapes with rectangular plates and tiles before considering pieces suited to the subject's outline or joints.

## Build configuration

Pip keeps its agent ID. The guidance works with the existing catalog, examples, and lookup tool.

## Results

A unit test covers the design guidance in the Lean v2 prompt.

## Not verified

No live generation was run for this change.

## Where it lives

- [Pip system prompt](../../backend/fable_agent/prompts.py)
