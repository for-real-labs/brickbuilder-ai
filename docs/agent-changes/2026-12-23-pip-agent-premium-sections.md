# Pip agent Premium builds in sections

- **Date** 2026-12-23
- **Agent** Pip agent (`pip-agent`)
- **Pull request** [#630](https://github.com/for-real-labs/brickbuilder-ai/pull/630)

## What changed

For detailed Premium designs, Opus is prompted to choose two to six assemblies in mounting order with `plan_sections`. It can still choose a direct build for a simple model or a complete blueprint.

Each `assemble` call adds one section to the last accepted script. Pip checks and renders the combined model before advancing. A patch can adjust both sides of a joint, even if the support lies several sections back. A change confined to existing work can only affect the preceding section. The code checks the edited sections and the resulting geometry. It cannot infer the purpose of an edit. A fresh assembly attempt starts again from the last accepted script. If a runtime error leaves the previous model intact, Pip keeps the unbuilt section script as a separate patch target. It cannot become a checkpoint or publish until a successful build, check and render. Section notes record the next attachment points. The web progress message shows the section number.

Pip also processes independent research requested alongside a plan, assembly or patch. It requires relevant subject words before recommending a specialist recipe based on broad synonyms. The shared plant helper now aligns the stud of part 32607 on sprouts, seedlings and bamboo.

Plans with more than three sections get two additional builder turns per extra section for assembly and repair. A six-section plan starts with 22 construction turns. Once three sections have passed, a plan with fewer than two turns left per remaining section can receive a single extension. It adds three turns per remaining section and one research turn, at most ten in total. The original deadline and any explicit spending limit still apply. The visual review waits for the last mount. If that mount uses the last turn, Pip still gets a delivery decision and, when the reviewer requests it, one patch. An unfinished plan cannot publish a passing base as a draft.

Premium now loads reference geometry during planning. For indexed examples, Pip reads literal placements and renders two views of each model. Examples requiring unsupported code stay available as text. The decoder never executes example scripts. A local caller can supply complete LDraw models through `construction_references` instead of automatic selection. This requires a plan. Customer photos stay separate from the construction references. Session-local model IDs let Opus name a focus placement for each section, then inspect a different region with `extract_ref`. During assembly the active area shows up to 48 nearby placements with their rotations. The visual reviewer sees the customer brief and the actual model.

During construction, `find_refs` can also locate part numbers and descriptions in the models Opus studied. A region includes the three placements on either side in the source file, when present. This can keep a connector in view even when a long piece puts it far from the focus point. Lookups and regions include assembly notes from installed LDraw part headers. When the visual reviewer requests a change, the builder receives the selected regions again and is asked to refine one feature and its mounts at a time.

Premium now accepts installed LDraw parts and colors, subject to the existing placement, joint and assembly checks. Set `PIP_PREMIUM_OPEN_PALETTE=0` to restore the supplier restriction for new Premium builds. An explicit inventory always takes priority. Store the palette policy in the saved design so later Standard edits can replay the original helpers and keep the existing off-catalog quantities. Supplier pricing and ordering still use the actual supplier catalog.

## Why

A full owl revision failed when its head came loose. Replaying its body and both new feather assemblies without the head change passed at 922 parts. Testing mounted groups independently can preserve useful work.

## What stayed the same

The existing Premium option keeps its id, model, effort, checks, example library and credit price. This adds construction tools to the same agent. Direct builds and plans of up to three sections retain 16 construction turns. Standard generation and edits keep their existing routes and can also use the corrected leaf placement. No study assets ship here.

## Results

The local clockwork owl study used one sample per condition. A baseline build took 15 builder rounds, 23m 28s and $4.47 for 707 pieces. A separate experimental two-pass plan produced a wider 1,508-piece owl for $4.52 in 27m 11s. That variant changed several inputs.

In a follow-up, six manually chosen stages and five Opus repairs recovered a failed 818-piece draft at 835 pieces for an additional $0.66 in 4m 15s. In a separate prototype, Opus chose six groups and built a 160-piece stand. Three torso attempts hit the study's 16,000-token output limit. That partial trial used five calls and $1.48 in 11m 25s including setup. The app retains its usual 48,000-token ceiling.

I fitted earlier Pip assemblies to the stand and tuned the wing sweep locally. All six stages passed through the new tools. Five model decisions on the adapted sections took 50 seconds and added $0.15. The resulting 1,020-piece owl has broader, individually angled feathers. The export and its replay matched after syncing two auto-substituted gear colors in the local script. The assisted cost excludes prior development and generation.

Two unassisted trials used the initial 16-turn implementation. With the existing library, Opus chose five groups. Its wing repair needed to change the torso. The initial tool rejected that edit, so Opus combined wings and head on the next attempt. Geometry passed at 1,107 pieces, but only four groups had been accepted. The run stopped after 18m 29s and $4.04 without publishing. Replaying the blocked edit with the adjusted joint rule passed with 938 pieces before adding the head.

With additional views and sampled placements from three converted set examples, Opus chose four groups and finished a 945-piece owl with individually angled feathers and a boxy torso. It took 12 builder turns, 15m 18s and $3.53. Replaying the exported model required the ordinary color repair. The first two runs made 16 reference queries. A local replay reduced recipe suggestions from 28 to eight, removing matches such as suspension hangers for decorative gears. The new shared leaf placement also passed a single-stud fixture for all three plant styles. A neighboring tile can still interfere with the leaves.

In a separate continuation of the library run, I replayed the previous wing repair and let Opus resume on the head. The five sections passed at 1,163 pieces on builder turn 18. After a visual review and two more turns, the result was a checked draft with 1,190 pieces. This took 24m 04s of active time and $4.93 including the shared first 14 turns. Of that, $1.89 was new usage. The eyes were prominent but the face still looked square. A repair involving the head and an earlier torso plate led to allowing a combined change on both sides of a joint across intervening sections.

The initial loop also dropped research requested after a construction call. In a wider owl trial a lookup requested alongside the plan would have flagged an unavailable eye plate seven turns before it failed a build. Replaying nine missed lookups from the three trials kept only 52 of 101 requested part records under the 9,000-character allowance. Premium now compresses oversized batches, keeping dimensions and stock ahead of surface detail. The replay retained 101 of 101 part headers under the same allowance. A missed component trial also passed with two measured support contacts. These are tool replays. They do not measure the effect on final appearance.

The geometry study used four private local models totaling 2,591 placements. The preflight decoded the exact text passed to the provider and checked all part IDs, colors, positions and orientation matrices against the four source files. One missing mesh affected two placements in the elephant preview. The planner received both placements. No source files from this study are included in the reference library.

One unassisted elephant run with full geometry took 21 builder turns, 20m 56s and an estimated $5.19. Its 869-piece export passed the checks and exactly matched the script replay. It used 273 pieces outside the supplier catalog. A Standard edit replay with preserved quantities retained all 869 placements. Without that policy 199 placements changed and the replay failed.

The builder initially missed a curved tusk tip. The nearest placements around the root omitted the tip, and searching by part number missed the loaded model. A local replay using the angle and offset in the part header assembled the tip successfully. In a separate continuation with the updated mounting notes, Opus made four curved tusks but lost the prominent ears. Transferring just that module to the earlier model produced a checked 839-piece replay. The transfer was manual. The final refinement prompt and the new search were added after the first generation.

In a full-reference owl trial, the body and head passed on turns 14 and 18. The first wing script crashed while choosing feather spacing. The failed assembly cost $0.86 and its source disappeared from the next turn. Replaying this crash with the recovery change preserved the entire 7,789-character attempt and offered a patch without changing the checked 2,587-piece model. This replay shows the script is recoverable. It does not measure the quality or cost of the next model decision.

On turn 21 of the same trial, Opus mounted the wing spars, flight feathers and coverts together. The combined owl passed at 3,407 pieces. Pip still had two stages pending, so it stopped without delivering at 22 turns, 52 minutes and $9.25. Splitting the script at the three wing routines produced checked models of 2,741, 3,197 and 3,407 pieces. All placements in the last replay matched. A separate unedited continuation of the original session reached six accepted groups and 3,563 pieces at turn 25. This led to the bounded extension and the instruction to keep later details separate.

## Not verified

The final workflow has no unassisted end-to-end production benchmark. The study does not establish typical cost, durability or physical buildability.

## Where it lives

- [Model geometry](../../backend/pip_agent/reference_geometry.py), [palette](../../backend/pip_agent/palette.py) and [geometry tests](../../backend/tests/test_pip_premium_geometry.py)
- [Section planning](../../backend/pip_agent/premium_sections.py), [workflow](../../backend/pip_agent/research.py) and [agent loop](../../backend/pip_agent/lean.py)
- [Web progress](../../backend/src/requests/pipToBricks.py) and [section tests](../../backend/tests/test_pip_premium_sections.py)
