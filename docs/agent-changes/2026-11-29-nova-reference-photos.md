# Nova accepts up to four reference photos

- **Date** 2026-11-29
- **Agent** Nova (`nova`)
- **Pull request** [#443](https://github.com/for-real-labs/brickbuilder-ai/pull/443)

## What changed

Nova receives up to four photos in the same message as the full written brief.

## Why

Multiple views show details that a single photo misses.

## What stayed the same

Nova continues to use the selected provider and existing session rules. Parts limits and publication checks continue to apply.

## Results

Automated tests exercise request handling. No paid agent runs were used to measure model quality, cost, or turnaround time.

## Not verified

Production builds with customer photos.

## Where it lives

[backend/src/utils/nova_service.py](../../backend/src/utils/nova_service.py)
