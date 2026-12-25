# Pip Premium uses selected models to rank component studies

- **Date** 2026-12-25
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#640](https://github.com/for-real-labs/brickbuilder-ai/pull/640)

## What changed

When Pip has loaded a complete LDraw reference, component research gives extra weight to matching section names in that file. A partial name match outside the selected models loses weight if there is no supporting subject match. A section named for the opposite position loses the parent model bonus. The winning assembly's parent inventory is available during design of that component.

## Why

In the [parts list experiments](2026-12-25-pip-agent-wheel-placements.md), “lift-off roof and glazing” selected a train car. “Fastback rear deck and louvres” selected the Louvre museum. Those selections made two irrelevant inventories available. The roof in the already loaded Mustang model had just one word in its description.

## What stayed the same

Pip Premium can still select any library assembly or use parts outside the references. The ranking change applies when a whole model is loaded. The agent ID, costs, physical checks, visual review and Pip Standard stay the same.

## Results

Replaying the two saved plans changed seven of 31 section choices. The roof came from the previously loaded Mustang 77262. The deck lid came from a car in 75968, outside the loaded models. The wheel and rear chassis studies moved to 75892. Both front bumper requests found a front bumper on 76897. A rear lighting search moved from a helicopter tail to rear lights on 42088.

## Not verified

These are retrieval results. A third plan that specified McLaren for a front bumper still favored a rear bumper on a McLaren. A relevant inventory cannot guarantee the correct orientation, scale or fit. No physical build or production rollout was performed.

## Where it lives

- [Component search](../../backend/pip_premium/research.py) and [offline regression](../../backend/tests/test_pip_premium_whole_sets.py)
