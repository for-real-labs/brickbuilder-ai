# Pip agent · Lower edit cost and explicit connector options

- **Date** 2026-12-16
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#573](https://github.com/for-real-labs/brickbuilder-ai/pull/573)

## What changed

- Signed-in edits funded with BrickBuilder credits reserve 15 credits. New builds and draft verification reserve 20.
- The ChatGPT and Claude connector accepts requested specialty elements as `part_requirements` and passes them into the build brief. An explicit edit model uses the same account permissions as a model chosen for a new build.

## Why

From November 16 through December 16, recorded provider cost for completed Pip builds had a median of $0.24 across 235 new builds and $0.15 across 376 edits. The 90th percentiles were $0.39 and $0.35. The smaller reservation recognizes the lower typical cost while accounting for the longer edits.

## Validation

PostgreSQL tests verify new-build, revision, fork, verification, and refund accounting. Connector tests verify part requirements and the selected model reach the existing hosted Pip request. Physical part choice remains subject to the generated design and available inventory.

## Where it lives

- `supabase/migrations/20261216000000_pip_edit_credits.sql`
- `backend/src/mcp_server.py`
- `backend/src/requests/fableToBricks.py`
