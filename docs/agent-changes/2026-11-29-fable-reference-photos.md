# Fable accepts up to four reference photos

- **Date** 2026-11-29
- **Agent** Fable (`fable`)
- **Pull request** [#443](https://github.com/for-real-labs/brickbuilder-ai/pull/443)

## What changed

Fable receives up to four distinct photos alongside the written brief. The request tells the agent to use the photos together and follow written changes and preferences. Other builders can start a Pip fork of completed Fable geometry.

## Why

Multiple views show details that a single photo misses. The written brief can specify differences from the photographed subject.

## What stayed the same

Owned edits continue in the original Fable variant with their saved design. Verification and credit costs continue to apply.

## Results

Automated tests exercise request handling. No paid agent runs were used to measure model quality, cost, or turnaround time.

## Not verified

Production builds with customer photos.

## Where it lives

[backend/fable_agent/app.py](../../backend/fable_agent/app.py)
