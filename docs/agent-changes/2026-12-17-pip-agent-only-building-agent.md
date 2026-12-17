# Pip agent: The only All parts building agent

- **Date:** 2026-12-17
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#580](https://github.com/for-real-labs/brickbuilder-ai/pull/580)

## What changed

Pip is the only All parts building agent available for new builds and edits. The website offers Pip's existing model choices to eligible accounts. The command line uses the same Pip build method. The runtime, developer documentation, helper skill, and tests use the Pip name.

Completed builds from the retired agents can be edited in Pip from their saved geometry. Earlier published instruction files and authorized draft and source downloads retain their existing storage keys. Rebuilding an unpublished Nova instruction sequence requires the retired runtime and is no longer available.

## Why

The All parts experience now has one supported building agent and one set of contributor instructions.

## Results

This change does not include a paid model run or a comparison of model costs. It keeps the existing Pip model choices, recipes, helpers, and publication checks.

## Where it lives

- [Pip implementation](../../backend/pip_agent/)
- [Build API](../../backend/src/requests/pipModelCall.py)
- [Pip helpers skill](../../.agents/skills/pip-helpers/SKILL.md)
