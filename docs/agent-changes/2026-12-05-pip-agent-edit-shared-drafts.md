# Pip: Keep editing available on shared drafts

- **Date:** 2026-12-05
- **Agent:** Pip (`pip-agent`)
- **Pull request:** [#495](https://github.com/for-real-labs/brickbuilder-ai/pull/495)

## What changed

- Shared unverified drafts have the standard edit form, including after a failed validation.
- Editing a shared draft starts a separate model from the geometry visible in the viewer. The new model links to that exact source in its edit history.

## Why

Once a validation attempt ends, viewers still need a way to change the design. A regular edit starts from the draft and uses the editor's own account.

## What stayed the same

Pip keeps its current agent ID, build checks, and credit policy. The source draft still has one validation attempt across all viewers.

## Results

Tests exercise the edit form after validation, separate edit history, and the permissions on draft sources.

## Not verified

The tests mock the build agent. They do not measure the quality or cost of a live model edit.

## Where it lives

- `frontend/src/components/LandingModelWorkspace.tsx`
- `backend/src/requests/fableToBricks.py`
- `supabase/migrations/20261205220000_pip_draft_edit_forks.sql`
