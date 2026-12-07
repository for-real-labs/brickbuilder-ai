# Fable makes the generation part limit optional

- **Date** 2026-12-07
- **Agent** Fable variants

## What changed

A hosted Fable build adds a part-count check when the user supplies a maximum. The builder brief includes the same maximum when it applies.

## Why

A default of 1,000 could reject large designs even when the generation setting was blank.

## What stayed the same

The variant IDs, spending budgets and build checks still apply. The CLI retains its own defaults.

## Results

Local tests cover both an omitted limit and an enforced limit, including a model over 1,000 pieces with the setting omitted.

## Not verified

A signed-in hosted build and paid Fable variants were not exercised.

## Where it lives

- [Fable web entry point](../../backend/src/requests/fableToBricks.py)
- [Model checks](../../backend/fable_agent/checks.py)
