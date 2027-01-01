# Pip Premium · Pose existing assemblies during revision

- **Date** 2026-12-31
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#689](https://github.com/for-real-labs/brickbuilder-ai/pull/689)

## What changed

The study editor lists alternate joint poses with the far end's before and after coordinates. A `studyRotate` call turns the attached branch about its mount. Overlapping turns and cuts or shifts through the moving branch or bearings are rejected. The compiler checks the complete result.

Revision guidance favors a pose change or local edit first. Replacing a detailed assembly requires a concrete benefit for the user's request and an explanation of how function is retained. Reviewers see mechanical connection counts as context and are asked to discount unrequested poses from automatic references.

## Why

One dragon trial rebuilt ribbed wings as flat panels to match an illustration. The two revisions consumed about 67% of recorded API spend. The original draft won.

## What stayed the same

The agent ID, Pip Standard, budgets, physical validation and final replay requirements are unchanged. Revisions still compete on the requested features.

## Results

One local replay of a saved 711-piece draft rotated two 93-piece wings by 30 degrees and retained 32 pin, 26 clip and 16 ball connections. The alternate pose lowered the wings. No paid model calls were made for this change.

## Not verified

The accepted pose does not establish continuous motion clearance or a higher wing position. Live revision choices and cost savings remain unmeasured.

## Where it lives

See `study_poses.py`, `study_edits.py` and `review.py` under `backend/pip_premium_chatgpt/engine`.
