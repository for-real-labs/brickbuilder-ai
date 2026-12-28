# Pip Premium ChatGPT · Figure recognition and searchable study keywords

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)
- **Pull request** [#657](https://github.com/for-real-labs/brickbuilder-ai/pull/657)

## What changed

- Human and humanoid prompts, several occupations and isolated anatomy requests can select figure studies.
- Measured studies can include independent search phrases for a model, each section, each method and the parts they use. Registration expands common figure terms.
- The example skill checks alternate wording, part lookups and unrelated prompts before publishing.

## Why

A request for a guitarist’s hands should find appropriate construction examples even if their titles describe other activities.

## What stayed the same

The agent keeps its ID. The change affects retrieval within the existing engine. Approval, assembly checks, stock checks, pricing and model settings stay the same. Existing archives remain unchanged.

## Results

Simulated photo and text inspections checked assembly and action searches in mixed scenes. All 156 backend tests in the workshop, skill and Pip Premium ChatGPT suites passed. An offline registration fixture exercised body, section and technique retrieval for human, humanoid, person, astronaut, basketball player and guitarist prompts. A bird query excluded the figure example. No paid generations or cost measurements were made.

## Not verified

Live generation, provider embeddings and the buildability of any new figure.

## Where it lives

See [figure detection](../../backend/pip_premium_chatgpt/engine/features.py), [search terms](../../backend/pip_premium_chatgpt/engine/study_keywords.py) and the [registration script](../../backend/scripts/register_workshop_study.py).
