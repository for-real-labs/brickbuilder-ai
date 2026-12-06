# Pip retrieves equipment techniques and a named Polar-class layout

- **Date** 2026-12-05
- **Agent** Pip (`pip-agent`)
- **Pull request** [#491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

The vehicle example moved from the fresh-build prompt to a searchable engine-compartment recipe. The semantic ranker considers equipment ordinarily visible on a complete vehicle. Pip sees up to three optional suggestions plus required matches. Recipes with explicit subject names can supply a complete checked layout and include another recipe’s functions. The builder sees the outer assembly’s signature and the saved script includes the underlying construction.

The named Polar-class example has a 52-stud hull with a raked stem and wedge-brick shoulders, an enclosed bridge, two unequal funnels, paired midships derricks and launches, a marked flight deck and a helicopter. The ice plinth has a smooth plaque and broken floes alongside the bow and transom. The engine-room skylights are actual grille tiles on a light trim plate.

## Why

The prior icebreaker sometimes put a crane on the foredeck and left a staircase along the stem. In the first local routing experiment the equipment recipe missed two of eight ordinary positive vehicle briefs. With 200 extra real library descriptions added as candidate records, the uncapped ranker sent up to 82 suggestions on a single request.

## What stayed the same

The local production-path trials used Sol, six rounds, the normal catalog and assembly checks, and the 40¢ Pip limit. Exact names select the named blueprint on new builds. Other ships continue to use their own arrangement.

## Results

- Live Jev lookup alone classified the equipment recipe as expected for 16/16 development prompts and 14/16 held-out prompts. The two misses involved a cellular container carrier and a cruise liner. In the 200-extra-description stress test the capped search scored 15/16 on the development set, with at most four results including required matches.
- Four Polar Star runs used the same written brief and subject photograph before the recipe offered a runnable starting script. Two finished normally with both hinged derricks and all 18 forebody wedges. The other two failed to export after Sol attempted its own construction. The runs cost 11.3¢, 25.7¢, 5.6¢, 17.1¢. Typography was excluded from the visual comparison.
- The named recipe now supplies a two-line first build when the layout and scale match. All four subsequent trials started from it. One finished normally and three reached their round limit with an earlier assembly-checked revision available to export. They cost 12.3¢, 12.9¢, 18.2¢, 9.2¢. All four exports preserved the two raised derricks and 18 bow wedges.
- The final 64-stud container ship and three-funnel liner used text-only briefs. Both finished normally using their own layouts, at 10.7¢ and 12.7¢ respectively.
- The Polar Sea variant finished at 9.3¢ with 480 pieces. The script used pennant 11, an empty flight deck and no plinth as requested.
- Across 52 paid Pip builds, metered spend was $8.19. Standalone routing experiments added approximately $0.06. This covers the iterations on retrieval, the bow, the deck arrangements and the matched local controls.

The five local test suites passed 1,325 tests with six skipped.

Pip reproduces the forward bridge, vent banks, launches and helicopter deck. The bow courses, bridge corners and small fittings still look coarser than the visual reference. The container and liner controls have simpler hull sides.

## Not verified

The comparison is visual. Physical strength and live customer traffic were not tested. The small set of briefs and the sampled library descriptions do not establish retrieval accuracy for a future production catalog.

## Where it lives

[Recipe catalog](../../backend/fable_agent/recipes/README.md), [Polar-class cutter](../../backend/fable_agent/recipes/polar_class_cutter.py), [engine compartment](../../backend/fable_agent/recipes/engine_compartment.py), and [helper reference](../fable-helpers.md).
