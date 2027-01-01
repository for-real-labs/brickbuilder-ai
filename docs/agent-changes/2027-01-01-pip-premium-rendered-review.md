# Pip Premium · Review rendered construction directly

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#691](https://github.com/for-real-labs/brickbuilder-ai/pull/691)

## What changed

Removed general polygon requests, comparison overlays, numerical overlap weighting and outline-first revision instructions. The reviewer uses actual views and close-ups to judge recognition, proportions, specialized part use, joints and intentional openings.

## Why

Filling a projected area can conflict with preserving a well-built assembly and the open spaces that give the subject character.

## What stayed the same

Uploaded photos, construction retrieval, assembly checks and export validation remain. The separate road vehicle fitter still uses the car photo profile internally to check wheel placement and body proportions. It supplies rendered views without colored overlays.

## Results

Offline tests cover planning with and without photos, rendered review, candidate ranking and car geometry. The figure fallback test now explicitly exercises the path where direct editing is unavailable.

## Not verified

These tests do not measure subjective improvement or physical strength.

## Where it lives

See `targets.py`, `review.py`, `body_study.py` and `silhouette.py` in `backend/pip_premium_chatgpt/engine`.
