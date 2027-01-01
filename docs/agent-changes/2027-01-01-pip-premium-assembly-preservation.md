# Pip Premium · Preserve compatible assemblies and stylized proportions

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#693](https://github.com/for-real-labs/brickbuilder-ai/pull/693)

## What changed

- Favor keeping compatible structures, including long articulated chains. Try recoloring, changing surface details or adjusting existing joints first.
- Show retention counts as information. The reviewer gives compatible source shapes full credit and looks for a specific gain before recommending replacement.

## Why

In the [checkpoint experiments](2027-01-01-pip-premium-checkpoints.md) the builder was encouraged to shorten chains and the reviewer penalized recognizable source shapes. That discouraged reuse even when a stylized assembly worked well.

## What stayed the same

This refines the same experimental workflow and keeps its agent ID. There are no subject-specific rules. Explicit user requirements, uploaded photos, physical checks, export gates and the $2 per-job cap still apply.

## Results

Fresh local worker jobs with live model calls used “a cat” and “a dog” three times each. Both rounds used the reviewed Medieval Dragon. The comparison is against the last six checkpoint experiments before this change.

| Round | Long cat tails | Mean retained neck pieces | Mean pieces | Mean turns | Mean time | Total spend |
|---|---:|---:|---:|---:|---:|---:|
| Previous | 1/3 | 23 | 427 | 8.5 | 5m 48s | $8.14 |
| Updated | 3/3 | 45.3 | 465 | 6.5 | 4m 13s | $5.66 |

The new cats kept 71, 71 and 72 of the 83 original tail placements, counting recolors. All six retained long necks. All three dogs had short upright tails, one with a pointed fin. The models looked similar within each subject. The sample is too small to predict future cost or consistency.

All six exports passed digital physical validation, inventory checks, replay and ordered placement and step-direction checks through the BrickBuilder reader. The first, middle and last guide steps opened in a browser. 703 local tests passed.

## Not verified

Physical builds, other subjects and signed-in website generations.

## Where it lives

See `studio.py`, `study_edits.py` and `review.py` in `backend/pip_premium_chatgpt/engine`.
