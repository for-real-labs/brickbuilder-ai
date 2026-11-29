# Fable Thorough v2 · GPT-6.2 Sol instruction and vehicle checks

- **Date** 2026-11-29
- **Agent** Fable Thorough v2 · GPT-6.2 Sol (`fable-thorough-v2-gpt-6.2-sol`)
- **Pull request** [#442](https://github.com/for-real-labs/brickbuilder-ai/pull/442)

## What changed

The shared publication checks measure bevelled axles and trolley-wheel clips, enforce Technic seating above 300 measured parts, reject duplicate placements and require support for each building step. A chassis plate can be added from below when its insertion path is clear.

## Why

A replay of wheel regressions with the official parts library exposed a missed axle carrier and a rim ordered at the carrier's position.

## What stayed the same

Thorough v2 keeps its existing model, agent ID and generation settings.

## Results

The shared planner was exercised on the saved truck geometry, four orientations of a complete chassis and the fork's original Technic caddy.

## Not verified

A new model-generated Thorough build and physical assembly were outside this replay.

## Where it lives

[Shared audit and test coverage](2026-11-29-pip-agent-nova-build-audit.md).
