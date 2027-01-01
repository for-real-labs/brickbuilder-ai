# Pip Premium · Keep example search available after a truncated plan

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#689](https://github.com/for-real-labs/brickbuilder-ai/pull/689)

## What changed

- Raised the planning output ceiling to 8,000 tokens for text, image and vehicle requests. The remaining budget can lower the allowance.
- Recover complete features when output ends during a feature list or a later field. Apply the usual checks for feature source and selected images.
- When planning fails entirely, search locally by keywords if the user supplied a text brief. This avoids another paid request for that search.

## Why

A dog plan reached its limit during outline generation. Pip dropped 17 complete features and skipped example lookup.

## What stayed the same

The Premium ID, overall $2 maximum, model rates, example ranking and assembly checks are unchanged. The planner previously requested 5,200 tokens for general builds and 7,600 for vehicles.

## Results

An offline replay of the saved response recovered all 17 features. Keyword search selected the Medieval Dragon and matched face, torso, tail and legs. Tests also cover a partial feature and a response ending before the first complete feature.

## Not verified

No new paid generation. Live search rankings, construction reuse, latency and spend remain unmeasured.

## Where it lives

See `targets.py` and `retrieval.py` in `backend/pip_premium_chatgpt/engine`, and `backend/tests/test_workshop_hybrid.py`.
