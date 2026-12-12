# Pip agent · GPT-6.2 Sol: reinforced Sián and compact rebuild

- **Date** 2026-12-12
- **Agent** Pip agent (`fable-lean-v2-gpt-6.2-sol`)
- **Pull request** [#519](https://github.com/for-real-labs/brickbuilder-ai/pull/519)

## What changed

- A request for a reinforced chassis can select a Sián with 119 restored underframe placements.
- An explicit request for a compact Sián under a compatible piece cap can start from a 393-piece rebuild. Eligible resizes of a saved Sián match its geometry before using the rebuild.
- Pip uses its vehicle workflow to check connectivity, review the render, and replay assembly instructions.

## Why

The compact rebuild gives Pip a measured starting point for a substantial size reduction. The braced donor keeps the exterior while adding measured connections beneath it.

## Results

The experiment recorded five checked full-size variants and five independently checked resizes of 393 pieces each. The reinforced chassis had 3,837 measured connections, up from 3,616 in the stock donor. A separate fresh compact request also passed.

## Verification limits

The published example still uses the stock Sián. The experiment used digital checks. Physical load capacity has yet to be measured.

## Where it lives

- [Vehicle examples](../../backend/fable_agent/examples/vehicles/README.md)
- [Compact Sián geometry](../../backend/fable_agent/examples/sian_scale.py)
- [Regression tests](../../backend/tests/test_pip_sian_chassis.py)
