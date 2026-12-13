# Pip · Allow 15 failed or canceled builds before the cooldown

- **Date** 2026-12-12
- **Agent** Pip (`pip-agent`). The retry policy is shared by BrickBuilder-funded build agents.
- **Pull request** [#567](https://github.com/for-real-labs/brickbuilder-ai/pull/567)

## What changed

- A rolling 24-hour cooldown applies after 15 failed or canceled builds and edits. Pending builds reserve space within that threshold.
- A private database allowlist can exempt specific authenticated accounts from the retry cooldown.
- API messages and telemetry report the limit supplied by the database. The viewer localizes both the old and new thresholds.

## Why

Several failed edits could pause AI editing while a customer was still troubleshooting a model.

## Other admission rules

The exemption applies to retry cooldown admission. Credits, capacity, concurrent builds, and one Verify attempt per draft use their existing checks.

## Results

Database tests cover the threshold, exception scope, and unrelated admission checks. API and frontend tests cover the retry message and localized reset time.

## Where it lives

- `supabase/migrations/20261212233000_generation_retry_limit_15.sql`
- `backend/src/utils/generation_retry_guard.py`
