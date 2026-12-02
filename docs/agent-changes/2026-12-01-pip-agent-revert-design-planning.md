# Pip agent restores its earlier prompts and example search

- **Date** 2026-12-01
- **Agent** Pip agent (`pip-agent`)
- **Reverts** [Pip design planning and example search, PR #447](https://github.com/for-real-labs/brickbuilder-ai/pull/447)

## What changed

- Restore the Nov 29 design prompts from before PR #447, including guidance on bases and building in modules.
- Use the original text for text-only example searches. When a new build includes reference photos, keep using their description to help find examples.

## Why

Production records showed more drafts reaching the round limit with unresolved verification errors after PR #447. The rollback restores the previously deployed behavior while the cause of the increase is investigated.

## Compatibility

Pip keeps its existing ID so saved builds can be edited with the same agent. The later change to serve instructions from the saved model remains compatible with this rollback.

## Results

107 targeted agent, example-search, and API tests passed. The example-search tests cover text-only requests, reference photos, and the caption failure path. Live build quality, cost, and failure rate after rollout remain to be measured.
