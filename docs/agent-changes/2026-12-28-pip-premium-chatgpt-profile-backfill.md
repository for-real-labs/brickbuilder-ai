# Pip Premium ChatGPT · One-time Brickwith profile backfill

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)

## What changed

The offline catalog now records measurements for the 1,416 supplier IDs outside the 200 existing profiles. Developers can test a model with `physical.analyze(parts, backfill=True)`. The extra profiles accept upright, stud-mounted placements only. A part must match its tested mesh and socket positions. Each placement still needs a real supporting stud, an available color and all the normal validation checks.

## Why

Supplier availability does not describe how a piece connects. For example, a handle plate can sit on a stud. That fit says nothing about whether its handle can support a clip.

## What stayed the same

The agent ID, default builds, generation commands, available colors and existing acceptance criteria are unchanged. The generator does not automatically select these parts. There is no runtime learning, scheduled job or notification.

## Results

| Evidence | IDs |
|---|---:|
| Production-library mesh and successful upright assembly fixture | 546 |
| Production-library mesh without a qualifying upright fixture | 840 |
| Supplemental local geometry, excluded from validation | 26 |
| Alternate ID or pose for comparison only | 4 |

The 546 fixtures cover 3,604 underside sites. Each uses a one-stud plate at every measured site. For 102 overhanging shapes a wider plate anchors those supports. Every fixture passes digital insertion replay and rejects a deliberately overlapping support. The seated fisherman gains coverage for 18 IDs across 76 placements. Its complete replay still stops at the fish, 64648. No paid builds or cost measurements were made.

## Not verified

A replay checks the modeled fit. Friction, real-world strength, pin and axle fits, clip grips, hinge travel and articulation remain unverified by this backfill. The four comparisons include a retracted pump (19482), a butterfly alias (93081a) and tentative matches for a holder (1941) and track (2827). None qualifies as an interchangeable mold.

## Where it lives

- [Measurements](../../backend/pip_premium_chatgpt/data/profile_backfill.json) and [tested mesh signatures](../../backend/pip_premium_chatgpt/data/profile_fixtures.json)
- [Manual measurement script](../../backend/scripts/backfill_workshop_profiles.py), [profile loader](../../backend/pip_premium_chatgpt/engine/backfill.py) and [tests](../../backend/tests/test_workshop_backfill.py)

From `backend`, set `LDRAW_DIR` to the full LDraw library used by the app. Run `PYTHONPATH=. .venv/bin/python scripts/backfill_workshop_profiles.py --extra "/Applications/Studio 2.0/ldraw" --output /tmp/measurements.json` to compare measurements. The supplemental library is optional. Missing geometry is reported explicitly. The script never updates the tested list. Run `.venv/bin/python -m pytest -q tests/test_workshop_backfill.py` to replay the pinned fixtures.

Bounds and coordinates use local LDraw units. Stud rows contain XYZ and the outward normal. Candidate sockets are XYZ locations where two horizontal mesh slices surround a stud. Port rows contain type, XYZ, axis and length. Cylinder rows contain an inside flag, base XYZ, axis, length and radius. Primitive rows contain a name, origin and transformation matrix. Only the tested underside sites are enabled. Mechanical measurements are retained for inspection.

Measurements use the [LDraw Parts Library](https://library.ldraw.org/) and its contributors, with attribution and license information in the source part headers. The supplemental measurements use locally installed Studio geometry. No source meshes are bundled here.
