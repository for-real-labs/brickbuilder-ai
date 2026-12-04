# Fable preserves checked joint geometry in LDraw exports

- **Date** 2026-12-04
- **Agent** Fable methods using the shared LDraw writer
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

The LDraw writer serializes each checked position and rotation component with enough digits to recover its value when the file is opened again. Integral numbers keep their compact representation.

## Why

Rounding a shaft and a matching bore to four decimal places could move their axes out of measured alignment in the exported file.

## Results and scope

A regression test round-trips a rotated placement through the shared writer. The bridge replay documents the effect on a full model. Agent IDs and existing files retain their existing meaning. The paid replays used Pip.

- [Pip bridge replay results](2026-12-04-pip-agent-fitted-edit-replays.md)
- [Shared LDraw writer](../../backend/fable_agent/kit.py)
