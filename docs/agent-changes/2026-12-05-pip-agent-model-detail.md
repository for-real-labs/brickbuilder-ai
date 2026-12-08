# Pip builds more of the detail into the model

December 5, 2026 · Pip agent (`pip-agent`) · [Pull request #491](https://github.com/for-real-labs/brickbuilder-ai/pull/491)

## What changed

New builds start with the subject's silhouette, spacing between landmarks and openings visible from the sides. Once a default Sol build passes its assembly check, Pip can compare its render against the user's brief and references. If it finds a substantial visible omission, it uses a remaining builder round to patch the checked script. The existing clean revision remains available if the patch fails. Pip skips the visual review when there is no round left or less than 10¢ remaining.

For display ships, Pip can use a construction recipe directly by starting its script with `# include: waterline bow recipe`. It supplies shaped bows, a hollow hull with open side galleries, a glazed wheelhouse, side-mounted portholes, hinged booms, a vented machinery house, tapered funnels, a rescue launch and two mast constructions. The recipe gives mounting dimensions. Pip chooses the layout and can build other structures by hand. The saved script contains the actual definitions, so it can be edited and replayed independently of subsequent recipe changes.

Pip's CPU renderer lights curved parts and reveals the seam where two distinct pieces meet. A depth-based shadow brings out nearby fittings. This applies to the builder's review views and exported previews.

## Why

In the original 978-piece waterline display, the ice and brick lettering used 327 pieces. The hull used 398. Only 253 were left for the bridge, helicopter, flight deck, crane and other equipment. An initial prompt and worked-example experiment produced six checked ships at 16.5–25.7¢, but the cranes were often stair-stepped and the wheelhouse sides were blank. Passing the assembly check did not measure these omissions. Making a sideways porthole or a hinged boom a single script call removed the need for the model to reproduce its geometry from prose.

## Cost and compatibility

The existing Pip agent ID and six builder rounds are retained. Default single-model Sol starts have a 40¢ AI budget. Example scripts have a 6,000-character allowance on new Pip starts. Targeted Sol patches use the complete saved brief and original references, the current script, assembly rules and one current render. The optional visual review is charged to the same budget. Edits and explicit multi-model routing retain their existing budgets.

## Results

Six final runs used the original icebreaker brief, photograph, 1,000-piece ceiling and hosted retrieval settings. Five exported a revision that passed the assembly checks. Two finished normally, three returned a checked draft, and one reached six rounds with a building-order error. Costs for all six were 13.3–23.8¢. Each used six builder rounds and took 1.5–3.2 minutes locally. The five visual reviews cost 0.67–0.77¢ apiece, included in those totals.

The 902-piece, 23.8¢ example has twin inclined cranes, separate tapered funnels, round side-facing portholes, perimeter rails, a recessed hangar opening and a stern helicopter. The checker measured all 12 required joints and produced 251 instruction steps. Its bow still shows plate courses and its brick-lettered sign spans much of the base.

![902-piece checked icebreaker, shown from the starboard bow](../assets/fable-agent/pip-waterline-icebreaker.png)

With the final configuration, an orange harbor tug (15.1¢), twin-lens camera (12.2¢) and Victorian railway station (21.9¢) produced checked exports. A barn owl (13.7¢) reached the round limit with unresolved geometry. Two starting-checkout icebreaker controls at the same 40¢ budget had exhausted their allowances with assembly errors at 18.6¢ and 19.9¢. Across 99 control, exploratory and final generations plus discarded planning calls, the recorded AI spend was approximately $17.96.

## Verification limits

These were local runs of the production builder with provider calls, the stocked parts catalog and real LDraw geometry. The software checks cover geometry, connections and instruction order. Physical assembly and a signed-in production rollout were outside this test.

## Implementation

[Generation settings](../../backend/fable_agent/app.py) · [Design and repair guidance](../../backend/fable_agent/prompts.py) · [Visual review and repair context](../../backend/fable_agent/lean.py) · [Ship constructions](../../backend/fable_agent/recipes/waterline_bow.py) · [Preview renderer](../../backend/fable_agent/software_render.py)
