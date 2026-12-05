# Pip agent includes relevant worked recipes in its first builder prompt

- **Date** 2026-12-04
- **Agent** Pip agent (recovery-enabled Lean v2 variants)
- **Pull request** [#473](https://github.com/for-real-labs/brickbuilder-ai/pull/473)

## What changed

Pip sends the current request, model title and section names to the existing Jev semantic ranking service. One request scores each catalog description independently. Pip includes the worked code for every recipe above the relevance threshold in the builder prompt and refreshes the selection on follow-up edits. The catalog currently contains one real recipe, for pinned suspension hangers. Recipes can also be opened by name.

The local matcher supplies recipes when the semantic key, service or search budget is unavailable. The run records the selected recipes, retrieval method, reported tokens and usage cost. Existing agent IDs apply.

## Why

Requiring the builder to search by the recipe's exact name used an extra builder call. The semantic description also lets customers describe connections in their own words.

## Results

Ten live Jev requests on an isolated bridge model cost $0.000167706 in total. The test captured the first builder prompt and stopped before dispatching a paid builder call. On the first five requests, a cutoff of 0.50 missed an indirect description of loose supports. After calibration to 0.35, the five fresh requests included both relevant repairs and excluded all three unrelated edits. A synthetic multi-recipe test also checks that two simultaneous matches both reach the first prompt.

## Scope

The live probes used one real model and recipe. They measure recipe selection and prompt contents. Additional builder input tokens and end-to-end build costs were outside the measurement.

- [Recipe catalog and matching](../../backend/fable_agent/recipes/__init__.py)
- [Builder prompt](../../backend/fable_agent/lean.py)
