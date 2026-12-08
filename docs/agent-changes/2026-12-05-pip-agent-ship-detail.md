# Pip agent · Raked icebreaker bow and raised bridge

December 5, 2026 · Pip agent (`fable-lean-v2-gpt-6.2-sol`) · [PR #491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

Pip can build an icebreaking stem that slopes forward five studs from keel to deck. Its wedge-shaped forecastle carries curved coamings, flanking rails, bollards and a capstan. A raised bridge combines three courses of walls, side-facing portholes, bridge wings and a wraparound window band under a tiled roof. A worked layout shows how these features connect to the machinery house and deck fittings. The sea-ice base can carry a compact, two-by-eight-stud sloped plaque.

These are optional constructions in the waterline recipe. The existing fine bow and low wheelhouse remain available. The builder keeps its agent ID, default Sol model and 40¢ limit.

## Why

A 902-piece Pip icebreaker used a ship-length brick-letter sign and a low bridge. It passed the assembly checks. We ran Claude Fable 5.2 at extra-high effort with the original brief and photo. A fresh build finished with 435 pieces for $4.78. A separate rebuild also received Pip’s script, Pip’s render and the benchmark image. It finished with 779 pieces for $6.71. Both passed assembly checks. The rebuild had a narrower base, a compact plaque, a taller layered bridge, portholes, inclined cranes and foredeck fittings. The two runs had different inputs, so the result cannot isolate the effect of the starting geometry from the additional benchmark image.

Pip’s earlier example selection included tractor equipment and a sailboat. In controlled trials, replacing the selection with bow, hull, railing and crane sections from the repository’s Ocean Explorer, Titanic and Maersk ships gave more relevant examples. The icebreakers still showed large signs and stepped stems. Giving Pip a complete Fable ship script improved plaque scale in two trials, but the supplied hull recipe continued to determine the bow silhouette. The shipped changes address that geometry directly.

## Results

Four independent icebreakers built with the new bow, bridge and plaque options exported models that passed the assembly checks. Three finished normally and one returned a checked draft. They cost 14.7–19.3¢. An oceanographic research vessel returned a checked draft at 13.2¢ and a harbor tug finished at 17.1¢. A second series on the integrated branch produced two finished icebreakers, one checked draft and one build-order failure at 15.6–19.8¢. Taken together, seven of eight icebreakers produced a checked export. The second research ship and tug finished at 9.2¢ and 13.4¢. Geometry and lettering varied between runs. Black plaques provide a face for a label. The stock catalog does not supply the requested inscription.

## Verification

The new hull passed the real-parts checks at all 27 supported lengths, from 38 through 64 studs. The regression exercises the translated layout, railings, sideways portholes, mast, funnel, crane, foredeck profile and plaque on real parts at three hull lengths. The comparisons used digital builds. Physical assembly was not tested.

[Waterline ship constructions](../../backend/fable_agent/recipes/waterline_bow.py) · [Real-parts regressions](../../backend/tests/test_pip_recipe_targets.py)
