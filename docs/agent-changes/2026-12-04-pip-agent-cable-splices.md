# Pip agent joins suspension cable segments

- **Date** 2026-12-04
- **Agent** Pip agent, recovery-enabled Lean v2
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

Pip can retrieve a [cable splice recipe](../../backend/fable_agent/recipes/cable_splice.py) when neighboring main-cable axles meet at a shallow angle in the same plane. Each axle receives a cross block. Two pins and a two-hole Technic liftarm link the blocks. The recipe computes the collar positions from the existing rods, requires a measured connection through every piece, and returns an empty result when the fitting cannot seat fully. The [hanger recipe](../../backend/fable_agent/recipes/pinned_hanger.py) also reminds Pip to check rod-to-rod continuity when it builds a main cable.

## Why

A hanger can support each rod from the deck while leaving a gap at the seam between rods. Checking the local path from one rod to the next distinguishes those cases.

## Verification

Two isolated Sol 6.2 edits started from the same 678-piece model, prompt and reference image. The previous setup verified four joins in seven builder calls for $0.3754. With the splice recipe, Sol tested one fitting, repeated it and finished in three builder calls for $0.0872. These totals include recipe search. The second run had a warm first-call cache. Each export retained all original placements and added 20 pieces. The physical checker found a measured path between the intended rods at each seam. Strength and handling were not tested with physical bricks.

The [real-parts tests](../../backend/tests/test_fable_helpers_real.py) cover both sides, both slope directions and a gap too wide for the link.
