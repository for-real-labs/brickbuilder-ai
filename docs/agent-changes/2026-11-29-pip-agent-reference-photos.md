# Pip agent accepts up to four reference photos

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#443](https://github.com/for-real-labs/brickbuilder-ai/pull/443)

## What changed

Pip receives up to four original views with the complete written brief. A signed-in builder editing a completed model owned by someone else starts a Pip build from the saved public LDraw geometry.

## Why

The previous edit path tried to open the creator’s private build script. Photo prompts also needed to retain the written request and pass through every view.

## What stayed the same

Owned edits keep their saved build script and inventory. Forks have their own revision history. Publication checks and credit costs continue to apply.

## Results

Automated tests exercise request handling. No paid agent runs were used to measure model quality, cost, or turnaround time.

## Not verified

Production builds with customer photos.

## Where it lives

[backend/src/requests/fableToBricks.py](../../backend/src/requests/fableToBricks.py)
