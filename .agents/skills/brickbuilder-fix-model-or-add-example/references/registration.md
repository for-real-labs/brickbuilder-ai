# Register approved knowledge in Pip Premium

Read the verification steps before approval. Register only after approval of the exact model and a request to save. Work from the app repo root. Target `backend/pip_premium_chatgpt`. The standalone experiment and other Pip variants have separate loaders.

## Mandatory verification

Use the repository root, the backend Python environment, LDraw, Node and the locked frontend dependencies (`npm --prefix frontend ci` if missing). Set `revision` to the private output folder from `review_build.py`. Use an isolated temporary workspace for source files and intermediate geometry.

```sh
backend/.venv/bin/python .agents/skills/brickbuilder-fix-model-or-add-example/scripts/verify_example.py "$revision"
```

This read-only run must pass during conversion before showing the result for approval. Repeat it at registration. It checks the repository Brickwith snapshot and active supplier catalog, expanded SKU quantities, the saved assembly, the placement digests, parts list, guide and actual frontend reader. Viewer steps can split large groups. They must still match the ordered model and verified parent steps, including directions and preassembly. Open the locally generated guide and check the first, middle and final steps plus complex joins. Never run an imported HTML guide as trusted code.

Show the final model, substitutions, verified part count and guide results. On failure repair the working model, regenerate in a fresh directory and repeat. If blocked, save nothing. Keep only the final approved revision and its evidence. Source citation and licensing metadata must survive cleanup.

## Establish the scope for replay-verified builds

For a direct addition, use the same checks as a repaired build. Review the [source and comparison evidence](add-example.md) again. Match the placement numbers and ordered digest to the checked export before grouping sections. Keep only the verified parts, attachment procedure and useful lessons. Preserve shareable source and step attribution. Never include private page captures or unverified placements in the public record. Reuse existing entries when nothing differs.

1. Match the pictured revision to the private `review.json` and the checked `model.ldr` beside it. Require an export, assembly replay, no weak links and a successful match if requested. When converting Lua, run `review_build.py` with `--match` against that LDraw file and automatic repair off. Reject a mismatch. The checker uses the backend environment, a C++17 compiler and `LDRAW_DIR` or `~/ldraw`.
2. Review the original feedback against the accepted views. For each useful difference identify the symptom, what changed, the required mount or dimensions, why it works and when to avoid it. Search existing entries for the same method or example. Amend a matching record once. Do not invent a new technique, successful application or approval to fill a category.
3. Keep private inputs, customer identifiers, URLs with tokens, original conversation, paid reference images and untrusted code out of Git. Use only shareable geometry and preserve author, source and license. For a limited request keep the work within that scope. For limited sharing, verify the complete host privately and publish only the approved scope. A standalone subassembly submitted as its own example needs its own complete verification.

## Choose what to publish

Prepare one private reviewed brief using the fields below. Keep both host digests and the full replay checks in every case.

| Approved scope | Brief | Expected preview |
| --- | --- | --- |
| Whole model with reusable details (default) | Omit `sections_only` and list sections with their nested techniques | One selectable model plus those sections and lessons |
| Model only | Omit `sections_only` and use `"sections": []` | One model only |
| Sections and their lessons only | Set `"sections_only": true` with a nonempty selection | No model and only the approved details |

For the last case see [the measured section brief](../../../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-hound-details.json). For each section set its own `ordered_sha256` using `fingerprint([parts[i - 1] for i in section["placements"]], ordered=True)` from `engine.portfolio` on the verifier's replayed parts. Respect the listed order. Inspect the shareable brief for sensitive metadata. Keep unrelated host geometry private. Do not create a second section-only study to accompany a whole model.

Before proposing the save, run this local preview. It repeats verification, exercises the writer in a disposable directory and lists the model, section and lesson IDs. It leaves the live portfolio and mounting index untouched.

```sh
backend/.venv/bin/python .agents/skills/brickbuilder-fix-model-or-add-example/scripts/verify_example.py "$revision" --preview "$private_brief"
```

