# Pip Premium checks connections and exports building steps

- **Date** 2026-12-23
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#635](https://github.com/for-real-labs/brickbuilder-ai/pull/635)

## What changed

- Pip keeps the collector-scale design goal and tests joint variants before repeating detailed assemblies. It can query stud and port positions, rotate a whole section around its mount and seat panes and doors in measured frames.
- Pip starts with a connected core and checks additions as it designs. The studio reports construction errors with section names and world coordinates when the checker identifies individual pieces. Scripts can inspect a repair map of contacts, overlaps, detached groups and blocked placements.
- Premium checks surface clearance and tries alternative orders. Publication requires a connected plan for the sanitized placements and a successful replay of the exported steps. If the first order fails replay, the planner tries starting from a single foundation piece. There is no approximate fallback.
- The web viewer and local `model.ldr` receive the checked order and step boundaries. A changed draft must pass again.

## Why

The [previous studio](2026-12-23-pip-agent-premium-studio.md) could publish disconnected or intersecting parts. Its flat viewer file discarded the building order.

## What stayed the same

Premium retains its ID, model, spending ceiling, pricing, inventory constraints and editable script format. Standard and upload behavior stay the same. The upload size limit only applies to uploads.

## Results

Two local tests with real LDraw 3001 bricks used staggered walls written top down. The studio planned and replayed 25 steps for 48 bricks and 225 steps for 1,008 bricks. All 243 tests across Premium, instruction generation, Pip web and assembly passed. Offline tests exercise failed publication and correction within one session.

All 12 archived comparison models failed the full check. Of 184 isolated submodels with 2–500 pieces, 58 passed. Sections can depend on the surrounding build. One 924-piece deck and tower assembly retained its original placements and replayed in 466 steps. These results measure existing geometry, not the success rate of new generations.

## Not verified

No paid generation, live viewer session or physical assembly was tested. The checker cannot guarantee strength, balance, clearance for every shape or retail availability in every color.

## Where it lives

- [Construction checks](../../backend/pip_premium/construction.py) and [studio tools](../../backend/pip_premium/tools.py)
- [Assembly replay](../../backend/pip_agent/assembly.py) and [regression tests](../../backend/tests/test_pip_premium.py)
