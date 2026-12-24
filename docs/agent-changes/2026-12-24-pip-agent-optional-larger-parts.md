# Pip Premium adds an optional preference for larger parts

- **Date** 2026-12-24
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#637](https://github.com/for-real-labs/brickbuilder-ai/pull/637)

## What changed

Generation settings offer **Use larger parts** for new Premium builds. It starts off. Switching to Standard or opening a finished model clears the choice. The server only loads the optional brief when the request explicitly opts in.

The option replaces the suggested piece count with guidance from `pip-premium-large-parts` at `66dbe1fa2`. It favors well-fitting large pieces on continuous surfaces and braced hollow interiors. Small parts still shape edges and moving details. Explicit limits and inventory still apply.

## Why

Large surfaces can often use fewer parts while preserving scale and detail. The person requesting the build decides when to try this tradeoff.

## What stayed the same

This is a per-request option on the existing agent ID. The default Premium brief, price, model, budget, independent assembly planner, interactive viewer and illustrated PDF exporter remain the same. Standard and edits cannot enable it.

## Results

171 backend tests and 121 frontend tests passed. The production web build succeeded. Offline tests exercised selection, reset, request serialization, server routing and publication with simulated model replies.

## Not verified

No paid model run was made for this option. A lower part count is a preference and cannot be guaranteed.

## Where it lives

- [Premium option](../../backend/pip_premium/large_parts.py)
- [Request routing](../../backend/src/requests/pipToBricks.py)
- [Generation settings](../../frontend/src/pages/LandingPage.tsx)
