# Pip Premium ChatGPT · Multi-axis assemblies

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)
- **Pull request** [661](https://github.com/for-real-labs/brickbuilder-ai/pull/661)

## What changed

- Pip recognizes a ball attached through a bar or axle and checks the connected assembly in each part’s local frame.
- It checks 47 registered relative poses against both meshes. It probes lateral grip and limits permitted mesh crossings to measured connector regions during engagement. Withdrawal beyond engagement uses a continuous sweep.
- Placement cues identify the actual joint partners.

## Why

A single reference mount per part could not describe the seated figure’s neck and hip. Rebuilding around simpler connections changed its silhouette.

## What stayed the same

The agent keeps its ID. Builds without these compound joints keep the prior analysis path. The supplier catalog, portfolio example and pricing are unchanged.

## Results

Revision 20 did not pass. In one adapted reconstruction of Nick Lever’s design, 516 pieces formed one component with 562 stud connections and 77 mechanical connections. Pip replayed 515 joins with 24 subassemblies and reported no weak links. The revised figure retains its seated pose with visible changes to the hands, rod and dog. The local catalog matched 198 part and color combinations.

## Not verified

No physical load, snap force, live build, AI cost or timing measurement. Engagement samples are spaced half an LDraw unit apart. The fit checks apply to the registered poses only.

## Where it lives

- [Assembly analysis](../../backend/pip_premium_chatgpt/engine/articulated.py)
- [Engagement checks](../../backend/pip_premium_chatgpt/engine/engagement.py)
- [Regression tests](../../backend/tests/test_workshop_articulated.py)
