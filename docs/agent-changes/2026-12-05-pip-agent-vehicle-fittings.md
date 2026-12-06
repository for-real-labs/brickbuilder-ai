# Pip agent adds small vehicle fittings

- **Date** 2026-12-05
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

Pip plans visible hardware before filling vehicle walls and decks. A worked example shows how to leave studs for grouped intakes and how to seat a wall louver. A new helper builds 15 fittings, including flush grilles, raised vent banks, a radiator and a service hatch. The icebreaker foredeck also incorporates two inset grates. Four grille bricks replace plain sections of the machinery-house walls.

## Why

The previous brief asked for small features but often left large vehicle panels smooth. A ribbed wall and grilles over a machinery casing in the repository’s Ocean Explorer model demonstrate how fittings can identify a working part of the vehicle.

## What stayed the same

The model, six-round policy and 40¢ generation ceiling are unchanged. The new first-draft example applies to fresh Pip builds. Archived scripts retain their existing geometry.

## Results

A local comparison used a reference photo and brief for an icebreaker, and text-only briefs for a cab-over tractor and a diesel switcher. Six baseline runs produced five checked exports. A prose example alone also produced five of six. Adding the helper with a single optional call produced four of six, none of whose exported scripts called it. With the explicit placement example, all six exports called the helper. The three final icebreaker runs, after adding the foredeck grates and machinery-wall louvers, all published at 12.8–24.2¢. They contained 19, 24 and 14 grille bricks or grille tiles, compared with 11 and 9 in the two baseline ships. The two final trucks cost 10.2¢ and 12.8¢, and contained 6 and 10 grilles against 4 in each control. The two locomotives cost 12.9¢ and 14.6¢ and produced checked drafts with 11 and 10 grilles. The one checked baseline locomotive already had 11. Across those seven final runs, four published normally and three used a checked draft. The helper list grew by 549 UTF-8 bytes and the fresh-build brief by 830.

## Not verified

Small samples across three subjects. Production traffic, physical assembly and broader effects on other vehicles were not tested.

## Where it lives

`backend/fable_agent/helpers/fittings.py`, `backend/fable_agent/prompts.py`, `backend/fable_agent/recipes/waterline_bow.py`, and [Fable helpers](../fable-helpers.md).
