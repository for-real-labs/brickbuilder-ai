# Pip Premium ChatGPT · One-time Brickwith profile backfill

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)

## What changed

The offline catalog now records measurements for the 1,416 supplier IDs outside the 200 existing profiles. Physical analysis and export use tested profiles by default. The first 546 profiles require upright stud mounts. A further 526 profiles each allow one measured pose on a named mating part. The assembly planner uses the joint’s withdrawal axis to check insertion and replay. Each placement must match the recorded geometry and pass inventory, support, clearance and assembly checks.

Pip compares each prompt and the features it identifies in text or photos with all 1,616 supplier names and IDs. Uncommon matching words carry more weight. It offers up to 24 choices with sample colors and measured dimensions where available. The shortlist includes parts with missing mounts.

A designer can request up to eight details or connection reviews per draft. `preferPart` tries the chosen part and required adapters at an upward stud after building the core. A failed check leaves the core intact and tries the specified alternative, if any. `flagMount` records a structural or other connection the designer cannot express. It adds no geometry.

The private build notes expose `part_gaps` across reviewed candidates, including losing drafts. Each entry identifies the candidate, selection status, section, part and intent. Placement checks include the requested position, color, orientation, seat, failure reasons and actual substitute if used. Agent requests describe a proposed alternative separately. Only explicit preferences become flags. A search result alone is insufficient.

## Why

Supplier availability does not describe how a piece connects. For example, a handle plate can sit on a stud. That fit says nothing about whether its handle can support a clip.

## What stayed the same

The agent ID, existing commands, available colors and acceptance criteria are unchanged. Existing saved assemblies retain their original placements. There is no runtime learning, scheduled job or notification.

## Results

| Evidence | IDs |
|---|---:|
| Production-library mesh and successful upright assembly fixture | 546 |
| Pin or pin hole | 144 |
| Axle or axle hole | 129 |
| Bar socket or clip | 167 |
| Joint-8 ball socket in one fixed pose | 4 |
| Additional single stud or socket fit | 82 |
| Production geometry held out | 314 |
| Supplemental local geometry, excluded from validation | 26 |
| Alternate ID or pose for comparison only | 4 |

The 546 fixtures cover 3,604 underside sites. Each uses a one-stud plate at every measured site. For 102 overhanging shapes a wider plate anchors those supports. Every fixture passes digital insertion replay and rejects a deliberately overlapping support. The next 526 fixtures include a connected base, the exact mating part and the candidate. Each pose has a mesh clearance check, a transverse displacement check and a complete assembly replay. Only the measured mating pair may share an envelope. For flexible pin lips and Joint-8 balls the digital check allows local compression at the connector. All other pieces remain obstacles. Each pose is also tested with a one-unit placement error.

The [870-part audit](2026-12-28-pip-premium-chatgpt-connection-audit.csv) records the tested mount or the remaining issue for each ID outside the first 546. Of 344 held out, 179 lacked a matching connector rule, 103 failed clearance or seating checks, 31 lacked a successful supported replay, 30 lacked an exact production mesh and one lacked a supported color.

The fisherman reconstruction now has a test case for all 27 previously unsupported IDs with supplier matches. Those tests cover the part types used in 119 placements, without verifying those placements in the model. The reconstruction fails at placement 46, a fish with a fractional coordinate. Ten other IDs lack direct supplier matches. No paid builds or cost measurements were made.

Exact-ID searches returned the intended item first for all 1,616 IDs. A local export test placed fish 64648 on bar 30374 and clip plate 15712. A separate draft tried hair 10048 on a head and recorded the missing rule and replacement 3024. These were scripted fixtures. The 344 excluded parts can be requested and flagged, but remain ineligible for export.

## Not verified

No live generation or model preference rate was measured. The shortlist adds prompt text and assembly checks can increase build time. There is no extra model call for ranking. A tested mount can fail in a crowded build or when a different mating part is requested.

A replay checks the modeled fit. Friction, snap forces, real-world strength, hinge travel and range of motion remain unverified. No arbitrary combinations of pins, axles, clips or ball joints are enabled. The four comparisons include a retracted pump (19482), a butterfly alias (93081a) and tentative matches for a holder (1941) and track (2827). None qualifies as an interchangeable mold.

## Where it lives

- [Catalog ranking and placement](../../backend/pip_premium_chatgpt/engine/stock_choices.py), [designer commands](../../backend/pip_premium_chatgpt/engine/prompts/design.txt) and [review notes](../../backend/pip_premium_chatgpt/engine/notes.py)

- [Fixed mating poses](../../backend/pip_premium_chatgpt/data/mechanical_fits.json), [connection rules](../../backend/pip_premium_chatgpt/engine/mechanical.py) and [offline joint checks](../../backend/scripts/check_mechanical_fits.py)
- [Measurements](../../backend/pip_premium_chatgpt/data/profile_backfill.json) and [tested mesh signatures](../../backend/pip_premium_chatgpt/data/profile_fixtures.json)
- [Manual measurement script](../../backend/scripts/backfill_workshop_profiles.py), [profile loader](../../backend/pip_premium_chatgpt/engine/backfill.py) and [tests](../../backend/tests/test_workshop_backfill.py)

From `backend`, set `LDRAW_DIR` to the full LDraw library used by the app. Run `PYTHONPATH=. .venv/bin/python scripts/backfill_workshop_profiles.py --extra "/Applications/Studio 2.0/ldraw" --output /tmp/measurements.json` to compare measurements. The supplemental library is optional. Missing geometry is reported explicitly. The script never updates the tested list. Run `.venv/bin/python -m pytest -q tests/test_workshop_backfill.py` to replay the pinned fixtures.

Bounds and coordinates use local LDraw units. Stud rows contain XYZ and the outward normal. Candidate sockets are XYZ locations where two horizontal mesh slices surround a stud. Port rows contain type, XYZ, axis and length. Cylinder rows contain an inside flag, base XYZ, axis, length and radius. Primitive rows contain a name, origin and transformation matrix. Each mechanical record binds both meshes, the relative translation, rotation and withdrawal vector to its replayed fixture. The transform is expressed in the mating part’s coordinate system.

Measurements use the [LDraw Parts Library](https://library.ldraw.org/) and its contributors, with attribution and license information in the source part headers. The supplemental measurements use locally installed Studio geometry. No source meshes are bundled here.
