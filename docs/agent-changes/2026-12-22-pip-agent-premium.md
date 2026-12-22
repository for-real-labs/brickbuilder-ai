# Pip agent Premium generation

- **Date** 2026-12-22
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#623](https://github.com/for-real-labs/brickbuilder-ai/pull/623)

## What changed

The designated administrator can choose Premium for a new build at 200 credits. Claude Opus 5.6 runs at medium effort for up to 16 rounds with 48,000 output tokens per round. Premium removes the per-build spending and time deadlines and the default placement limit. Explicit part limits, inventories, sandbox resource limits and physical validation still apply.

The agent retrieves complete builds and subassemblies from a separate example library. A matching Golden Gate Bridge request also gets a photograph, four renders and the 233-stud suspension assembly. The agent reviews the first clean build and can patch its geometry. Blender renders the published LDraw geometry in a fixed studio scene. The verified software preview remains available if Blender fails.

## Why

The Golden Gate trial showed that a prepared cable assembly and references helped the model spend its effort on proportions, open latticework and details.

## What stayed the same

Sol remains the default. Standard All parts builds and subsequent edits cost 20 credits. Premium uses the same credit ledger and refund rules.

## Results

The selected trial used 5,380 pieces and cost $1.8958 in provider usage. A local replay of the generated script through the new code published all 5,380 pieces and produced a 3,000-pixel studio preview. Database tests cover authorization, insufficient balance, mixed balances and refunds on failure or cancellation.

## Not verified

One trial cannot establish a typical cost. The replay used scripted provider responses. The release uses locally rendered, attributed references in place of the trial screenshots.

## Where it lives

- `backend/pip_agent/premium.py`, `backend/pip_agent/examples/premium`, `backend/pip_agent/recipes/_suspension_span.py`
- `backend/pip_agent/app.py`, `backend/pip_agent/lean.py`, `backend/pip_agent/studio.py`
- `backend/src/requests/pipToBricks.py`, `frontend/src/pages/LandingPage.tsx`
- `supabase/migrations/20261222203000_pip_premium.sql`
