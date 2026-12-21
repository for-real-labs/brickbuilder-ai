# Pip agent keeps answering health checks while finishing builds

- **Date** 2026-12-20
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#619](https://github.com/for-real-labs/brickbuilder-ai/pull/619)

## What changed

The retiring API worker answers Railway's health checks and rejects new work while it finishes requests already accepted and publishes their builds. These steps share the existing 46-minute budget.

## Why

The [previous fix](2026-12-18-pip-agent-technic-repairs.md) waited for builds after Uvicorn had closed its HTTP listener. Two retiring workers restarted about 100 seconds after receiving SIGTERM, despite a 47-minute Railway grace period. This timing is consistent with [continuous health checks](https://docs.railway.com/deployments/healthchecks) failing during shutdown.

## What stayed the same

Pip keeps its ID, model, repair checks, pricing and time limits. Other launchers retain the lifespan shutdown fallback.

## Results

A local HTTP test covered a build submitted before shutdown but registered afterward. New submissions received HTTP 503 while health checks continued to return HTTP 200. A separate SIGTERM test returned HTTP 200 through 105 seconds and published a simulated job at 110 seconds before shutdown. All 514 selected tests passed. No paid generations were used for testing.

## Not verified

A production rollout with an active build remains untested. A crash or a queue that exceeds the shutdown budget can still interrupt a build.

## Where it lives

See the [hosted server](../../backend/src/server.py), [launcher](../../backend/start.sh) and [regression test](../../backend/tests/test_generation_recovery.py).
