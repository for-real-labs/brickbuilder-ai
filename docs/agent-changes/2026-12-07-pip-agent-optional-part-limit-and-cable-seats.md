# Pip agent honors optional part limits and checks nine-stud axle seats

- **Date** 2026-12-07
- **Agent** Pip agent (`pip-agent`)

## What changed

Generation settings start with a blank maximum. Pip enforces a maximum when the user supplies it in settings or in a recognized prompt. New revisions record whether a saved 1,000-piece limit came from a request. Older revisions recorded the same number for both the fallback and a setting. A recognized prompt can establish that the older 1,000-piece limit was requested.

The connector registry now checks the 180-LDU shaft on the 60485 axle. Requests for a straight, continuous suspension cable with deck hangers retrieve both construction recipes, including when semantic search is unavailable.

## Why

A default of 1,000 rejected otherwise eligible large builds. On a bridge edit, eight nine-stud axles were seated in cross blocks but the checker lacked the measured shaft needed to recognize them.

## What stayed the same

The agent ID and its spending and turn limits still apply. Configured maxima and per-part inventory quantities are enforced on the finished model.

## Results

The saved 846-piece bridge draft passed the checker with all eight previously reported seats explicitly required. One fresh local Sol run produced an 820-piece bridge in five turns for an estimated $0.2488 in model usage. The report verified 388 declared joints and generated a 262-step assembly plan. The design uses a level center span, straight outer spans, and a deck hanger at each of its 20 splices.

## Not verified

Physical strength, balance and hand assembly were not tested. This change has not run on the hosted site.

## Where it lives

- [Pip web entry point](../../backend/src/requests/fableToBricks.py)
- [Saved part limits](../../backend/src/utils/prompt_parts_limit.py)
- [Cable splice recipe](../../backend/fable_agent/recipes/cable_splice.py)
- [Measured Technic parts](../../backend/fable_agent/toolkit/data/technic-parts.json)
