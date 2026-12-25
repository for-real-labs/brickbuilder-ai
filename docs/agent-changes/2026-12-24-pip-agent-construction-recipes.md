# Pip Premium researches LDraw assemblies before construction

- **Date** 2026-12-24
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#639](https://github.com/for-real-labs/brickbuilder-ai/pull/639)

## What changed

- Opus identifies up to three features. Pip searches the catalog of 1,525 sets and 17,162 sections, then checks matching LDraw OMR downloads against the packaged geometry, author and license rows. Missing or changed files use the packaged copy.
- Opus selects connected groups of two to eight pieces and writes short construction steps. Pip checks each fragment, generates ordered LDraw steps and offers a reusable placement call. The designer can rotate, recolor or adapt the parts. The final review stays independent.
- Local trial logs distinguish complete matches from partial arrangements. A separate local flag allows test budgets up to $4.00.

## Why

On-demand reference search let the designer start a model without first examining how another builder attached the difficult parts. A measured fragment gives the designer a concrete starting point for the particular request.

## What stayed the same

The same Premium id, Claude Opus 5.6, web credit price, $2 web cap, supplier and user limits, isolation, mechanical checks and visual approval remain in place. The two sword presets, single-pass option, Standard builds and edits are unchanged.

## Results

Ten local prompts covered four vehicles, three insects and three buildings. All ten completed the standard checks and visual review. Pip examined 28 sections in 24 models, verified 23 downloads and used one bundled model. The 17 accepted recipes cost $0.29 in additional planning calls. The ten jobs used 252 model calls and cost an estimated $18.12 total, averaging $1.81 and 8.1 minutes per build. Three exceeded $2. Builds ranged from 135 to 353 parts.

The first ten runs supplied text and measured poses. The cottage retained the exact two-piece chimney cap. Four of five truck roof pieces and two of three landing gear pieces matched in their relative positions. The butterfly preserved the monarch pattern with a different wing structure. These matches alone cannot show that the technique improved quality.

In three follow-ups, the designer received the same recipes with a render, bounds and a placement example. All three passed at an additional $6.01 across 83 calls. The truck retained three of five roof parts. The butterfly and lighthouse adapted techniques without a full match. The PR includes this visual guidance.

All ten original guides reproduced their model placements. A separate 0.4 mm static scan flagged 42 pairs on the truck, plane, locomotive, bee and cottage. Of these, 39 coincided with measured connections. Two local variants narrowed the locomotive window ledges and straightened the bee antenna mounts. Both passed the standard checks and cleared the three remaining flags outside measured joints.

## Not verified

Physical prototypes, clutch, balance, durability, improvements over a control group and production performance at the normal web cap remain unverified.

## Where it lives

- [Search and joint measurement](../../backend/pip_premium/research.py) and [bounded downloads](../../backend/pip_premium/omr.py)
- [Planning and comparison](../../backend/pip_premium/recipes.py), [refinement](../../backend/pip_premium/refinement.py) and [placement helper](../../backend/pip_premium/kit.py)
- [Local commands and artifacts](../../backend/pip_premium/README.md)
