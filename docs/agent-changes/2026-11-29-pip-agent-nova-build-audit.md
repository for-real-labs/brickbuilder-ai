# Pip agent instruction and vehicle checks from Nova

- **Date** 2026-11-29
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#442](https://github.com/for-real-labs/brickbuilder-ai/pull/442)

## What changed

Pip recognizes bevel-ended straight axles in the official parts library, measures where the carrier and rim sit on the shaft, and checks the full depth of a bearing. It also measures the 2 LDU trolley spindle in the wheel holder's clips.

When the parts library identifies socket directions on a mechanical part, Pip checks the candidate stud direction against them. This prevents a door handle inside a frame opening or a steering wheel near a floor from creating a false stud attachment. Small assemblies can try each backing order at the bench, including a recessed plate on a mudguard.

A declared side contact alone cannot hold up a piece in a building step. Identical placements are errors even across colors and modules. A connector review that fails blocks publication. Measured Technic seating and axle order now run above 300 measured parts using nearby port spans.

The instruction planner first tries to seat all the backing pieces. On a chassis that needs a plate attached underneath an existing beam, it can also check the vertical path from below against the pieces already installed. It defers an axle if inserting it now would obstruct a carrier on that path.

## Why

The audit followed fixes in the BrickBuilder repository, the pinned Nova fork, and the earlier instruction and vehicle reports. Pip has its own publication planner. Only selected routines and data are shared or copied.

| Historical rule | Pip coverage |
|---|---|
| Connected steps of at most five, foundation first, underside assemblies, side covers after backing | [#232](https://github.com/for-real-labs/brickbuilder-ai/pull/232), [#303](https://github.com/for-real-labs/brickbuilder-ai/pull/303), [#330](https://github.com/for-real-labs/brickbuilder-ai/pull/330), [#438](https://github.com/for-real-labs/brickbuilder-ai/pull/438). The publication suite now also refuses a floating side contact. |
| Duplicate placements, solid intersections and rounded transforms | [Validation gate](https://github.com/for-real-labs/brickbuilder-ai/commit/adddba91), [rotation tolerance](https://github.com/for-real-labs/brickbuilder-ai/commit/fc111d1a), [seat backs and dish rims](https://github.com/for-real-labs/brickbuilder-ai/pull/375). Includes identical unprofiled parts at a free rotation. |
| Pins, bearings, sprocket and gear hubs, hinges, axle length and insertion order | [Reviewed interfaces](https://github.com/jjohnson5253/ldraw-nova/tree/d98e9fe6/ldraw_tools), [#363](https://github.com/for-real-labs/brickbuilder-ai/pull/363). The large-build case exercises both a short seat and a correctly placed axle. |
| Road contact, rolling clearance, seated tyres and inboard carriers before rims | [Connector and vehicle port](https://github.com/for-real-labs/brickbuilder-ai/pull/405), [truck chassis regression](https://github.com/for-real-labs/brickbuilder-ai/pull/422). CI installs the official library to exercise the tests in four vehicle orientations. |

## What stayed the same

All Pip model choices keep the same agent ID, parts palette and generation settings.

## Results

The original 258-piece Technic caddy fixture in the fork leaves the same two drive parts outside the main assembly in Pip. The publication check rejects it. The saved truck's measured rim and carrier positions and the full truck chassis were checked with the official library. The changes were exercised on existing geometry without rerunning an AI generation.

## Not verified

Clearance is checked for the supported insertion paths. Hand access, load-bearing strength and moving mechanism travel need physical testing. The fork's named vehicle examples and optional structural-contract tools remain specific to Nova. The [original port inventory](2026-11-26-pip-agent-nova-toolkit-checks.md) describes those differences.

## Where it lives

[Assembly review](../../backend/fable_agent/assembly.py), [instruction planner](../../backend/fable_agent/sequence.py), [Technic review](../../backend/fable_agent/toolkit/technic_review.py), [CI workflow](../../.github/workflows/test.yml).
