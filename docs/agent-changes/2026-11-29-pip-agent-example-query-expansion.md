# Pip agent expands short requests before example search

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#447](https://github.com/for-real-labs/brickbuilder-ai/pull/447)

## What changed

When examples are enabled for a new Pip build, the existing query step now derives search terms from the written brief and any reference photos. It adds a broader category, related subjects, and distinctive construction terms to the original query. If the query step fails, example search uses the original wording.

## Why

Jev reranks a keyword shortlist. An exact subject name can produce an empty shortlist even when the library includes related designs that demonstrate useful techniques.

## Build configuration

Pip keeps its agent ID. The expanded query goes to example search. The build brief still uses the user's original description. The query step uses the build's configured model and budget.

## Results

In a local search, the exact request “a cicada” produced an empty shortlist. With expansion, Jev returned a dragonfly model and a separate dish-eye assembly. A second local search for “a tow truck” returned a complete tow truck, a winch assembly, and crane booms.

## Where it lives

- [Query preparation](../../backend/fable_agent/app.py)
- [Example search tests](../../backend/tests/test_fable_examples.py)
