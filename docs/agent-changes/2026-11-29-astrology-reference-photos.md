# Astrology accepts up to four reference photos

- **Date** 2026-11-29
- **Agent** Astrology (`astrology`)
- **Pull request** [#443](https://github.com/for-real-labs/brickbuilder-ai/pull/443)

## What changed

Astrology includes up to four photos in the written brief. Other builders can start a Pip fork of completed Astrology geometry.

## Why

Multiple views show details that a single photo misses.

## What stayed the same

Owned revisions keep their Astrology design and inventory. Credit costs and verification continue to apply.

## Results

Automated tests exercise request handling. No paid agent runs were used to measure model quality, cost, or turnaround time.

## Not verified

Production builds with customer photos.

## Where it lives

[backend/src/astrology/session.py](../../backend/src/astrology/session.py)
