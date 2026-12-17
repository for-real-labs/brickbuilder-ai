# Pip agent discovers recipe files automatically

- **Date** 2026-12-04
- **Agent** Pip agent (recovery-enabled Lean v2 variants)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

Pip reads public Python files in its recipes directory at startup. The module docstring supplies the semantic search description, and the filename supplies the lookup name. Discovery reads the syntax tree without executing the worked code. An empty or missing description raises an error naming the file. Underscore-prefixed utilities stay out of the catalog.

When a recipe is selected, the builder prompt says to follow the latest edit request and adapt or skip conflicting recipe steps. The existing pinned hanger keeps its lookup name and offline matcher. Other recipes can be requested by their lookup name offline.

The ranker receives the selected revision’s display name as well as available LDraw labels. This preserves the subject of a short edit when an imported build contains only placements. The search asks whether a recipe can improve the requested component, including when the customer leaves the construction choice open. The cable recipe describes both the appearance problem and the physical construction.

## Why

A separate catalog entry made it possible to write a working recipe that Pip could never find. A worked construction also needs to remain editable when the customer wants a different connection or part.

## Verification

Tests discover new files in a temporary recipe directory, pass multiple matched scripts into a builder prompt, and check exclusion of an unrelated recipe. They exercise missing descriptions, private utilities, and a follow-up that still matches a recipe. The real-parts tests check the existing hanger from both sides. In a live retrieval check on an imported suspension bridge, the first open-ended cable edit scored 0.89 at the existing 0.35 cutoff. A tower edit scored 0.10, a repaint 0.15, and a request about television cables 0.06.

- [How to add a Pip recipe](../../backend/fable_agent/recipes/README.md#add-a-pip-recipe)
- [Recipe discovery and search](../../backend/fable_agent/recipes/__init__.py)
