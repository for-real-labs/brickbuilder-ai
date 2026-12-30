# Visual review in the generation workshop

The service runs the combined workshop strategy G. A supplied photo bypasses web image search. Working files exist only in the temporary directory for this job.

## Reference lookup for text-only requests

Sonnet extracts a public subject name, article title and matching set number when appropriate. The service can look up Wikipedia, Wikimedia Commons and catalog references. It limits download sizes, allows specific HTTPS image hosts and rejects redirects. The planner can keep one subject image and one set image or reject any of them.

## Inspecting a run

The following files live in the private job directory until the adapter finishes archiving the review.

1. `request.json` holds the brief and configuration. The workshop stores the original photo bytes in `inputs/`. If no photo is supplied, `reference-search.json` records the candidates and sources.
2. `target.json` holds the original instructions, selected references and numbered checks. The engine sends them into the first draft and each subsequent revision. Optional inferences remain separate from visible evidence. A failed planning call leaves the original brief as a fallback and records why.
3. `v1/validation.json` and the four rendered views describe the actual constructed parts after local repair. Each new version undergoes the same checks.
4. `critique-1.json` records the independent per-feature review. Later revisions use the same target IDs. An unavailable diagnosis leaves the verified build intact.
5. `vision-1-input.json` contains the actual revision instructions and identifies the inputs. `system.txt` records the construction rules. In compact mode the previous program and current renders accompany the original request and images. The engine keeps a distinct record of each revision.
6. A supported passenger car can receive one additional trial. An explicit designer alternative takes priority. Otherwise, a review can trigger a cabin adjustment or a local grille change, depending on whether the body study must be preserved. The previous version remains eligible. The engine groups identical render sets and checks the photo angle, outline evidence and close-ups before reusing a visual assessment.
7. `selection-inputs.json` and `selection.json` show the candidate groups, evidence and grades. Each reviewer receives the target list without prior verdicts. The base score combines visual quality (80%) and comparable feature coverage (20%) when there are comparable checks. A partial match earns one to three points out of four. Essential features carry double weight. Optional and unobservable checks do not count toward coverage. Incomplete or physically ineligible designs cannot win.
8. `final/` contains the winning program, LDraw export, parts, step-by-step guide and validation record. A digital replay does not establish grip strength or assembly access.

A build can spend up to $2 on model calls. Drafts, revisions, reference planning and review share a single job ledger.

## Independent reference and technique search

The workshop searches three kinds of knowledge independently. They include reusable construction techniques, whole car examples and local sections. Measured excerpts from the OMR library also receive search scores. Only registered examples that pass physical replay enter the visual shortlist. A new car needs a reviewed Lua file under `examples/cars/` and a matching JSON file with `title`, `layout` (coupe or passenger) and `technique`. Optional `profile` and `sections` descriptions distinguish the full silhouette from individual hood, nose, roof, wheels, side, tail and cabin details.

With `OPENAI_API_KEY` configured, the default `PIP_RETRIEVAL=auto` sends the indexed library descriptions and short feature queries to OpenAI's `text-embedding-3-small`. Queries contain the section, detected detail and any specific observation and repair. The embedding request excludes the photo, full chat, program and answer IDs. The first search after an edit embeds changed descriptions in batches. The shared SQLite index stores digests and vectors under `.cache/` on the worker host. A fresh host rebuilds it. Private query vectors and expanded phrases stay in the running job. Only aggregate use counts and hashed identities for deduplication persist in a second local cache.

Sonnet supplies three alternative phrases for each initial query. The ranker keeps the original text, gives it 60% of the combined query vector, and searches both literal and expanded terms. Once a visual review specifies an observation and a repair, automatic mode uses the detailed query directly. Independent embedding and keyword scores contribute 70% and 30% to the text score. Rare terms receive more weight. Only supplied part numbers can earn the separate exact-match bonus.

