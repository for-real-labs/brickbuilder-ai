# Pip agent refreshes linked parts lists on edit

- **Date** December 17, 2026
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#589](https://github.com/for-real-labs/brickbuilder-ai/pull/589)

## What changed

- Pip reads the current parts, colors, and quantities when a builder starts from a saved parts list or edits a model linked to that list.
- Each generation stores the inventory it used and the list revision. When the previous geometry exceeds the latest inventory, Pip receives a report of the shortages and checks the revised build against the latest list.
- Builders can select a saved list from the edit composer to link an older inventory-based model or change its source list.

## Why

Builders can add, replace, recolor, and change quantities in their lists after generating a design. The next edit can use those changes without discarding the existing model as a starting point.

## Results

Automated checks cover loading a newer list revision, snapshotting the exact inputs, blocking an unavailable list before starting a job, and preserving legacy inventory snapshots. Build cost and output quality were not measured.

## Not verified

A signed-in hosted generation with a changed saved list has not been run.

## Where it lives

[Pip dispatch](../../backend/src/requests/pipToBricks.py) and [inventory snapshots](../../backend/src/utils/saved_parts_inventory.py).
