# Pip agent and prompt-based inventory selection

- **Date** 2026-12-22
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#627](https://github.com/for-real-labs/brickbuilder-ai/pull/627)

## What changed

For new builds, Pip checks for catalog set numbers, identifiable set names and references to saved parts lists. It combines matched inventories by part, color and copy count. Explicit selections and edits take precedence. Each generation records the original choice and the sources Pip used.

## Why

People describe the sets they own in the prompt and expect those parts to constrain the design.

## What stayed the same

The agent ID, models, pricing, stock validation and piece limits are unchanged. Matching uses rules and database queries without an additional model call.

## Results

Automated tests cover repeated sets, mixed lists, account boundaries and regular builds. No AI builds, costs or render quality measurements.

## Not verified

Free-form language can be ambiguous. Unresolved references can leave a request in regular mode.

## Where it lives

See `backend/src/utils/inventory_routing.py`, `backend/src/requests/pipToBricks.py` and `frontend/src/hooks/useInventorySelection.ts`.
