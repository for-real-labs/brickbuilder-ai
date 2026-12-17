# Pip chooses edit targets from measured connections

- **Date** 2026-12-04
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#480](https://github.com/for-real-labs/brickbuilder-ai/pull/480)

## What changed

Pip edits default to six builder rounds. For general requests such as “make the beams more realistic,” a recipe can now identify a repair from the selected revision’s measured joints. The first round receives a short connection summary. Each round receives the selected section and its repair instruction. Pip evaluates each new user request separately.

The pinned hanger recipe uses this to find repeated assemblies attached to the roadway with no measured contact to the main cables. The same rule format supports other pairs of named anchors. An explicit request for the roadway girders, towers, or paint bypasses the automatic hanger choice. Full builds retain their twelve-round default and the agent keeps its existing ID and delivery checks.

## Why

A six-round bridge edit with a reminder of Pip’s own choice produced roadway girders for $0.2329. The builder completed a physically valid model, but the intended change was to the suspended vertical members.

## Results

In one six-round Sol experiment, all 58 starting hanger assemblies touched the roadway and lacked a measured cable contact. Using that evidence to choose the repair produced a 966-piece bridge for $0.2332 including recipe search. The resulting geometry had 52 hangers connected at both ends, across both sides of the center and end spans. The shortest midspan positions remained open and the original cable runs retained eight axle-retention warnings.

Replaying the six recorded builder actions through the PR reproduced all 966 placements and passed the build checks. The replay used no paid calls. It verifies the implementation against the approved output. Independent model runs can choose different actions. The original experiment had cached input, and one bridge does not establish a production average.

## Where it lives

The [catalogue rule](../../backend/fable_agent/recipes/pinned_hanger.target.json) supplies the words, section names and repair instruction. The [recipe guide](../../backend/fable_agent/recipes/README.md#copy-a-measured-fix) explains how to add another. The [target selection code](../../backend/fable_agent/recipes/_targets.py) measures the selected revision using the existing physical checker.
