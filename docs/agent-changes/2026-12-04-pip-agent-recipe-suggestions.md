# Pip agent suggests construction recipes for the current request

- **Date** 2026-12-04
- **Agent** Pip agent (recovery-enabled Lean v2 variants)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

The shared prompt asks Pip to check the suggested recipes and test one complete connection before repeating it. Each request gets its own suggestion. A local text matcher recognizes suspension-hanger work from the request and the selected model's LDraw labels. When it matches, Pip sees a short description and the exact lookup call. Follow-up edits recalculate the suggestion.

## Why

Looking up a worked recipe requires a catalog name. A customer can describe the symptom without knowing the name of the construction or the recipe.

## Results

Eight paid first-action probes used isolated copies of the same saved bridge. Sol and Astra each retrieved the worked code immediately for both repair phrasings when the suggestion was available (4/4). With the same instruction and the suggestion removed, both used their first action to search for parts (0/2 recipe retrievals). Both went straight to a patch on a tower repaint (0/2 recipe lookups). All eight calls had usage receipts and cost $0.532884 in total.

## Scope

The tests measured discovery before geometry changes. They stopped before the next model call. Finished builds and discovery rates on other models were outside this measurement. Agent IDs and the existing recipe lookup remain compatible.

- [Request matching](../../backend/fable_agent/recipes/__init__.py)
- [Recipe lookup and round context](../../backend/fable_agent/lean.py)
