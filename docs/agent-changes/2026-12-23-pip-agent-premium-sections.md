# Pip agent Premium builds in sections

- **Date** 2026-12-23
- **Agent** Pip agent (`pip-agent`)
- **Pull request** Pending

## What changed

For detailed Premium designs, Opus is prompted to choose two to six assemblies in mounting order with `plan_sections`. It can still choose a direct build for a simple model or a complete blueprint.

Each `assemble` call adds one section to the last accepted script. Pip checks and renders the combined model before advancing. A patch can fix the active addition. A retry replaces the failed addition. Section notes record the next attachment points. Pip can search for more examples between sections. The web progress message shows the section number.

The final visual review waits until the plan is complete. An unfinished plan cannot publish a passing base as a draft.

## Why

A full owl revision failed when its head came loose. Replaying its body and both new feather assemblies without the head change passed at 922 parts. Testing mounted groups independently can preserve useful work.

## What stayed the same

The existing Premium option keeps its id, model, effort, rounds, checks, example library and credit price. This adds a construction tool to the same agent. Standard generation and edits keep their existing routes. No study assets ship here.

## Results

The local clockwork owl study used one sample per condition. A baseline build took 15 builder rounds, 23m 28s and $4.47 for 707 pieces. A separate experimental two-pass plan produced a wider 1,508-piece owl for $4.52 in 27m 11s. That variant changed several inputs.

In a follow-up, six manually chosen stages and five Opus repairs recovered a failed 818-piece draft at 835 pieces for an additional $0.66 in 4m 15s. In a separate prototype, Opus chose six groups and built a 160-piece stand. Three torso attempts hit the study's 16,000-token output limit. That partial trial used five calls and $1.48 in 11m 25s including setup. The app retains its usual 48,000-token ceiling.

I fitted earlier Pip assemblies to the stand and tuned the wing sweep locally. All six stages passed through the new tools. Five model decisions on the adapted sections took 50 seconds and added $0.15. The resulting 1,020-piece owl has broader, individually angled feathers. The export and its replay matched after syncing two auto-substituted gear colors in the local script. The assisted cost excludes prior development and generation.

## Not verified

The final workflow has no unassisted end-to-end production benchmark. The study does not establish typical cost, durability or physical buildability.

## Where it lives

- [Section planning](../../backend/pip_agent/premium_sections.py), [workflow](../../backend/pip_agent/research.py) and [agent loop](../../backend/pip_agent/lean.py)
- [Web progress](../../backend/src/requests/pipToBricks.py) and [section tests](../../backend/tests/test_pip_premium_sections.py)
