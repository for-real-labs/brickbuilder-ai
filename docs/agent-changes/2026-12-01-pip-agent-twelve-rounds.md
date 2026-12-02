# Pip agent allows up to 12 rounds

- **Date** 2026-12-01
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#470](https://github.com/for-real-labs/brickbuilder-ai/pull/470)

## What changed

Pip can use up to 12 rounds for a build or edit, up from eight. This gives it up to four more attempts to act on verification feedback.

## Why

A production edit exhausted eight rounds with unresolved verification errors. Allow more repair rounds within the existing $2 model budget and time limits.

## Verification

A local test with a stubbed model exercises the default Pip configuration and publishes on round 12. Real build cost, duration, and publishing rates under the new cap remain to be measured.

## Where it lives

[Pip method defaults](../../backend/fable_agent/app.py) and [agent tests](../../backend/tests/test_fable_agent_assist.py).
