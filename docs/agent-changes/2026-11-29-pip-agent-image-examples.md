# Pip agent finds examples from reference images

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#450](https://github.com/for-real-labs/brickbuilder-ai/pull/450)

## What changed

- For new builds with example search enabled, Pip asks its configured vision model for a short search phrase from the reference photos. It combines that with any written prompt.
- Jev reranks the matching examples when configured. Keyword search handles builds without Jev.
- The vision request uses the build's provider credentials and budget. Its usage is recorded apart from the build-model iterations.

## Why

Image-only submissions had no text query, so example search returned early before Jev could run.

## What stayed the same

Text-only builds use the supplied prompt. Edits skip example search. Pip keeps the same model selection, agent ID, and build checks.

## Results

Tests cover image-only and mixed prompts, a failed vision call, and edits. A failed vision call falls back to the written prompt where available. In a live provider smoke test, a synthetic fire-station reference yielded a search phrase and five Jev-ranked examples.

## Not verified

The effect on model quality and overall build latency has not been measured.

## Where it lives

- [Pip run setup](../../backend/fable_agent/app.py)
- [Pip web generation](../../backend/src/requests/fableToBricks.py)