The local ranker checks mount and required dimensions before limiting the pool. A missing measurement fails a requirement. A technique in `engine/techniques/*.json` needs a unique ID, compatible `mounts`, `feature`, `shape`, `how` and `benefit`. Use `parts` for specific design IDs and `requires` for lists of permitted values by dimension. Use a shared `family` only for interchangeable variants of the same solution. The ranker offers at most three distinct methods per feature. Opus picks one or rejects all, with a short reason. The builder receives up to 16 distinct methods on the draft and 10 on a focused edit. It can use another supported tool. All executions still require physical validation.

The same `requires` format applies to whole cars. Optional `section_fit` entries may define `mounts` and `requires` for a specific region. Sections default to their donor layout. The photo study admits up to three matching whole-body layouts with at least 70% projected overlap. Every measured example competes independently for each eligible region, including cars outside the body shortlist. A region needs a landmark or dimensional measurement and at most 0.18 local error. Measured fit contributes 64% of the combined reference score and text 36%. The visual selector sees up to two close-ups per region, then chooses at most one body and three distinct regions. It may decline them.

Successful applications within the same layout or subject family contribute a bonus below 0.035. An accepted build needs successful assembly replay, no weak links, and a matching visible feature on the final review. A technique must also have executed in the selected program. A donor section must have won its Opus vote. A whole body additionally needs preserved geometry and matches on at least 75% of visible requirements. The history tracks associations with successful builds and cannot establish which technique caused an improvement.

`retrieval.json` and the saved build notes identify decisions, declines, any fallbacks, cache use and search costs. The same generation budget covers OpenAI and Claude. Missing credentials, an unavailable API or a tight budget leave the remaining search paths and builder available. Without an embedding key, `auto` uses local keywords. For controlled comparisons set `PIP_RETRIEVAL` to `keywords`, `sonnet`, `opus`, `hybrid`, `hybrid+sonnet` or `hybrid+opus`. The two Claude-only modes expand keyword searches. The explicit combined modes also expand detailed reviews. Local keyword mode leaves the final method choice to the builder.

To extend the index, register the matching ID inside the trusted helper branch with `technique("id")`. Provide a replayable fixture with its clearance and attachment tests. Where a complete reference demonstrates the method, add the filename in `example`. The designer can add a short `-- @technique id | reason` comment to the edited section. Only a method actually invoked by the program appears as used. The record labels a missing rationale as a method description. The target IDs and matched words in `suggested_for` and `matched_cues` explain why the index offered a method. Methods merely ranked in the local search do not receive that attribution. Execution alone does not verify the visual effect. The reviewer judges that separately.

## Successive reviews

An initial critique lists significant visible issues by target ID. Subsequent comparisons score the current best version and eligible edits in one Opus call. Each successful ballot supplies the next review, including any defects shared by all alternatives. The reviewer may reopen the original geometry study. That vote retains the current body and explores other measured configurations while preserving the earlier checks. `rounds/` retains every ballot and `refinement.json` records the reason for stopping.

An edit needs an observable gain on a requested feature and must avoid regression on essential or targeted features. A hidden detail cannot demonstrate improvement. An inconclusive vote retains the last verified version. A build can stop with residual issues when its revision allowance or spending ceiling is reached. Local validation, repair and geometry search incur no model fees.

`build-notes.json` summarizes donor selection, section lessons, methods offered and used, physical checks, attempted repairs, visible improvements, unresolved problems and image links. Each call records the exact image bytes sent, deduplicated by content within the job. The archive includes the original inputs and final views. The notes do not contain raw provider messages.

## Checking the silhouette

Before drafting, the planning call may trace up to two views of the main subject. The planner estimates a polygon, camera angle and confidence from the original photo or selected subject image. These are approximate screen-space outlines. A set reference cannot provide a target silhouette. An inferred outline can help plan a text-only build but contributes no numeric weight. An invalid trace leaves the feature checklist available.

