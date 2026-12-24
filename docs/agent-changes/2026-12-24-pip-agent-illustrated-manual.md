# Pip Premium builds separate modules and prints illustrated placement guides

- **Date** 2026-12-24
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#636](https://github.com/for-real-labs/brickbuilder-ai/pull/636)

## What changed

- Premium can align a rigid section on two measured studs. It reports large modules carried on one stud, compares estimated plastic mass with the ground footprint, and identifies parts that block each other's insertion. The first two warnings are advisory.
- The planner tries separate builds for named components and small branches, verifying the sequence and attachment path before using them. Short bearing walls are sampled symmetrically.
- Premium's PDF export prints illustrated parts trays, arrows along the insertion axes, boxed close-ups, turn cues, separate builds and attachment steps. The final inventory counts physical placements once. Illustrations use the packed part geometry.

## Why

The previous planner could describe a large locked core without identifying the two obstructing pieces. A possible insertion sequence could still leave a heavy feature free to swivel. Builders also needed to see a module in isolation and then locate it on the larger model.

## What stayed the same

This extends the [independent assembly work](2026-12-23-pip-agent-independent-assembly.md) before its first release. The agent ID, model, budget and pricing stay the same. Standard and other agents retain their original booklets.

## Results

Three local trials used the earlier version of this branch. One published 1,931 pieces in 8 turns (about 6.3 minutes and $1.05). One stopped at its token limit after 11 turns (5.9 minutes and $1.16). A connection failure interrupted turn 9 on the third (6 minutes and $1.16 recorded through turn 8). The interrupted call's charge is unknown.

After manual revisions, three designs with 881, 1,567 and 1,950 pieces passed digital checks. Their printed sequences had 621, 584 and 1,172 steps, including 48, 42 and 51 assembly mounts. The revised designs kept their detailed outlines. A two-point mount preserved the angle of a large feature to within two degrees. Only the first trial reached publication without intervention.

## Not verified

There was no new paid trial with the final tool changes, production export, physical assembly, strength test or check of commercial part and color combinations. The pose warning estimates mass using uniform material density. The planner does not model fingers or flexible motion.

## Where it lives

- [Studio tools](../../backend/pip_premium/kit.py) and [assembly search](../../backend/pip_premium/assembly/)
- [Premium booklet](../../frontend/src/utils/booklet/premiumManual.ts) and [part illustrations](../../frontend/src/utils/booklet/manualArt.ts)
