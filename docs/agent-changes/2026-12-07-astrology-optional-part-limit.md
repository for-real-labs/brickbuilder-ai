# Astrology makes the generation part limit optional

- **Date** 2026-12-07
- **Agent** Astrology (`astrology`)

## What changed

A blank generation setting leaves the piece count open. Astrology includes and checks the piece ceiling when the user supplies one. The CLI also accepts an omitted ceiling.

## Why

The default of 1,000 could reject large builds whose requests had no maximum.

## What stayed the same

The agent ID, design grid work limit, inventory validation and connection checks still apply.

## Results

Local tests cover a blank setting, a ceiling extracted from the brief, and disconnected geometry with and without a ceiling.

## Not verified

A signed-in hosted build and paid Astrology runs were not exercised.

## Where it lives

- [Astrology web entry point](../../backend/src/requests/astrologyToBricks.py)
- [Astrology assembly](../../backend/src/astrology/assembly.py)