Use `section("scene: shore")` for the setting and `section("deck")` for the building itself. All attached parts of the subject count, including wheels, feet, piers and overhangs. Only scenery and internal repair fasteners are omitted from the outline. All parts remain in the assembly checks and normal views.

Each candidate with a trace has an `outlines.json` and one `outline-N.png` per view. The engine projects the repaired LDraw meshes at the estimated camera angle, closes hairline gaps and fills enclosed holes. It centers each silhouette and scales its longest dimension uniformly, preserving aspect ratio. It takes the area of intersection divided by the area of union. In the overlay, dark areas match, teal is missing from the build and orange protrudes beyond the target. The measurements include height divided by width and edge samples at five positions on each axis. The reviewer and reviser receive the overlay with the original evidence.

A high-confidence photo contributes 25% of the combined score. A retrieved subject or medium confidence halves that weight, independently. Low-confidence traces are advisory. Multiple views use the trust-weighted average overlap and a single weight based on the strongest view. Without comparable measurements on every eligible candidate, selection uses the original base score. An angled perspective photo can differ significantly from an orthographic render. Check windows, color, pose and interior details separately. No overlap score bypasses assembly checks.

## Fitting a car before the detailed draft

Workshop strategy G runs a separate geometry search before writing a detailed car. The planner records a passenger car or coupe layout in `target.json` with landmarks and estimated proportions. The search requires a medium- or high-confidence outline from an uploaded photo or, in its absence, a retained image of the real subject. Set references and inferred outlines cannot trigger the search.

The planner can return four arrays in `vehicle.profiles`. Each is a rough estimate at eleven stations. Top gives width and side gives height along the car from nose to tail. Front and rear give upper height out from the center toward each shoulder. When measuring the LEGO model the engine separates it at the midpoint between axles for the two end views. This prevents a high tail from hiding a low nose. In a typical front three-quarter photo, top and rear are inferred. Each inferred view has one eighth the weight of a visible one and contributes at most 0.003 to the search error. A missing or malformed array contributes nothing. The planner estimates these on the original vision call. The extra renders come from the local part geometry.

The passenger study assembles neutral bodywork on the real chassis. The hood hinge, lamps' support plates, wheel arches, side surfaces and glass use the same parts and coordinates as the detailed build. The study omits seats, steering, the powertrain and decorative surfaces. The coupe uses temporary bodywork. Neither study can enter the assembly export. The search compares the projected outline, upper contour, available landmarks and side proportions. Landmarks can include the axle centers, base and top of the windshield, roof crest and rear deck.

Inspect `body-study/search.json` for the trials and each numbered folder for the reference angle, side view and overlay. When the budget allows, the selection model compares three distinct studies against the original request and photo. This vote can spend up to $0.13 with Opus. If unavailable, the study with the lowest measured error wins. The designer receives the selected dimensions, views and corrections alongside the original evidence.

For passenger studies with `preserve` enabled, the system saves masks from the photo direction, side, top, front and rear before drafting. A detailed candidate needs at least 96.5% intersection over union with each selected mask and can lose at most 1.5 percentage points of overlap with the original photo trace. The measured axle spacing and windshield angle must match within 0.1 stud and 0.1 degree respectively. All four tires must be the selected type. This leaves room for mirrors, lighting, molding and other small details. The system skips the automatic cabin height change in this mode. The designer may still propose alternatives that fit the same outline. Older studies without saved masks remain advisory.

The engine also cuts the actual part meshes at 23%, 53% and 83% of the span between rear glass and windshield. It measures the upper surface at eight lateral positions relative to the center in plates. This detects whether the roof falls away into the pillars even if a front or side silhouette hides the difference. A change over 0.85 plate at any station disqualifies that detailed candidate. The measured depth is a constraint inherited from the selected LEGO body. A single photograph cannot establish those hidden dimensions exactly. See `sections.json` for each finalist and `roof_cuts` for the detailed build.

