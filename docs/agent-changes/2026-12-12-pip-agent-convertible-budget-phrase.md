# Pip agent: find approved starters with “with less than” piece limits

- **Date:** 2026-12-12
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#564](https://github.com/for-real-labs/brickbuilder-ai/pull/564)

## What changed

Pip strips the conjunction or preposition introducing a recognized piece budget before matching the requested subject. “Red convertible car with less than 500 pieces” resolves to the approved 183-piece Vintage Car with a 499-piece cap.

## Why

The budget was parsed correctly, but the remaining word “with” prevented the approved-car selector from recognizing the short description.

## Results

A local integration test uses that exact prompt, publishes the approved donor without changing its placements, and verifies its exported instruction replay.

## Where it lives

[Budget parsing](../../backend/src/utils/prompt_parts_limit.py) · [Vehicle regressions](../../backend/tests/test_pip_full_vehicle.py)
