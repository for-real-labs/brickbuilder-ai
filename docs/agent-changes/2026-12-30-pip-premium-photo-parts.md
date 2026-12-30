# Pip Premium · Photo part predictions and placement counts

- **Date** 2026-12-30
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [669](https://github.com/for-real-labs/brickbuilder-ai/pull/669)

## What changed

An opt-in workshop mode identifies visible shapes from one photo before the designer receives the observations. The detector gets no build brief, instructions or inventory. The designer receives numbered crops, visual descriptions and catalog guidance. Each compiled draft reports exact predicted IDs by section. Second-pass substitutes stay separate.

## Why

A finished render gives little evidence about which predicted pieces reached the model. The new files let reviewers compare those stages directly.

## What stayed the same

The agent ID, site workflow, default prompts, pricing and export checks stay the same. The optional calls count against the workshop budget.

## Results

One photo-guided kingfisher trial cost $1.92 including two photo calls costing $0.24. The draft call took about seven minutes. The detector repeated 15 of 27 earlier photo predictions. Of 33 distinct predictions, 21 matched literal set inventory IDs checked afterward. The 981-piece draft used 16 predicted IDs in 341 placements. It had blocky wings, collisions and a disconnected group. The repair hit its output limit and no model qualified for export.

## Not verified

A shared ID does not establish localization, color, causation or physical fit. No live site test or multi-image benchmark was run.

## Where it lives

See [workshop commands](../../backend/pip_premium_chatgpt/README.md#optional-photo-study-in-the-local-workshop), `engine/photo_parts.py`, `engine/photo_evidence.py` and `tests/test_workshop_photo_parts.py`.