Inspect `body_study` in each candidate's `validation.json` for the view scores, the physical dimensions and any violations. The external contour alone cannot detect internal gaps, seam quality or the identity of the car. A supplementary perspective view in `photo-angle.png` helps the critic and reviser inspect these details alongside the original. It uses the estimated camera direction and a camera distance of three model lengths. The outline scores always use orthographic projections.

## Checking continuity across passenger car panels

The extended passenger search includes 48 additional combinations with `flow=true`. The higher hood uses matching 42918 curved slopes on the lid and wings. The low wedge carries the two inner wing panels on the moving lid. The outside curve drops onto a separate wheel arch. The search varies the door projection and rear shoulder height independently. The broad doors need extra room next to a half-stud arch mount. The engine sizes the doors before it places the mounts and handles.

After the body decision, the designer and visual reviser see a local close-up of the hood and fender on the approved Mustang. The engine builds that example without repairs, verifies the assembly and saves the source in `body-study/hood-example.json`. The reference illustrates one joint. Its dimensions do not enter the silhouette search. The reviser also sees the candidate in the same framing in `hood-joint.png`.

The engine samples the mesh on both sides of each panel join above the front axle. `hood_steps_plates` gives the largest observed changes at the inner and outer seams and along the hood in plate heights. These samples omit the hinge reveal, front badge and grille. They measure local height changes, including the effect of slope across the sample interval. They do not establish a gap-free surface or score resemblance to the source.

For a preserved body with matched curves, a missing measurement or a change above 1.05 plates disqualifies the detailed build. Repair protects projecting arch assemblies from replacement with fill. The body check also requires two curved segments at each wheel. Inspect `fitted_arches` and `violations` together with the digital assembly replay and the hood motion report.

The same studies record `panel_sections` before detailing. At the wheelbase midpoint, a transverse mesh cut measures each door face from the centerline at 51 and 65 mm above the tire contact plane. At the rear axle it measures the two shoulders 7.45 studs from the center. The check flags a projection change above 0.25 stud or a shoulder height change above 0.75 plate. This preserves the selected width and rear shoulder height even when a different panel can pass every silhouette comparison. The check is skipped for older saved studies without these measurements.

## Refining car details within the chosen body

With a rounded crown the roof finish continues over both shoulders. Set `narrowRoof=true` to use the body paint on those curves. The angled windshield posts interlock with the header across the glass. The rear window uses a beveled upper edge at the wraparound pillars. Set `quarterLight=false` for a solid rear quarter. The low lamp mount aligns a raised hood's lights with the grille. Set `highLights=true` for the higher position. The supported lamp callbacks include `cornerLamp(0,80,47)` for an angled pair of reflectors and `lightRibbon(0,80,47)` for a striped insert.

If the first draft has a preserved silhouette, a review can flag a pair of touching openings. The engine looks for two adjacent two-by-three `insetSlot` calls at fixed positions and a relevant unresolved target. The trial centers each rounded tile across two jumper plates and fills the bottom row with the intake color. This makes room for a divider and shortens the visible openings. The trial goes through the same construction checks and visual vote. The result is recorded in `openings-trial.json`. The extra geometry is local. Sending another set of views to the selector can increase model usage.

## Selecting parts

The planner describes up to eight surfaces by role and color. The workshop looks up compatible shapes from the supported catalog and provides their names and dimensions in each draft and revision. A window opening, a clear pane and a structural wall require different parts. Ordinary solid fills try available stock of the specified color before substituting a fallback.

Use `course("slope", 0, 0, 1, 8, 72, "F")` for an eight-stud line of matching slopes over a connected support. The compiler finds an exact span with the fewest seams and balances widths on ties. It only combines profiles with matching attachment planes. It prefers exact color and uses a single available substitute if the span is impossible in that color. Supported families include `slope`, `ramp`, `cheese`, `bow`, `curve`, `inverse` and `undercurve1`. The row runs along positive x for front and back faces and positive z for left and right faces. Each part goes through the same collision and assembly checks as an individual `piece`.

