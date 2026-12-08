# Fable Thorough v2 · GPT-6.2 Sol adds small vehicle fittings

- **Date** 2026-12-05
- **Agent** Fable Thorough v2 · GPT-6.2 Sol (`fable-thorough-v2-gpt-6.2-sol`)
- **Pull request** [#491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

The shared v2 build kit now offers 15 small vehicle fittings. Each style lists its stud footprint and plate height. Builders can reserve openings for wall louvers or set roof fittings on studs.

## Why

Working vehicles need recognizable hardware on both vertical and horizontal faces. The helper packages constructions used in the repository’s truck and Ocean Explorer examples.

## What stayed the same

The model, budgets and existing helper signatures remain in place. The worked first-draft prompt example is specific to Pip.

## Results

All 15 fitting styles passed the publication checker on a single plate at each of four facings. The tests check the occupied dimensions and the supplier palette. The shared helper list grew by 549 UTF-8 bytes.

## Not verified

No paid Thorough v2 end-to-end generation or production deployment was tested for this change.

## Where it lives

[Fable helpers](../fable-helpers.md) and `backend/fable_agent/helpers/fittings.py`.
