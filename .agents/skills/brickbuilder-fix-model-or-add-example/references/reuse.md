# Test reuse across examples

Use the approved scope in [registration](registration.md#choose-what-to-publish). Work offline first. Keep experiments in private scratch directories. A library entry, editor capability and a generation decision answer different questions.

## Record five results per useful section

Use **passed**, **failed**, **untested** or **inapplicable** with one piece of evidence for each result. These are independent claims. A stationary roof can be useful without moving. An unsupported transfer limits that claim. The [mandatory verification](registration.md#mandatory-verification) of the source revision still applies in full.

1. **Found.** Run a short ordinary subject prompt with no example names, parts, donor IDs or feature hints. Inspect the selected starting body, inferred features and ranked sections and techniques separately. Check `features.refresh`, `study_edits.select` and the actual designer context. A feature inferred from the subject should reach section search. Repeat with a related subject, a functional paraphrase and an incompatible control. Record any manual cues separately. For section-only entries verify that the host is absent as a body.
2. **Extracted.** Inspect `@extract_assembly ID` or the measured drawing in `engine.section_fit`. Match the actual placements, colors, transforms, attachment faces and supporting pieces against the checked section. Mark the fixed support and entire moving load on a close-up. Identify which parts belong to the host, which are replaced and which can be repeated or mirrored.
3. **Automatically fitted.** Test on a different compatible body using the normal suggestions below. Record donor and host IDs, retained supports, removed and added placements, collisions and replay result. A suggested anchor or a successful script edit alone proves no fit. Require an actual built candidate with the expected parts and connections, physical checks and saved replay. Label manually aligned or rebuilt fits separately.
4. **Movement demonstrated.** Test the complete installed load as described below. Record the tested range and any limitations. A working donor joint alone gives no evidence about clearance in the recipient.
5. **Used in generation.** Only use an authorized run. Confirm actual retained geometry in the selected export and its guide. Distinguish voluntary use from directed trials. Show successful but discarded alternatives separately. When no run exists, say generation remains untested.

## Fit without an indexed mount

Follow the offline fixtures in `backend/tests/test_workshop_studio.py`. Use a scratch design and the selected host. Run `section_fit.prepare(design, name)` and inspect `section-options.json` for sections from other sources. A missing graft key need not prevent a measured fit. Inspect the inferred target, selected sections and support geometry if no option appears.

- In the body edit, clear conflicting original details and keep the required seats. Use `@fit_section ID NUMBER [NUMBER ...]` with proposed one-based anchors after `@edit_script` and before `@run_script`. The helper appends missing pieces with editable local transforms. Check the support pattern at every repeated site. Inspect both the generated script and the rendered result.
- If there is no proposal, try `@fit_section ID source:target` with identical support part IDs and one-based indices in the section and body respectively. Check orientation and clearance. Record this as guided alignment. For unlike interfaces measure a local adapter or use `studyLocal` and label it custom work. Keep target-specific code and permanent replacement coordinates out of the harness.
- Separate the appearance donor, structural support and mechanism. Compare the inherited joint with a compatible mechanism from another example. For an offered swivel, branch from a validated version with the unchanged fitted load and try `@fit_section ID NUMBER swivel KEY`. Inspect both seats and the whole payload. Keep the good version available. Prefer preserving sophisticated assemblies, including stylized proportions, through recoloring, surface edits or articulation when they suit the request.
- Try an incompatible support or obstructed pose and verify rejection. If the fit fails, record the specific mismatch and what remains reusable. Never add an exception for one subject.

## Verify function on the recipient

Check the contact graph on the full recipient. Cut the intended joint contacts and verify the complete moving group separates from the fixed structure with no rigid bypass or detached details. Check each independent load. Use the applicable `section_motion` and physical checks, sampling intermediate poses as well as neutral and endpoints. Inspect clearances against nearby pieces throughout travel. Repeat assembly replay on the saved pose and any alternate claimed buildable. Distinguish sampled movement from a continuous sweep and from a physical prototype.

Show the real installed close-up and comparable rendered poses. State the axis, angles or travel, sampling interval, limiting obstruction and whether the functional goal was met. For example, check that a lid actually seats or a wheel can make a full turn. With no supported motion, show the fixed installation and explain the limit.

## Review an authorized generation

Use the owner's **Build details** on demand or the private run's `build-notes.json`. Compare `retrieval`, `construction_studies`, `section_plan`, `mechanism_decisions` and `section_fits` against the candidate scripts and verified export. For each entry in `candidates`, resolve zero-based `tool_indices` into `tool_history` and `image_indices` into `images`. Check the candidate's `review`, recorded decisions, validation and the actual `selected` version. Mark absent evidence unknown.

Show inline pictures alongside the initial build, important experiments and chosen result. Explain which options Pip saw, attempted, validated, discarded or retained and why, using recorded notes only. Include the actual prompt, hints, version IDs, part counts and reported cost when available. A restored script can drop a previously valid mechanism. Check the final pieces before crediting it. Keep private notes, signed image URLs, trial geometry and user uploads out of published records. Never launch a paid comparison to fill an evidence gap without authorization.
