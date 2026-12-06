# Fable Thorough v2 · GPT-6.2 Sol gains a slatted machinery skylight

- **Date** 2026-12-05
- **Agent** Fable Thorough v2 · GPT-6.2 Sol (`fable-thorough-v2-gpt-6.2-sol`)
- **Pull request** [#491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

The shared vehicle-fitting helper has a 2×2 slatted skylight two plates high. Two grille tiles sit on a contrasting trim plate.

## Why

Pairs of low skylights mark an engine-room roof and leave adjacent deck equipment visible at ship-model scale.

## What stayed the same

The existing fitting styles, model and generation budgets are unchanged. The recipe search and Polar-class example are specific to Pip.

## Results

The shared helper prompt grew by 26 UTF-8 bytes. Real-parts assembly and footprint tests cover the new style in four directions, and checked Pip cutter exports use it.

## Not verified

No paid Thorough v2 generation or physical assembly was tested.

## Where it lives

[Vehicle fittings](../../backend/fable_agent/helpers/fittings.py) and [helper reference](../fable-helpers.md).