Compare the IDs with the pictured proposal. Correct discrepancies before requesting approval. Preview checks archive contents. Follow [reuse checks](reuse.md) to verify search, actual fit and movement separately. Use a private staging copy for prepublication retrieval tests and rerun against the saved library after authorization.

## Show proposed metadata

Run the same private preview with `--metadata` appended to `--preview "$private_brief"`. It returns the records produced by the real writer, including expanded search text, resolved part lists and the one-based placement numbers from the brief. Match the records to the verified revision. Keep untrusted file contents, private paths and internal digests out of the user-facing summary.

Show the actual proposed values in chat before asking to save. Group repeated fields once and use compact tables for long lists. Link a complete readable field list when needed. Counts, IDs or a file alone do not explain the proposal.

- **Example** — Give the title, ID, domain, author, source, license status, shape, search phrases, overall lesson and selectable status.
- **Each section** — Give its name, ID, parent, placement numbers, attachment points, key parts and their local keywords, search terms and reusable lesson.
- **Each construction technique** — Give its name, ID, linked section, feature and shape cues, parts, method, benefit and limits. Separate measured guidance from executable helpers. Include variant links and conditions where present.

Report omitted levels for narrower scopes. Separate observed test results from stored fields. If the proposal changes, regenerate the preview and show the differences. Use the existing approval step without adding another pause.

## Prepare the search terms

