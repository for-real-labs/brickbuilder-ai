# Pip Premium adds an opt-in Opus visual review and removable displays

- **Date** 2026-12-24
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#638](https://github.com/for-real-labs/brickbuilder-ai/pull/638)

## What changed

- The local `--refine` switch and server setting `PIP_PREMIUM_METHOD=refine-v2` enable an experimental method for new Premium builds. All observation, design, review and revision calls use Claude Opus 5.6 with one $2.00 maximum per job.
- Opus records identifying features and reviews front and reverse renders against the original request. Code checks for major palette and placement changes before optional revisions can replace an approved design. The selected geometry and assembly plan stay together.
- The studio enforces part and color availability. A selected inventory overrides the supplier catalog. A measured, editable straight-blade frame is available for compatible unrestricted builds. Other subjects use the freeform studio.
- Lift-off displays require two independent assemblies and two to four retaining studs. A second mesh pass checks overlap and upward release at 0.4 mm. Refined web previews use neutral lighting and additional metallic finishes.

## Why

Physically valid drafts sometimes depicted a different object. In one paired comparison the reviewer described the earlier design as closer and still chose a replacement. Separately, four possible wedge intersections appeared at 0.4 mm after the standard check passed.

## What stayed the same

The dropdown, provider model ID, credits, permissions, refunds, default Premium method and $1.50 default limit remain unchanged. Standard and edit routing stay unchanged. The isolated interpreter and the existing joint and assembly planner still run.

## Results

194 focused tests passed locally with the installed parts library. Two original-method builds and two prompt-only controls missed a named collectible. Six later builds of that subject used the measured frame. Three text runs repeated one 885-piece assembly. Three runs with a photo repeated a 983-piece assembly. All six revisions attempted to discard the signature relief and were blocked. Estimated model usage averaged $0.23 per job, ranging from $0.16 to $0.46 rounded. Two of these runs included the integrated finer check. The same check also passed on the saved geometry of the other four.

Both assemblies had two retaining studs. Their 472- and 497-step plans and the separate stand and object plans replayed without a detected obstruction in a local finer-grid audit. A freeform photo build also passed that audit at $1.90. A second freeform photo build with the wedge intersections failed the new gate. A different straight-guard display and a freeform violin were tested as controls.

## Not verified

These repeated runs cover one subject and two frame configurations. They do not measure broad accuracy. The heuristic can miss a local substitution or reject a substantial improvement. Catalog entries do not establish live availability. No physical build, flex, clutch or durability test was performed. No production rollout.

## Where it lives

- [Run settings and method](../../backend/pip_premium/README.md)
- [Subject observation and comparison](../../backend/pip_premium/subject.py)
- [Selection, stock and budget](../../backend/pip_premium/refinement.py)
- [Editable display frame](../../backend/pip_premium/blade.py)
- [Release checks](../../backend/pip_premium/display.py)
- [Real-part regressions](../../backend/tests/test_pip_premium_refinement.py)
