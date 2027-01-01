# Pip Premium · Edit the selected assembly through revision

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#690](https://github.com/for-real-labs/brickbuilder-ai/pull/690)

## What changed

A selected, replay-verified whole model takes precedence over independent drafting and motion planning in the Premium workshop. Pip receives the source image, section inventory, measured interfaces and detachable branches. It writes a new Lua edit program for each job. The editor finds single and parallel attachments and tests potential plate extensions in local coordinates. Fit errors report the local coordinates of affected additions.

Pip records the model ID and ordered placement digest and checks them during fitting, revision and export. At least one original connection must survive. Reports include surviving placements by section and total original connections. Automatic reference poses are optional. User requests and uploaded photos remain constraints.

## Why

An offline editing experiment demonstrated that an articulated frame could be transferred. The designer needed to discover the mounts from any selected model and decide how to use them without a hand-authored conversion. The first live experiment also revealed that removing only the tip of a projection could leave a duplicate when the base had two bearings.

## What stayed the same

The Standard engine, pricing, per-run spend ceiling, catalog and validation rules are unchanged. No generated examples or conversion scripts were added to the library. The study drafting limit increased from 26,000 to 40,000 output tokens within the existing job cap after two truncated calls.

## Results

202 targeted backend tests passed. Six live workshop jobs cost $8.13 in total, including a failed generation with two truncated calls. Five produced verified digital builds. No example name, coordinates or prior conversion program were supplied in the test requests.

The final two runs independently chose the reviewed Medieval Dragon. The 439-piece dog kept 115 torso and 173 leg placements and 504 original connections. The 476-piece cat kept 115 torso and 177 leg placements and 568 original connections. Both omitted the wings. The cat needed one fit correction. Both retained their first verified scripts when subsequent revisions failed validation. The runs cost $1.16 and $1.18 respectively.

Replayed the saved assemblies, verified inventory and compared ordered placements and step directions through the BrickBuilder reader. Opened the first, middle and last steps of both guides (345 and 378 steps). The final jobs used the generic review criteria in study-review.json in place of search-image pose requirements.

## Not verified

The neck and tail can still look like the donor. Small pointed leg details survived on the final cat. The connection check prevents a complete rewrite but cannot guarantee the best visual choice or measure strength. Physical builds, live transfer to other subjects and production behavior remain untested.

## Where it lives

See `study_map.py`, `study_edits.py`, `targets.py`, `designer.py`, `review.py` and `pipeline.py` under `backend/pip_premium_chatgpt/engine`. Regression coverage lives in `backend/tests/test_workshop_study_edits.py`.
