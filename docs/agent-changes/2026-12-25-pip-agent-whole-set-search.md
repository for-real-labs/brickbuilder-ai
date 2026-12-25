# Pip Premium finds whole sets and loads LDraw models before planning

- **Date** 2026-12-25
- **Agent** Pip Premium (`pip-agent`, `claude-opus-5-6-premium`)
- **Pull request** [#640](https://github.com/for-real-labs/brickbuilder-ai/pull/640)

## What changed

- Pip searches 17,900 sets by subject, year, theme, inventory colors, scale cues and explicit set number. The three leading results can supply set photos, palettes and characteristic parts.
- Where available, Pip opens the reviewed LDraw model for each set. When the exact file is absent, Pip can select a related model from the same theme. Each source carries the actual number, title and match type.
- The design team gets each whole placement file in a read-only workspace. Planning, engineering and integration also see complete documents directly when they fit the input budget. The final reviewer sees the original request and the candidate renders.
- The library adds the Mustang Hoonicorn and Bugatti Chiron. A malformed blueprint call now tells the designer how to distinguish the section key from the destination.

## Why

An earlier eight-stud sports car run could find a wheel section from a Porsche. The planner never saw a McLaren Elva or a Ford Mustang Dark Horse, because neither has a reviewed MPD in the local shelf. The separate catalog can find both before the planner chooses features.

## What stayed the same

Pip Standard, user photos, explicit inventory and piece limits, private libraries, sword presets, pricing, Opus 5.6 high effort and the publication checks remain unchanged. A reference supplied for study does not exempt a build from stock, fit, collision, assembly-order or visual checks.

## Results

The unchanged prompt “A blue sports car, 8 studs wide” retrieved McLaren Elva 76902, Ford Mustang Dark Horse 76920 and Bugatti Vision GT 77253. The corresponding related files were the McLaren Senna 75892, Ford Mustang Hoonicorn 77262 and Bugatti Chiron 75878. All three live downloads matched the reviewed placements. Planning received 762 placements across 28 sections. A separate White House lookup found an exact file for 21006 with 556 placements and 11 sections.

Four independent local Opus 5.6 builds used the same prompt, a $4 limit and no saved builders. Costs cover all model calls in each run.

| Configuration | Calls | Time | Cost | Pieces | Width in studs |
|---|---:|---:|---:|---:|---:|
| Existing Medium | 20 | 10m 00s | $2.07 | 198 | 8 |
| Existing High | 21 | 11m 33s | $2.41 | 203 | 8 |
| High with catalog photos and inventory samples | 20 | 13m 19s | $2.71 | 239 | 9 |
| High with catalog and complete LDraw placements | 16 | 12m 27s | $3.47 | 226 | 8 |

The last run included the three related MPDs in the planner input, which grew from 5,066 to 41,339 tokens. The plan cited the Mustang's axle spacing, Chiron wheel arches and Senna curves. The final low fastback had a raised wing, side intakes and fixed doors. It passed review with 15 independently checked systems, one connected assembly, 300 detected joins, zero detected collisions and 140 assembly steps. The catalog-only experiment passed visual review even though the full width including mirrors exceeded the request. Each setting was sampled once.

The local Premium, examples and web suites passed 284 tests. The live trials used local code during development. Follow-up edits improved credits, error messages and handling of duplicate matches.

## Not verified

No exact LDraw match was verified for those three catalog cars. The width hint estimates the common Speed Champions format from the release year and set size. A requested width still needs to be measured on the complete output. No hands-on build, physical strength test or live production rollout was performed for this change.

## Where it lives

- [Catalog builder](../../backend/scripts/build_premium_set_index.py) and [set search](../../backend/pip_premium/whole_sets.py)
- [LDraw matching](../../backend/pip_premium/whole_models.py), [design stages](../../backend/pip_premium/refinement.py) and [model credits](../../backend/pip_agent/examples/archive/NOTICE.md)
- [Rebuild and run instructions](../../backend/pip_premium/README.md) and [offline checks](../../backend/tests/test_pip_premium_whole_sets.py)
