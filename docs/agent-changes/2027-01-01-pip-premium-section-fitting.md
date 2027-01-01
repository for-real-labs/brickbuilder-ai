# Pip Premium · Fit measured sections to existing supports

- **Date** 2027-01-01
- **Agent** Pip Premium (`pip-premium`)
- **Pull request** [#694](https://github.com/for-real-labs/brickbuilder-ai/pull/694)

## What changed

- Permit reviewed section and technique archives without publishing their source as a body. Registration verifies the source and hashes each ordered selection. The first three sections cover a hound head, one repeatable paw, and an upright tail. Four measured lessons cover ears, muzzle, toes and taper.
- Search inferred features locally for the persistent builder. Require a section label match and reserve room for examples from outside the selected body. Keep inferences optional.
- Show matching sections and their lessons to the builder. The builder can inspect measured placements and call `@fit_section` for one or more supports. The tool generates editable `studyLocal` placements from the geometry. The builder chooses the cuts and tests the result.
- Propose shared supports by matching part design, position and orientation, ignoring color. A repeated mount needs the same local support pattern. The builder can also pair a source and target support of the same design by index. Fits are provisional. A supported part is not proof of a connection.

## Why

A short prompt often leaves features implicit. The previous lookup skipped these features and the builder saw mechanism suggestions such as a bird's swivel for a neck. On a recorded planning pass for “a dog”, the previous keyword path selected only dragon legs even with the new library records present. The updated path found all three external sections.

## What stayed the same

Same agent ID and job budget. No changes to Standard, vehicle matching, the indexed graft solver, physical validation, export checks or the requirements used by the reviewer. Inferred queries use local search without extra model calls. The mechanism index still has 263 entries. The new examples add no hard-coded mounts, donor IDs or removal lists to the engine.

## Results

One fresh worker generation using live model calls and the prompt “a dog” selected the Medieval Dragon and all three sections. It cost $0.54 and took 112 seconds across five builder turns. Drafts one and three passed. Draft two had detached trim. The selected third draft had 440 pieces and 347 guide steps. An independent comparison found 351 retained dragon placements and 58 fitted additions matching the source dog in part, pose and color. These included 39 head pieces, three toes per paw and seven tail pieces. The tail is fixed. The remaining 31 additions came from the builder.

The approved source passed the library verifier. The fresh export passed inventory, assembly replay and ordered placement and step-direction comparisons through the BrickBuilder reader. The first, middle and last instruction steps opened in a browser.

## Not verified

A single trial on a shared body cannot establish general success across unrelated models. The local fitting tool handles rigid sections of up to 80 pieces with integer offsets and quarter turns in the chosen support frame. More complex geometry still needs manual adaptation by the builder. No physical build or production rollout.

## Where it lives

See `backend/pip_premium_chatgpt/engine/{features,portfolio,section_fit,studio}.py`, `backend/scripts/register_workshop_study.py` and the reviewed hound details archive under `backend/pip_premium_chatgpt/reference/portfolio`.