## Matching construction examples to sections

After the initial inspection, strategy G looks up techniques separately for each numbered feature. For photos and prompts, inspection can identify up to three enclosing assemblies and a construction task for each observed or requested detail. For example, a hand can lead to separate local searches for an arm, a human and a grip. The feature’s family guides section selection so a passenger can use figure studies while the boat remains the main subject. Directional words like “front” carry no weight. A glass facade can use a window study and a tree can use a branch from another set. Unmatched features remain on the checklist without a donor. The feature-to-example mapping, including unselected candidates, is in `feature-studies.json`. Possible parts still have to be supported by the construction language.

The packaged assembly index covers named submodels and excerpts from root-level placements. Each study includes its source, author, reuse terms, dimensions, part rows and available stud data.

For an architectural subject the designer can use `lattice` for a rectangular frame with paired inserts, `gable` for sloping panels with hinge pairs and `woodland` for layered branches. The roof tool offers a glazed front, a loft window, seams and a flue. These are optional. The designer can still create its own sections using individual parts.

## Choosing parts and colors together

The workshop planner records how it identified each surface color in `target.json`. A user request takes priority. The material search protects recognized color names and codes in the prompt, along with the planner's verbatim color phrases. The catalog can show wider options in nearby opaque shades. It puts a larger penalty on shifting a shade observed in an image or characteristic of the subject. The visual reviewer also receives the part savings estimated for the actual draft. The designer should keep intentional seams and contrasting accents.

For a fitted passenger car, the draft includes color coverage for common exterior moldings, with additional curves and arch hardware based on the selected body. This helps the designer choose one consistent approximation of a photographed finish. The coverage list is advisory. A custom surface or an explicitly requested color still requires individual part checks.

After local repairs, the workshop can make one additional candidate. The engine tries wider pieces of the same profile across uninterrupted rows in a named section. It prices each option by pieces saved and perceptual color distance. A shade change must save at least three pieces and overcome the color penalty. A same-color improvement can save just one. The engine compares the complete set of stud and socket locations and runs the usual collision, support and assembly checks. The decision is recorded in `stock-trial.json` and the candidate's Lua program ends with `fitStock(...)` so it can be replayed.

The original stays eligible. The usual visual vote includes the extra candidate when its images differ. The local search consumes no model credits. More images can increase the cost of the vote. The part savings can contribute at most 0.12 points on the ten-point scale, and only when color and photo scores hold up. A different shade needs a visual assessment to win. See `ranking.json` for the calculation.

## Trees and ground cover

`woodland` accepts an optional final style. Use `"slender"` for a narrow fir beside a building or a sparse maple. Use `"layered"` for a broader canopy and denser leaf clusters. Omitting the style preserves the original tree construction. The trunk grows on a two-by-two patch, and each branch carries a small spray turned around a molded stem socket. The validator checks that each rotated spray attaches to a plate, fits without collisions and contains at most five plant elements. The number of these attachments is in `validation.json` under `leaf_sprays`. Recheck clearances in the full scene whenever changing the seed or height.

`understory` adds low plants with an optional flower. The planner sees both tools for architecture and when it retrieves the woodland technique for another subject.

## Reviewing and editing a region

The workshop inspects the whole assembly after local repair. Up to four extra views focus on named features while retaining occlusion by the rest of the model. See `v1/details.json` for frame names, target IDs, part counts and image digests. The critic sees the request, original reference images, targets, measured outlines, four ordinary views and these close-ups. It does not see the assembly donors. The reviser receives the program and the relevant construction studies for features that still need work. This is a full-model review with targeted edits. There is no paid approval round after every part.

