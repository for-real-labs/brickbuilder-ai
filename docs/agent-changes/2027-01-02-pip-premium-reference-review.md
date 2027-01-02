# Pip Premium · Review the first examples before drafting

- **Date** 2027-01-02
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#704](https://github.com/for-real-labs/brickbuilder-ai/pull/704)

## What changed

New default Premium builds from the web composer skip the preliminary idea offer. After analyzing the brief and selecting its first references, Pip waits for the owner to choose whole models and sections. Each card shows its actual portfolio drawing. Choosing a complete model includes its geometry. A section can also be used independently.

Find more like these repeats local retrieval with the brief, selected examples and target features, excluding earlier results. Earlier choices stay selected. New suggestions start unchecked. Users can start with nothing selected. Once confirmed, the worker continues without a second approval during revisions.

## Why

The earlier prompt showed possible ideas before the builder made its own selection. Users needed to see and change the actual references before Pip wrote a build script.

## What stayed the same

Standard, alternate engines, edits and unattended clients keep their workflows. Credit pricing and mechanical checks are unchanged. The initial analysis still runs before approval. The worker stays allocated during the review, which expires after 15 minutes without starting construction.

## Results

Offline tests exercised the worker handoff, a second search, section-only approval, declining everything, authorization, stale submissions and expiry. Browser component tests checked the admin composer and the selection dialog. No paid build was run.

## Not verified

Live generation quality and behavior under concurrent review load remain unmeasured.

## Where it lives

See `frontend/src/components/ReferenceReview.tsx`, `backend/src/requests/reference_review.py` and `backend/pip_premium_chatgpt/engine/reference_review.py`.
