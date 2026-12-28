# Pip Premium ChatGPT · Part search tags and accessory mounts

- **Date** 2026-12-28
- **Agent** Pip Premium ChatGPT (`pip-premium-chatgpt`)

## What changed

Pip searches for shape, use, body region and connector terms alongside supplier names. Exact IDs still rank first. Each matching word gets full weight for a supplier name, 78 percent for a specific tag and 28 percent for a broader use. Ranking uses keywords only. Search uses the same catalog for text and photo features. A part can be suggested even if Pip needs a new connection rule to place it.

Pip now recognizes additional fittings on hollow posts, heads, small pin receivers and recessed surfaces. A single stud already used by one of these fittings cannot accept another piece. When a neighboring support overlaps the rectangular bounds of a curved accessory, the validator checks the actual surfaces at rest and throughout withdrawal. Windscreen 22483 can use its stocked Medium Nougat finish.

## Why

The [original backfill](2026-12-28-pip-premium-chatgpt-profile-backfill.md) left 344 IDs without a tested placement. Some had clearance around their supports that the rectangular bounds hid. Some searches missed useful shapes because the supplier name described a different use.

## What stayed the same

The agent ID, model calls, part preference commands, assembly replay and reporting stay the same. The search index uses local records. No learning job or external service runs. To add a design use, edit the per-ID terms in `part_tags.py` or add `part_keywords` to an example section or technique for that specific part. A search hint grants no mounting permission.

## Results

All 1,616 IDs have 10 to 23 distinct additional terms after normalization and removal of name tokens. The median is 15. The tests enforce the minimum per ID. Exact-ID searches returned each corresponding part first. Local checks returned the hand for “palm fingers” and the fish for “trout”.

Of the [344 audited parts](2026-12-28-pip-premium-chatgpt-344-mounts.csv), 126 passed a fixed assembly fixture and a separate scripted Lua placement on a supported column. This adds 69 stud sockets, 39 bar stems, 10 bar sockets, five small pins and three pin holes. Coverage reaches 1,398 IDs. Of the remaining 218, 183 failed seating or clearance for the tested poses, 30 lack an exact production mesh, three lacked transverse contact and two failed supported assembly replay.

## Not verified

These tests cover specific static poses. For example, hair 10048 fits post 3062b in this fixture. Attaching it directly to a head requires separate evidence. Moving joints, real-world strength, paid model selection, latency and live generations were not measured.

## Where it lives

[Design uses](../../backend/pip_premium_chatgpt/engine/part_roles.py), [tags](../../backend/pip_premium_chatgpt/engine/part_tags.py), [ranking](../../backend/pip_premium_chatgpt/engine/stock_choices.py), [fixture checks](../../backend/scripts/check_mechanical_fits.py), [validator](../../backend/pip_premium_chatgpt/engine/physical.py) and [regression tests](../../backend/tests/test_workshop_backfill.py).
