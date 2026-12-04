# Pip agent fits rigid suspension hangers at both ends

- **Date** 2026-12-04
- **Agent** Pip agent (`fable-lean-v2-gpt-6.2-sol` and its recovery-enabled variants)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

Pip can retrieve a worked build script with `look_up(search="pinned hanger recipe")`. Given an existing main axle and a studded deck anchor, the script slides a cross block along the cable until a stock axle fits between two pinned connectors. It favors a nearly vertical hanger and returns an empty list when the proposed anchor is out of reach. The caller can try another deck stud and repeat the fit on the opposite side.

Build scripts can use `require_joints(*chain)` on any sequence of placement IDs. The checker measures every successive pair after repair. Automatic trimming preserves those placements, and the LDraw export retains precision for inclined shafts.

## Why

A hanger can attach to the deck while its top misses the cable. The bridge can still form one connected model. Checking the full path from main cable to deck catches that open joint.

## Compatibility

The recipe is available under the existing Pip agent IDs. Scripts opt into the additional joint checks when they specify the connections a design needs.

## Results

One local replay applied the recipe at 28 stations across both sides of a 774-piece bridge. The build passed the physical and assembly-order checks with all 252 requested joints seated. Real-part regression tests cover both sides and a deck anchor beyond the cable's reach. The replay used a scripted build with zero paid calls.

## Verification scope

The measurements cover digital geometry. Autonomous recipe selection, production cost, and physical load capacity still need separate evidence.

## Where it lives

- [Hanger fitting recipe](../../backend/fable_agent/recipes/pinned_hanger.py)
- [Required joint checks](../../backend/fable_agent/checks.py)
