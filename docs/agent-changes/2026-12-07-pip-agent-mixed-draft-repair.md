# Pip repairs overlapping pieces and unsupported details during validation

- **Date** 2026-12-07
- **Agent** Pip (`pip-agent`)
- **Pull request** [#507](https://github.com/for-real-labs/brickbuilder-ai/pull/507)

## What changed

Pip reads all the reported collisions and loose groups before choosing a repair. It tries small moves onto measured studs, rearranges pairs of plain bricks within the same footprint, and can add a short same-color plate or post to support a detail. It checks each proposal against the whole model and carries forward only improvements.

When a draft passes on loading or after an AI repair, validation exports the checked build and its instructions immediately, including on the last round. A new build that exhausts its AI rounds or budget without a passing revision also gets one local repair pass before Pip saves the result.

## Why

Two saved drafts had both overlapping and unattached pieces. The previous automatic repair required a diorama recipe and a report containing only unattached pieces. Both drafts reached their six-round limit with the same six collisions. One also needed supports beneath pieces that the instructions could not place.

## What stayed the same

Pip keeps its agent ID, AI budgets, protected sections, inventory limits, and publication checks. Builds with authored instructions or explicitly declared joints keep their existing repair path.

## Results

Two local validation replays used the production parts catalog and checker. Both exported models reopened with a passing assembly plan and the original dimensions. The 413-piece draft finished with 431 pieces and 181 instruction steps. The 421-piece draft finished with 445 pieces and 180 steps. Respectively, 389 and 402 original pieces kept their exact position, orientation, color, and part number. Both validations completed in zero AI building rounds.

## Not verified

The replays were local. There was no signed-in production validation or physical assembly.

## Where it lives

[Draft repair](../../backend/fable_agent/draft_repair.py), [validation workflow](../../backend/fable_agent/app.py), [structural regression tests](../../backend/tests/test_pip_draft_repair.py), and [generation and validation tests](../../backend/tests/test_fable_agent_lean.py).
