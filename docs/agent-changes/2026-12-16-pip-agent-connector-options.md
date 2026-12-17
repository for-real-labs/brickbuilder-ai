# Pip agent · Explicit connector model and part options

- **Date** 2026-12-16
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#573](https://github.com/for-real-labs/brickbuilder-ai/pull/573)

## What changed

- The ChatGPT and Claude connector accepts requested specialty elements as `part_requirements` and passes them into the build brief. An explicit edit model uses the same account permissions as a model chosen for a new build.

## Why

Connector users needed a way to specify specialty pieces and request a different supported model while editing.

## Validation

Connector tests verify part requirements and the selected model reach the existing hosted Pip request. Physical part choice remains subject to the generated design and available inventory.

## Where it lives

- `backend/src/mcp_server.py`
- `backend/src/requests/fableToBricks.py`
