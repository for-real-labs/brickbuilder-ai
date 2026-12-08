# Pip agent checks vehicle clearance and insertion separately

- **Date** 2026-12-07
- **Agent** Pip agent (`pip-agent`)
- **Status** Tested locally

## What changed

Pip uses its coarse boxes to find possible collisions. It then bounds the complete LDraw surface in columns along three axes. It clears a pair only when the two pieces cannot occupy a common cell. The test includes studs, contained pieces and open seams. Missing part references, insufficient geometric detail and unexamined candidates remain unresolved. Each review examines up to 512 candidates with this test.

Automatic repair now requires measured material intersection before trimming a plate or tile. Pip also checks the installation order when uncertain clearances are the only geometry errors. The planner checks the swept space for an underside insertion and recognizes a closed axle hole that would need to slide sideways onto an installed axle while engaging a measured stud.

## Why

On a 1,332-piece Mustang convertible, the previous broad test reported 456 overlaps. In a separate local calculation, BrickLink Studio collision boxes cleared all 407 candidate pairs for which both sets of boxes were available. The remaining 49 lacked usable Studio boxes.

## Results

The revised Pip checker cleared 219 candidates and kept 237 unresolved. Studio covered 200 of those 237 and found clearance in all 200. Across the whole final model, Studio boxes were available for 1,201 of 1,332 placements and gave zero intersecting pairs. These measurements use two different geometry representations.

A separate replay of the 502-step file used explicitly matched stud centers, earlier steps and Studio boxes. Of 1,000 covered placements with a single measured stud direction, 71 met an earlier obstacle along the last four LDraw units of a straight approach. The replay excludes motion inside a printed step and pieces without sufficient data. At steps 93 and 457, Pip’s new closed-axle rule independently identified a brick that could not slide over its installed axle while also engaging the earlier studs. The smaller 604-piece and 612-piece control Mustangs both passed.

The tests used local geometry and incurred no AI generation charges.

## Scope and verification

The change keeps the existing agent ID. The new checks apply to Pip runs with assembly review. Other builders retain their existing policy. Studio’s proprietary collider files are used only for the independent comparison on the local machine. A physical assembly and a production rollout remain unverified.

## Implementation

See [surface clearance](../../backend/fable_agent/clearance.py), [threaded stud seats](../../backend/fable_agent/threaded_seats.py), [build repair](../../backend/fable_agent/repair.py) and the [regression controls](../../backend/tests/test_pip_surface_clearance.py).
