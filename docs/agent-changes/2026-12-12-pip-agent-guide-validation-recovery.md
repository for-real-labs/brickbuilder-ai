# Pip · Replay edited assembly guides and keep a draft validation slot

- **Date** 2026-12-12
- **Agent** Pip (`pip-agent`)
- **Pull request** [#566](https://github.com/for-real-labs/brickbuilder-ai/pull/566)

## What changed

- Pip tries the previous assembly guide after a small edit. It keeps the original bench assemblies and checks every step against the current placements.
- Verify can use the owner's earlier completed guide for an older flat draft. When a single edited bench lost its mounting points, Verify can restore that bench and its missing hardware while preserving edits elsewhere.
- The build cooldown allows one eligible draft validation per account in a rolling 24-hour window. A failed recovery does not extend the ordinary cooldown.

## Why

A localized edit could invalidate the source guide and force Pip to find a new assembly order for the entire model. The resulting build failure could also block the owner's first Verify request through the account-wide retry limit.

## Existing checks

Assembly replay still requires measured mounts, compatible insertion directions, and clear paths. Verify still uses the existing credit, concurrency, capacity, and per-draft limits. Pip keeps its existing agent ID.

## Results

A local replay of a large edited vehicle draft published a recovered model with 1,407 checked instruction steps and no model calls. One fresh run of the corresponding edit published in two Pip rounds and used $0.42 in provider calls. PostgreSQL tests covered the recovery slot, one attempt per draft, and the unchanged five-failure cooldown for ordinary builds.

The signed-in production Verify flow is pending rollout.

## Where it lives

- `backend/fable_agent/guide_edits.py`
- `backend/src/requests/fableToBricks.py`
- `supabase/migrations/20261212230000_pip_validation_retry_slot.sql`
