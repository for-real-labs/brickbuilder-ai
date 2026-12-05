# Pip builds more of the detail into the model

December 5, 2026 · Pip agent (`pip-agent`) · [Pull request #491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

For new builds, Pip uses the first draft to establish the subject's silhouette, the spacing between landmarks and the openings visible from the sides. It uses large bonded plates for requested scenery and leaves studs exposed where fittings attach. The user's reference, dimensions, inventory and piece limit take priority.

A worked ship recipe illustrates a 10-stud raked bow and a 16-stud molded bow, a lattice mast, a hinged crane and an open working gallery with a railing. Pip selects the recipe for new icebreakers and waterline models. Other subjects can still retrieve relevant recipes by meaning.

Default single-model Sol builds have a 40¢ AI budget. Optional example scripts have a 6,000-character allowance on new Pip builds. A targeted Sol repair receives the original brief and photos, current script, checker findings, connection rules and one current render. An unrestricted design round gets the full catalog and its requested views.

## Why

In a 978-piece waterline display, the ice and brick lettering used 327 pieces. The hull used another 398. That left 253 for the bridge, flight deck, helicopter, mast, funnel, crane and foredeck equipment. The full-size reference showed two distinct funnels and open areas aft. Representing these shapes in the construction had more visual impact than increasing the piece count alone.

## Compatibility

Pip keeps its existing agent ID, six-round limit and physical checks. The new 40¢ budget applies to fresh builds on the default single-model Sol route. Edits and explicit multi-model routing keep their existing cost settings. No extra design-model call is required.

## Results

Six independent runs used the same icebreaker brief, reference photo and 1,000-piece limit with the hosted search configuration. All six exported a revision with zero checker errors. Three finished normally and three exported the latest clean revision as a draft. They used 4–6 builder rounds and took 2.1–2.7 minutes each on the test machine. The exported ships ranged from 777 to 951 pieces. AI cost ranged from 16.5¢ to 25.7¢, averaging 20.1¢. Two control runs on the starting checkout with the same brief, photo and 40¢ budget both stopped with assembly errors at 18.6¢ and 19.9¢.

One 867-piece ship used 198 pieces for the ice and nameplate and 37 for its deck cranes, fittings and railings. It showed two raised cranes, separate capped funnels, aft hull openings and a flat plaque that left the hull visible. It cost 17.5¢. The crane arms were visibly stepped, and the bridge windows were pale in the render. The other ships varied in their crane and window construction.

![Checked 867-piece icebreaker with raised cranes, capped funnels and an open aft gallery](../assets/fable-agent/pip-waterline-icebreaker.png)

Four additional prompts exercised the general instructions. A Victorian station (14.9¢) and a twin-lens camera (11.9¢) finished with clean exports. A barn owl (13.8¢) and a small rural station (16.3¢) reached the round limit with unresolved assembly errors. Across all 59 exploratory, control and final runs, the generation ledgers and discarded planning calls totaled an estimated $11.25.

## Verification limits

The comparisons used local runs of the production builder with provider calls, the stocked parts catalog and the software renderer. Passing means the exported revision passed the software assembly checks. Physical assembly, load-bearing strength and a signed-in production rollout were outside this test.

## Implementation

[Build settings and retrieval](../../backend/fable_agent/app.py) · [Design and repair guidance](../../backend/fable_agent/prompts.py) · [Repair context](../../backend/fable_agent/lean.py) · [Ship construction](../../backend/fable_agent/recipes/waterline_bow.py)
