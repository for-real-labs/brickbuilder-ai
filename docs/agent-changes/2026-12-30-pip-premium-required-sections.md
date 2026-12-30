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

We reused the original photographs, inspections and Premium baselines. Each subject got one experimental run with a $2 ceiling including its inspection. Costs are ledger estimates. Section costs and provider times are included in the experimental totals.

| Subject | Baseline | Required sections | Section calls | Miniatures passed | Winners |
| --- | --- | --- | --- | --- | --- |
| Northern cardinal | $1.60 · 9m32s | $1.93 · 13m40s | $0.52 · 5m25s | 5/18 | 5/5 |
| Periodical cicada | $1.78 · 11m22s | $1.74 · 12m50s | $0.37 · 4m32s | 3/18 | 3/4 |
| Police car | $1.81 · 12m00s | $1.94 · 15m57s | $0.54 · 7m14s | 4/17 | 3/5 |

Pip made 14 design calls, 14 refinement calls and seven recovery calls. All 14 sections had at least two distinct proposed constructions across attempts. Only the grille had two passing candidates. All 11 winners passed standalone assembly replay.

- The 555-piece cardinal draft contained all five winners. Two blocked studs and five detached parts prevented approval. A separate manual correction changed the belly, stand and perch and tied the wing columns into adjacent side studs. The resulting 535-piece model passed replay with all five winners. It is excluded from the score.
- The 490-piece cicada passed final replay with all three winners. Each hinge leaf only supports one orange slope. The wing panels remain fixed. The eye mounts sit behind the visible eyes. The forewing panel trial failed.
- The police car produced a windshield, grille and spotlight. The door panel and wheel arch failed. Both full-model calls exhausted their output tokens on reasoning without returning code. A separate low-effort retry reused the same winners and added $1.05 and 5m32s. The cumulative estimate was $2.98 and 21m29s before rounding individual costs. The 1,409-piece draft retained all three assemblies but had collisions, blocked studs and two detached spotlights. Pip used the windshield as an interior console and the grille as a lightbar. A separate manual repair removed conflicting fender graphics, adjusted the mounts, enabled the display configuration and reused the previous experiment’s front fascia. It retained all three winners and passed assembly replay at 1,324 pieces. It has no Premium photo approval and is excluded from the score.

Ordinary rectangular plates, bricks and tiles rose from 65% to 73% for the cardinal, from 51% to 78% for the cicada and from 75% to 78% for the car. This small sample shows that retaining a miniature can still leave the intended construction problem unresolved.

All 569 tests in the Premium and workshop suites passed. Local tests cover section counts, separate proposals and critiques, failed revisions, smaller repairs, translated placement, and rejection after removing, recoloring or moving required pieces.

## Not verified

The digital checks verify the construction and placement. They do not measure real clutch strength, how a person would build the model or whether a hinge moves through its full range under load.

## Where it lives

- [Experimental configuration](../../backend/pip_premium_chatgpt/README.md#experimental-section-trials)
- [Section selection and competition](../../backend/pip_premium_chatgpt/engine/section_trials.py)
- [Assembly functions and geometry check](../../backend/pip_premium_chatgpt/engine/trial_modules.py)
