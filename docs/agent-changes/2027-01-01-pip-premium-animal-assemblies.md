# Pip Premium · Reuse the reviewed animal assemblies

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#689](https://github.com/for-real-labs/brickbuilder-ai/pull/689)

## What changed

- Animal plans can load the reviewed Medieval Dragon as their editable source even when the species name does not match. The planner prioritizes the torso and legs for corresponding features. This route includes animal photos. More specific reviewed matches can take priority.
- The designer gets measured attachment points for the spine, paws and tilted head. The notes apply only to the measured revision. The new `studyLocal` command places a stocked part relative to an original piece, including when replacing the original. The editor reports source pieces retained per section so a revision can see which assemblies survived.
- When all required sections have matches, skip the optional invention call. For partial matches, direct it to uncovered features.

## Why

An earlier dog build skipped the articulated assembly and improvised rigid legs. Recovering the planner's feature list fixed one source of missed matches. A species name can still differ from every registered model.

## What stayed the same

Pip Standard, the Premium agent ID, pricing, budget limits and physical validation are unchanged. No model or recipe was registered.

## Results

In offline tests with search hits cleared, the designer selected the dragon for a dog, German shepherd, wolf, cat and horse. A local test using the saved dog analysis and a hand-authored editing program retained all 115 torso and 181 of 221 leg placements. The 474-piece dog passed digital assembly replay, inventory and BrickBuilder reader checks. The 376-step guide opened at the first, middle and last steps.

## Not verified

The test program demonstrates feasible assembly transfer. A live provider's design choices, production performance, grip strength and physical assembly remain unverified.

## Where it lives

See `features.py`, `portfolio.py`, `study_edits.py`, `study_tools.py`, `invention.py` and `review.py` in `backend/pip_premium_chatgpt/engine`.
