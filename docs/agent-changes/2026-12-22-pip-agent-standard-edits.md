# Pip Standard builds and edits

- **Date** 2026-12-22
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#625](https://github.com/for-real-labs/brickbuilder-ai/pull/625)

## What changed

Generation settings separate Standard and Premium. Every new web edit opens on Standard at 20 credits. Pip uses Sol 6.2 by default, including when the source was built with Opus. Only the designated production administrator can explicitly select a different test model on the web. The model recorded on the source describes how it was built.

Standard builds and edits have no automatic piece cap. They use the same 16 million triangle preview allowance as Premium. Imports reuse rotation constants when a large placement script would otherwise exceed the sandbox's byte limit.

## Why

The 6,720-piece bridge could not load in the previous runner. The 5,380-piece bridge could be changed but its preview exceeded the previous geometry limit.

## What stayed the same

Premium still costs 200 credits. Explicit piece budgets, inventories, physical checks, resource guards and publication checks still apply. The local provider development flow and connector permissions remain separate.

## Results

Both bridges completed local scripted edits with previews. A separate live Sol 6.2 request changed four tower lights on the 6,720-piece bridge, preserving all other placements. The two model calls cost $0.0998736. Tests also cover passing 6,001 placements through the runner, importing 6,720 placements and selecting the edit provider independently of the original model.

## Not verified

Models beyond the renderer's geometry capacity or the sandbox's resource limits can still fail. One successful color change does not establish performance for major structural edits.

## Where it lives

- `backend/src/requests/pipToBricks.py` and `backend/src/utils/building_agents.py`
- `backend/pip_agent/app.py`, `backend/pip_agent/software_render.py` and `backend/src/utils/pip_source_model.py`
- `frontend/src/pages/LandingPage.tsx`
