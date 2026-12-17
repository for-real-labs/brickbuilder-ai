# Pip agent: Seat opening window panes and show gaps under loose parts

- **Date** 2026-12-16
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#574](https://github.com/for-real-labs/brickbuilder-ai/pull/574)

## What changed

- Pip uses the upper hinge location specified by LDraw for pane 60603 in frame 60598. It can correct the previous centered placement when the frame and pane have matching orientations and sections and the seat is unambiguous.
- During a repair, Pip can see up to six possible support locations with stud coordinates and gap heights. These suggestions exclude studs on other floating pieces.

## Why

A centered pane could look like it belonged to a frame while the instruction planner found no connection. Loose groups also kept reaching the round limit without a support.

## What stayed the same

The agent keeps its ID, model, round limit and publication checks. The connector data is shared with other builds using the same parts. Suggested supports still need clearance and connection checks.

## Results

One local replay of a rejected 895-piece model passed the physical and assembly checks after correcting 14 panes. The part count stayed the same. Synthetic tests cover rotated frames, ambiguous seats and gaps over loose supports.

## Not verified

No live build or visual review. The effect on production failure rates and AI costs is unknown.

## Where it lives

- `backend/fable_agent/data/shadow/` and `backend/fable_agent/repair.py`
- `backend/fable_agent/detail_support.py` and `backend/fable_agent/tools.py`