Complete the [keyword expansion and search checks](add-example.md#expand-and-test-search-terms) before publishing. Keep the original title. Each measured model, section and technique can include up to 32 short phrases in `keywords` and a mapping of verified part IDs to local phrases in `part_keywords`. Keep each phrase within 80 characters and the expanded field within 1200 bytes. For example, a hand section using a 15712 clip might include the following fields.

```json
{
  "keywords": ["hand", "grip", "holding a handle"],
  "part_keywords": {"15712": ["clip tile", "bar holder"]}
}
```

Name the clip separately in a grip technique only if that method uses it. Review figure synonyms added by the registration script. Keep aliases out of placement numbers, inventories, titles and approval digests. Use `register(parts, brief, directory=...)` in a temporary portfolio to check the candidate before saving to the real library.

## Choose the representation the engine reads

- **Additional car program for a replayable coupe or passenger car.** Put the checked workshop program in `examples/cars/<slug>.lua` and its matching `.json` beside it. Use `title`, `layout` (`coupe` or `passenger`), `profile` and `technique`. Add `sections` as a map of relevant `hood`, `nose`, `roof`, `wheels`, `side`, `tail` and `cabin` names to precise reusable advice. Narrow eligibility with `requires` and `section_fit` only for measured constraints. Use typed arrays of allowed values, for example `"section_fit": {"roof":{"mounts":["coupe"],"requires":{"rake":[48]}}}`. Verify `engine.car_library.registered`, `validated` and independent region ranking. A renamed MPD or an editor script cannot substitute for the Lua program.
- **Every new editable whole build, including cars and humanoids.** Use a measured study. Start from the checker’s `extraction.json` and the working record from the chat. Inspect the proposed groups and their renders. Confirm the one-based numbers against `placements.csv`. Include the necessary anchors from `connections_to_host` with each section. Prepare a private JSON brief patterned on `reference/portfolio/reviewed-ring-necked-pheasant.json`. Copy both digests from `review.json`. Set a unique slug `id`, a supported `domain` from `engine.features.DOMAINS`, public `title`, `author`, `license`, descriptive `shape`, general `lesson` and `sections`. Each section has an `id`, `feature` cues, `lesson` and a list of one-based `placements`. Include alternate terms the user or reviewer might actually say. Use an empty list for an explicitly example-only save. When useful sections exist, include them by default. The bundle records all parts, colors, poses and measured attachment sites. Use the exact file that produced the numbered list.
- **Measured techniques.** Extract any new transferable solutions into the appropriate section’s `techniques` array. Follow the [lakehouse example](../../../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-autumn-lakehouse.json). Each record has `id`, `feature` terms, `shape` cues, `how`, `benefit` and the key `parts` IDs from that section. These become independently searchable as `technique:lesson-<build>-<id>` and link to the worked assembly. Reuse existing methods when applicable. For an approved car, put the replayable body in the car library and add any new measured methods with their own supporting study, avoiding duplicate whole-body suggestions.
- **New technique or learning.** Put transferable guidance directly in the searchable section lesson or the matching method. Native methods live in `engine/techniques/*.json` arrays. Each needs a unique lowercase hyphenated `id`, `mounts`, `feature`, `shape`, `how`, `benefit` and relevant `parts`, `requires` and `example`. Confirm that `techniques.suggestions` supplies the mount for the intended subject. If a new construction is needed, implement and document the supported helper and instrument only its successful branch using `technique("id")` in the trusted Lua library or an equivalent verified command. Exercise the real sandbox and replay. Comments do not prove use. Keep observational techniques in the measured study when they have no executable implementation.

For the approved final study, set the brief mode to `reviewed`. From the repository root use this command only after the user has approved the specific revision and requested saving. It repeats verification, checks both brief digests, registers that geometry and refreshes the mounting index. Do not bypass it with the general importer or a visual study.

```sh
backend/.venv/bin/python .agents/skills/brickbuilder-fix-model-or-add-example/scripts/verify_example.py "$revision" --register "$private_brief"
```

This produces one inspectable JSON brief and one archive under `pip_premium_chatgpt/reference/portfolio/`. Compare existing records before replacing a study. Keep one active version per distinct lesson. Premium searches only reviewed archives for examples.

## Correct a record or link an alternative

Correct an incorrect rule at its source and rerun its original examples. Improve search cues when the method was right but missed. Keep a proven original intact when the new solution fits different geometry. Use a descriptive new ID and give it its own mounting constraints, evidence and retrieval tests. Do not transfer success counts. Group no more than one hop from the original.

For a measured section or technique add `variant_of` (existing original section or technique ID) and `use_when` (specific distinguishing fit) to its brief entry. See [the two toucan bill designs](../../../../backend/pip_premium_chatgpt/reference/portfolio/reviewed-perched-toucan.json). Native techniques can use the same fields and must specify their real `mounts` and any hard `requires`. For a replayable car keep a separate checked program and its own `section_fit`, and link any measured alternatives in its study. For an imported record, add an overlay study so the next Standard rebuild preserves it.

Verify the old case, the new case and an incompatible case. Simulate an unresolved critique for that feature. A close linked choice can reappear in the existing review shortlist. Confirm which options were shown and what was actually tested. Never claim a second build from a shortlist alone.

## Verify and report

- Use a fresh process. Inspect `engine.search_catalog.registered_records()` for `body:<slug>.lua`, `section:<slug>.lua/roof`, `body:study/reviewed-<id>`, `section:study/reviewed-<id>-<section>` or `technique:<id>` as applicable. Exercise `features.refresh`, `features.blocks` and `techniques.suggestions` with real feature wording, a related paraphrase and an incompatible target. Confirm the right image, section and instructions actually reach the designer. Check one distinctive part ID and a plain-language critique against the new section and technique. Follow `tests/test_workshop_portfolio.py`. Offline keyword tests need no provider calls. The existing embedding cache refreshes changed descriptions on later semantic searches.
- Add regression coverage and run `python -m pytest -q tests/test_workshop_*.py tests/test_fix_model_skill.py tests/test_pip_premium_chatgpt.py` with the backend environment. Recheck earlier builds if shared helpers changed. Record engine changes with the repo's agent change log. Keep user instructions for comparisons and releases. Saving knowledge and deploying it are separate actions.
- Finish with the summary required by [the skill](../SKILL.md#save-and-report). State the actual changes, what they fix, how to retrieve them and what passed. Report remaining limits or unsaved items.


## Check that Pip can adapt a reviewed Premium model

When a user approves the result of a link-based iteration and asks to upload it to Pip, bind registration to the exact last approved drawing. Retain original attribution and permission to share. Use the measured study route for every new editable drawing, including figures and cars. A car program alone can teach bodywork but does not automatically enter the editable source list. Keep the matched Lua as an additional asset when applicable. Reuse existing identical records. A new humanoid can use the generic section editor. A bespoke local joint rig like the seated figure requires its own verified frames.

Group each separable feature by its actual attachment boundary. Include both sides of a hinge in the evidence, identify which support stays on the parent, and check the ordering of overlapping groups. The last group owns a shared placement for edits. Give the torso, wings, bill, tail, wheel assemblies or other meaningful regions distinct IDs when they exist. Document which parts move together, the usable range, clearances and which connections must survive a redesign. Keep the reusable method under the section's `techniques` array in the brief. Registration indexes it separately. Separate hand-written files are optional.

For each approved whole build, follow [the editable example checklist](../../../../backend/pip_premium_chatgpt/README.md#editable-premium-examples). Keep the paired reviewed ZIP and JSON together. Give independently editable features separate section IDs and check which studs, covers and stock colors are usable. From `backend/` with the backend environment active and LDraw configured, run `python -m pip_premium_chatgpt.engine.study_edits <slug>` in a fresh process. Check the digest and part count against the approved drawing. Exercise the selection, edit compilation and replay checks in `tests/test_workshop_study_edits.py`. Confirm that a related request reaches this model and an incompatible request does not. Keep visual-only, Standard imports and unapproved candidates out of this path.

When generation testing is authorized, run one different subject or role using the ordinary Premium pipeline. Let Pip invent the change. Do not prebuild the requested accessory. Show the approved example and selected variant views, identify whether the prompt named the example, report the measured additions, removals and recolors, and check saved assembly replay and the guide. Flag failed or merely cosmetic changes. The variant stays private unless separately approved.

## Check assembly fitting

Group each mechanism with its support, bearing or clip, moving half and attached load. Describe the physical purpose, available clearance and what stays fixed. Preserve useful groups even when the new subject does not resemble the source. Give a rigid alternative if the interface is unsuitable. Never turn an unmeasured illustration into a verified assembly.

The reviewed registration CLI refreshes the Premium mounting index. For a new car, replaced source or manual registration, follow the [rebuild instructions](../../../../backend/pip_premium_chatgpt/ASSEMBLY_EXPERIMENT.md). Include the refreshed index in the same PR. Inspect entries beginning with the source slug and a colon, verify the corresponding geometry and run both fitting test files. Report a zero count honestly. A useful example can contain no safe detachable branch. Keep its measured sections and lessons independently searchable.

Check the source’s own entries in `data/mounts.json`, including IDs, extent and sockets. Resolve candidate keys with `assemblies.resolve` and test supported interfaces using `bearing_plan.bench` as in `tests/test_workshop_bearing_plan.py`. For example, a tilt hinge may support H while a turntable may support U, F or R. A preflight passes on a small fixture only. A failed or unsupported adapter remains a measured lesson if the source permits. Never manufacture a key, prescribe a particular donor or claim all indexed joints are executable. Check the original and related subjects and one incompatible case. Verify the entry on disk and the planner in a fresh process.

For an authorized trial use a different prompt without prescribing parts. Compare the target plan, offered keys, actual transfers, section fitting report, final guide and alternate poses. Identify the functional endpoints and keep independent loads separately named. Check the full pipeline including the initial payload pass. Compare `bearing-plan.json` trials with the owner report’s `bearing_plan`, `mechanism_decisions`, `reserved_bearings`, `assembly_transfers` and `section_fits` including `functional_goals`, `cover` and `combinations`. Distinguish candidates, bench checks, offers, actual installations, rejections and unknowns. A matching part number alone cannot establish transfer. Show the actual pose pair with the result. Verify that the lid seats, the wheel completes a turn or the actual load moves as appropriate. Distinguish demonstrated motion from an installed connector. Generated candidates remain private until approved in the existing admin workflow.
