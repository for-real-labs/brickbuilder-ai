# Pip agent Premium reference search and component trials

- **Date** 2026-12-22
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#628](https://github.com/for-real-labs/brickbuilder-ai/pull/628)

## What changed

- Opus can use `find_refs` throughout a build. It can ask up to four construction questions together. Opus 5.6 ranks short lists of public example descriptions at low effort. Connection failures or unusable rankings fall back to local search. Ranking calls count toward provider usage.
- `extract_ref` opens selected models and individual sections, or activates a construction recipe. Premium searches 1,261 complete models and 15,471 sections. The [archive](../../backend/pip_agent/examples/archive/README.md) preserves separate credits and terms. The current checker evaluates every generated model.
- The shared vocabulary covers examples and all 15 recipes. Reviewed mounting examples and renders cover swept wings, a general hinged panel and a two-tower suspension span. This collection is maintained in the repository. Customer work stays out of it.
- `test_component` checks a separate assembly against a temporary support. It shows two views and measured attachment contacts while preserving the full revision. Independent lookups, example research and a trial can share one reply.

## Why

The 41 curated examples covered few subjects. A build could not look up a new technique once construction began. In early trials Pip also missed a wing test when the model requested both a search and a test in one reply.

Premium uses Opus throughout. Sonnet saved about one cent per four-query batch in the structured comparison. Opus picked more specific components on some queries, including a clawed foot and a rock outcrop.

## What stayed the same

Premium remains the same admin option and agent ID, with Opus 5.6 at medium effort as the builder and reviewer. Pricing, limits, inventories, Standard generation and editing are unchanged. The Golden Gate preset retains its existing proportions. The engine and connector checks remain native to BrickBuilder.

## Results

Both ranking models received identical inputs at low effort. In seven individual searches, Sonnet and Opus selected the same first result six times, costing $0.0182 and $0.0411 respectively. In a separate replay of four batches containing 16 component queries from the first builds, they agreed on eight first choices. The four batches cost $0.0385 with Sonnet and $0.0769 with Opus. Calls took 4.30 and 5.26 seconds in total. Agreement measures consistency. It cannot establish accuracy.

Across eight batches of four queries, two free-text rankings from Sonnet required local fallback. With the same queries and candidate lists, the structured ranking tool produced eight usable responses from each model. They shared a first choice on 18 of 32 queries and at least one choice on 31. Sonnet cost $0.0894 and took 9.03 seconds in total. Opus cost $0.1791 and took 12.48 seconds. Two batches came from scripted searches against existing revisions. These runs verified that extraction preserves current geometry and reports.

The paired dragon builds used the same brief. Each cell represents one local build. The first pair used the early tool loop. The second pair used combined research tools and revised retrieval. Both second runs tested the wing assembly and used the tested angle in the full model. Times exclude studio rendering. Costs include the builder, ranker and visual review.

| Trial | Search | Pieces | Cost | Build time |
|---|---|---:|---:|---:|
| Initial dragon | Sonnet | 2,721 | $3.02 | 17m 54s |
| Initial dragon | Opus | 2,161 | $3.41 | 17m 47s |
| Dragon with wing test | Sonnet | 1,674 | $2.65 | 12m 44s |
| Dragon with wing test | Opus | 1,956 | $2.36 | 13m 10s |

All four passed. The tested assemblies gave both updated models ribbed, raised wings. The generated queries and revisions differed between builds. Whole-build differences cannot be attributed to ranking alone. The structured reply change and preserving review feedback through research were tested separately after these builds.

Two suspension bridge builds passed. The Sonnet-ranked run used 3,200 pieces and cost $1.62 in 9m 11s. The Opus-ranked run used 3,904 pieces and cost $3.45 in 23m 13s. Local checks verified the cable runs on 205-, 233- and 261-stud decks in black and red. The checker also verified a hinged panel and a pair of wings attached to sample supports.

## Not verified

No signed-in production build or physical assembly. A small sample cannot establish typical quality or cost.

## Where it lives

- [Research actions](../../backend/pip_agent/research.py) and [build loop](../../backend/pip_agent/lean.py)
- [Example retrieval](../../backend/pip_agent/examples/premium_library.py) and [recipe memory](../../backend/pip_agent/recipes/memory/README.md)
- [Regression checks](../../backend/tests/test_pip_premium_research.py)