The designer puts a unique `-- @section entrance` marker before a self-contained block. A revision to a program with multiple markers returns up to three complete changed blocks. `vision-1.txt` records the response, `vision-1-patch.json` the base and changed IDs, and `vision-1.lua` the assembled result. Unknown or repeated names, an interrupted edit, and text before the first marker cannot replace a working build. Old and incomplete drafts without usable markers use the full-program format. If a multi-block edit fails, the engine checks the edits independently and can retest a surviving pair. Every candidate must pass the same physical and assembly checks before selection.

## Human figures

The figure domain offers optional Lua assemblies. The ball elbow uses the same
local socket frame as a side-mounted panel. It rotates the complete pair to face
outward, with a separate bearing extension for a raised forearm. The upper arm can
be supplied by the designer. The neck takes a callback for a custom head. The shoe
leaves the ankle free. See [the figure prompt](prompts/figure.txt) for dimensions.
The angler remains an independently retrieved reference. None of its placements are
inserted by these helpers.

The optional cuff and mitt on a ball arm keep the load beyond the single stud
to five parts. A cuff uses an inverted bow on the underside. A mitt carries two
outward curves on a transverse plate. A contour panel mounts a curved skin on
a vertical pair of side-stud posts. A second panel on the opposite face can
share the core. Its band can carry a different color without stacking a stripe
through the entire limb.

When comparing stock for eligible figures, the workshop can propose a single
additional candidate with `fitStock("continuous")`. It combines touching runs
of upright rectangular plates and bricks of one section and color along each
axis. It keeps shaped parts and the occupied volume, and checks the assembled
result again. A taller rectangular brick still counts as rectangular stock.
The original remains available for review. An otherwise identical vote on
all visual axes and target ratings can favor the packed base when its piece
count drops. The ranking records this as equivalent construction separately
from evidence of a visible repair. A packed revision still needs to demonstrate
improvement over the original.

Use the broad boot for a wider heel and the padded hand for an upright wrist
under a heavy glove. The latter has two opposed shells and a third mount on the
thumb side. Keep it off the single-stud socket.

Inspect the following evidence separately.

- The technique files list the offered lessons. The executed methods record the
  sandbox branches taken, including a method whose parts might later be overwritten.
- Each figure candidate's validation and review notes record physically matched
  joint pairs in elbow sections. An explicit rigid-arm explanation records intent.
  A whole-model replay failure leaves articulation unverified. Section names are
  supplied by the designer, so a joint with an unidentified role can go uncredited.
  A successful replay checks the assembled pose, without testing the full range of
  motion, strength or friction.
- The reviewer evaluates the rendered anatomy, silhouette and use of curves.
  The construction tie-break adds up to 0.25 points on a ten-point scale after a
  visual assessment. It measures the fraction of shaped and curved pieces separately
  in the head, torso, arms and legs, capped at 20% and 10% respectively. If an elbow
  method was offered, one fifth of this bonus depends on a verified connection or
  partial credit for an explicit rigid design decision. The physical eligibility
  and targeted improvement checks still apply.

## Scale and specialized mounts

Before general stock guidance, the workshop records a construction plan for
retrieved studies in `construction-plan.json`. Each selected section contributes
its measured piece count and up to four relevant stock options. Known mounting
chains, hinges, clip assemblies, brackets and side studs precede simpler forms.
Individual catalog mounts remain subject to color, clearance and replay checks.
The general stock search preserves its feature shortlist and presents complex
supported routes first.

For a figure inside a diorama, the scale reference comes from the figure section
of the same donor. The measured mix counts rectangular pieces, known curves
and distinct design IDs in that section. These guide scale without setting quotas.
The section can be found through a matched section even when there is
no whole-model match. Dimensions describe the donor's pose. Prompt constraints
override this starting point. The first revision keeps the original scale context.

For non-vehicle photo analysis that reaches its output limit, the workshop can
keep a complete subject and feature list followed by truncated optional fields.
The target record identifies the last fully decoded field. An incomplete feature
list still falls back to the original brief.
