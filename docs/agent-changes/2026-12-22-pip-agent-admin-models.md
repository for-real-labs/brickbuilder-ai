# Pip agent: admin access to GPT-6.3 Astra and Claude Opus 5.6

- **Date:** 2026-12-22
- **Agent:** Pip agent (`pip-agent`)
- **Pull request:** [#622](https://github.com/for-real-labs/brickbuilder-ai/pull/622)

## What changed

- The allowlisted admin can choose GPT-6.3 Astra or Claude Opus 5.6 in Generation settings.
- Pip enforces access when resolving the build model and counts usage toward the existing spending limit using [OpenAI](https://developers.openai.com/api/docs/models/gpt-6.3-astra) and [Anthropic](https://platform.claude.com/docs/en/models/opus-5-6/overview) rates.

## Why

The admin can compare the new models on the same building task.

## What stayed the same

Pip keeps its ID, lean v2 method, GPT-6.2 Sol default and previous choices for other accounts.

## Results

No paid builds were run. Tests cover the default, model selection, permissions and provider key selection.

## Not verified

Live signed-in builds and provider billing.

## Where it lives

- `backend/src/utils/building_agents.py`, `backend/src/api.py` and `backend/src/requests/pipToBricks.py`
- `backend/pip_agent/provider.py` and `frontend/src/utils/buildingAgents.ts`
