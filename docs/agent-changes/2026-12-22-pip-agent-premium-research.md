# Pip agent Premium reference search and component trials

- **Date** 2026-12-22
- **Agent** Pip agent (`pip-agent`)
- **Pull request** Pending

## What changed

- Opus can use `find_refs` throughout a build. It can ask up to four construction questions together. Sonnet 5.5 ranks short lists of public example descriptions at low effort. Connection failures or unusable rankings fall back to local search. Ranking calls count toward provider usage.
- `extract_ref` opens selected models and individual sections, or activates a construction recipe. Premium searches 1,261 complete models and 15,471 sections. The [archive](../../backend/pip_agent/examples/archive/README.md) preserves separate credits and terms. The current checker evaluates every generated model.
- The shared vocabulary covers examples and all 15 recipes. Reviewed mounting examples and renders cover swept wings, a general hinged panel and a two-tower suspension span. This collection is maintained in the repository. Customer work stays out of it.
- `test_component` checks a separate assembly against a temporary support. It shows two views and measured attachment contacts while preserving the full revision. Independent lookups, example research and a trial can share one reply.

## Why

The 41 curated examples covered few subjects. A build could not look up a new technique once construction began. In early trials Pip also missed a wing test when the model requested both a search and a test in one reply.

## What stayed the same

Premium remains the same admin option and agent ID, with Opus 5.6 at medium effort as the builder and reviewer. Pricing, limits, inventories, Standard generation and editing are unchanged. The Golden Gate preset retains its existing proportions. The engine and connector checks remain native to BrickBuilder.

## Results

Both ranking models received identical inputs at low effort. In seven individual searches, Sonnet and Opus selected the same first result six times, costing $0.0182 and $0.0411 respectively. In a separate replay of four batches containing 16 component queries from the first builds, they agreed on eight first choices. The four batches cost $0.0385 with Sonnet and $0.0769 with Opus. Calls took 4.30 and 5.26 seconds in total. Agreement measures consistency, not accuracy.

Local checks verified the cable runs on 205-, 233- and 261-stud decks in black and red. The checker also verified a hinged panel and a pair of wings attached to sample supports.

## Not verified

No signed-in production build or physical assembly. A small sample cannot establish typical quality or cost.

## Where it lives

- [Research actions](../../backend/pip_agent/research.py) and [build loop](../../backend/pip_agent/lean.py)
- [Example retrieval](../../backend/pip_agent/examples/premium_library.py) and [recipe memory](../../backend/pip_agent/recipes/memory/README.md)
- [Regression checks](../../backend/tests/test_pip_premium_research.py)
