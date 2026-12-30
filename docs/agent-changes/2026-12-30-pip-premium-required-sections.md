# Pip Premium · Required winning sections

- **Date** 2026-12-30
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#667](https://github.com/for-real-labs/brickbuilder-ai/pull/667)

## What changed

Pip chooses up to seven features. Each has a dedicated design call for two alternatives, independent physical checks and a refinement call with the results. A failed refinement can fall back to a passing original. Features without a usable design get a smaller repair attempt if budget remains.

Each passing winner becomes an executable assembly with a movable origin. Every full model candidate must contain the exact parts, colors and relative poses under its own section name. A missing assembly disqualifies the candidate even if the rest of the model passes. If no section passes, the experimental run stops.

## Why

In the [first experiment](2026-12-30-pip-premium-section-trials.md), the three models received the passing miniature designs as examples. None used the new chain command. A wing-root hinge that passed in isolation disappeared from the cicada.

## What stayed the same

The change only affects the experimental local option. Premium keeps its ID, production defaults, per-job budget, construction sandbox, body tolerances and final replay checks.

## Results

Local tests cover section counts, separate proposals and critiques, failed revisions, smaller repairs, translated placement, and rejection after removing, recoloring or moving required pieces.

## Not verified

The digital checks verify the construction and placement. They do not measure real clutch strength, how a person would build the model or whether a hinge moves through its full range under load.

## Where it lives

- [Experimental configuration](../../backend/pip_premium_chatgpt/README.md#experimental-section-trials)
- [Section selection and competition](../../backend/pip_premium_chatgpt/engine/section_trials.py)
- [Assembly functions and geometry check](../../backend/pip_premium_chatgpt/engine/trial_modules.py)
