# Pip agent — Validate shared drafts in your own history

- **Date** 2026-12-05
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#489](https://github.com/for-real-labs/brickbuilder-ai/pull/489)

## What changed

- Validate on a shared draft starts an independent model in the viewer’s account. Its history links back to the exact draft selected for validation.
- Each account has its own validation attempt and retries. The standard 20-credit charge applies to the account that starts the repair.

## Why

Anyone with a link could view a saved unverified draft. They now have the same way to work on a copy that the shared model editor provides.

## What stayed the same

Pip uses the saved checker report to target the repair. A creator who validates their own draft gets a new revision in the same model history.

## Results

Regression tests exercise account isolation, repeat requests, retries, and the link to the original draft. AI cost and build quality were outside the measurements for this change.

## Not verified

The tests use a fixture in place of a paid production validation run.

## Where it lives

- [Pip validation](../../backend/src/requests/fableToBricks.py)
- [Generation storage and ownership](../../backend/src/utils/generation_storage.py)
- [Version history](../../backend/src/requests/getGenerationsByImage.py)
