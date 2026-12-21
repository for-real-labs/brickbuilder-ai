# Pip agent accepts optional guidance during validation

- **Date** 2026-12-20
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#620](https://github.com/for-real-labs/brickbuilder-ai/pull/620)

## What changed

Validate opens a prompt where the builder can add a note, up to four reference photos, or both. Guided repairs give Pip a turn to review the request even when a local repair already passed the checks. Blank submissions keep the existing fast path.

## Why

A builder can show which details matter while Pip fixes a connection, without starting a separate edit.

## What stayed the same

The agent ID, credit rules, protected sections, piece limits and final checks stay the same. The current verification report still determines the problems to solve.

## Results

Tests with a simulated model covered text, photos, both and neither. On a locally repaired test draft, guided validation made one model call and blank validation made zero.

## Not verified

No paid generations were submitted to measure cost, speed or repair quality.

## Where it lives

See the [validation dialog](../../frontend/src/components/ValidateDraft.tsx), [request](../../backend/src/api.py), [agent brief](../../backend/pip_agent/app.py) and [publication check](../../backend/pip_agent/lean.py).
