# Pip Premium keeps the inventory when a possible 3D substitute has weak evidence

- **Date** 2026-12-25
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#640](https://github.com/for-real-labs/brickbuilder-ai/pull/640)

## What changed

If two set titles in the same theme share only one word and both have unmatched terms, Pip looks for supporting overlap in their characteristic parts before supplying a substitute model. The target set keeps its [complete parts list](2026-12-25-pip-agent-reference-inventories.md).

## Why

A lookup for Retro Roller Skate 31148 found its inventory, then offered Pirate Roller Coaster 31084 as a related model. The two titles shared “roller” and their discovery samples had no common shapes.

## What stayed the same

Exact models take priority. The check only applies to whole-model substitutes. Component search, parts outside the references, supplier stock checks and validation remain available. The Premium agent ID, pricing and Pip Standard are unchanged.

## Results

The offline lookup for 31148 now supplies the 84 inventory rows without the roller coaster. A rim search returns four white 56145 rims and a tire search returns four bright pink 44309 tires. Set 8156 returns a complete LDraw model and an inventory with the same wheel shapes in black. The three related Speed Champions examples still resolve for the eight-stud sports car test.

## Not verified

This filter can omit a useful related model when the shared parts are absent from the short discovery samples. Its exact inventory remains available. These are retrieval checks. No new model was generated with this last adjustment and no production rollout was performed.

## Where it lives

- [Related model search](../../backend/pip_premium/whole_models.py) and [offline regression](../../backend/tests/test_pip_premium_whole_sets.py)
