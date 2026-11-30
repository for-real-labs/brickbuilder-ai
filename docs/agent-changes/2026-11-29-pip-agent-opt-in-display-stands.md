# Pip agent makes display stands and plinths opt-in

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#447](https://github.com/for-real-labs/brickbuilder-ai/pull/447)

## What changed

- Pip includes display stands, plinths, and presentation platforms when the user explicitly requests one. A stand in an example build or reference photo still requires an explicit request.
- Building foundations and scenery such as a garden, path, or terrain are allowed when they belong with the subject. A scene can use its terrain to connect the elements.
- For edits, Pip preserves existing scenery and stands unless the requested change calls for altering them.

## Why

The previous prompt told Pip to start on a base of plates. That made a tiled presentation platform an easy default even for a standalone creature.

## Build checks

Pip keeps its agent ID and existing checks for connected parts and build order. The guidance applies through the Lean v2 prompt.

## Results

A unit test covers the prompt delivered to the model, including the scenery allowance and removal of the generic base-first directives.

## Not verified

No live generation was run for this change.

## Where it lives

- [Pip system prompt](../../backend/fable_agent/prompts.py)
- [Prompt tests](../../backend/tests/test_fable_agent_assist.py)
