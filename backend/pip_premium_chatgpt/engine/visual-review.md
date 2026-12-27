# Visual review in the generation workshop

The service runs the combined workshop strategy G. A supplied photo bypasses web image search. Working files exist only in the temporary directory for this job.

## Reference lookup for text-only requests

Sonnet extracts a public subject name, article title and matching set number when appropriate. The service can look up Wikipedia, Wikimedia Commons and catalog references. It limits download sizes, allows specific HTTPS image hosts and rejects redirects. The planner can keep one subject image and one set image or reject any of them.

## Inspecting a run

Inside `output/runs/<run>/`, inspect these files in sequence.

1. `request.json` holds the brief and configuration. The workshop stores the original photo bytes in `inputs/`. If no photo is supplied, `reference-search.json` records the candidates and sources.
2. `target.json` holds the original instructions, selected references and numbered checks. The engine sends them into the first draft and each subsequent revision. Optional inferences remain separate from visible evidence. A failed planning call leaves the original brief as a fallback and records why.
3. `v1/validation.json` and the four rendered views describe the actual constructed parts after local repair. Each new version undergoes the same checks.
4. `critique-1.json` records the independent per-feature review. Later revisions use the same target IDs. If insufficient funds remain for a separate diagnosis, the reviser still receives the original checklist, images and current program.
5. `vision-1-input.json` contains the actual revision instructions and identifies the inputs. `system.txt` records the construction rules. In compact mode the previous program and current renders accompany the original request and images. The engine keeps a distinct record of each revision.
6. A supported passenger car can receive one additional cabin trial when a review calls out an incorrect proportion. The previous version remains eligible. Identical render sets are grouped, and an unchanged final design can reuse an existing assessment.
7. `selection-inputs.json` and `selection.json` show the candidate groups, evidence and grades. Each reviewer receives the target list without prior verdicts. The base score combines visual quality (80%) and comparable feature coverage (20%) when there are comparable checks. A partial check earns half credit. Essential features carry double weight. Optional and unobservable checks do not count toward coverage. Incomplete or physically ineligible designs cannot win. If the judge fails, the record flags the missing score. Selection can still use trusted silhouette measurements when all candidates have them, plus mechanical risk.
8. `final/` contains the winning program, LDraw export, parts, step-by-step guide and validation record. A digital replay does not establish grip strength or assembly access.

A build can spend up to $2 on model calls. Drafts, revisions, reference planning and review share a single job ledger.

## Checking the silhouette

Before drafting, the planning call may trace up to two views of the main subject. The planner estimates a polygon, camera angle and confidence from the original photo or selected subject image. These are approximate screen-space outlines. A set reference cannot provide a target silhouette. An inferred outline can help plan a text-only build but contributes no numeric weight. An invalid trace leaves the feature checklist available.

Use `section("scene: shore")` for the setting and `section("deck")` for the building itself. All attached parts of the subject count, including wheels, feet, piers and overhangs. Only scenery and internal repair fasteners are omitted from the outline. All parts remain in the assembly checks and normal views.

Each candidate with a trace has an `outlines.json` and one `outline-N.png` per view. The engine projects the repaired LDraw meshes at the estimated camera angle, closes hairline gaps and fills enclosed holes. It centers each silhouette and scales its longest dimension uniformly, preserving aspect ratio. It takes the area of intersection divided by the area of union. In the overlay, dark areas match, teal is missing from the build and orange protrudes beyond the target. The measurements include height divided by width and edge samples at five positions on each axis. The reviewer and reviser receive the overlay with the original evidence.

A high-confidence photo contributes 25% of the combined score. A retrieved subject or medium confidence halves that weight, independently. Low-confidence traces are advisory. Multiple views use the trust-weighted average overlap and a single weight based on the strongest view. Without comparable measurements on every eligible candidate, selection uses the original base score. An angled perspective photo can differ significantly from an orthographic render. Check windows, color, pose and interior details separately. No overlap score bypasses assembly checks.

## Fitting a car before the detailed draft

Workshop strategy G runs a separate geometry search before writing a detailed car. The planner records a passenger car or coupe layout in `target.json` with landmarks and estimated proportions. The search requires a medium- or high-confidence outline from an uploaded photo or, in its absence, a retained image of the real subject. Set references and inferred outlines cannot trigger the search.

The engine renders unpainted studies using the frame's axle, wheel, windshield and roof parts. Temporary panels stand in for the bodywork. These studies measure proportions only. They omit details and interiors and never enter the assembly or export process. The search compares the projected outline, upper contour, available landmarks and side proportions. Landmarks can include the axle centers, base and top of the windshield, roof crest and rear deck.

Inspect `body-study/search.json` for the trials and each numbered folder for the reference angle, side view and overlay. When the budget allows, the selection model compares up to three distinct studies against the original request and photo. This vote can spend up to $0.065. If the vote is unavailable, the study with the lowest measured error wins. The designer receives the selected dimensions, views and corrections in addition to the original evidence. It can change the layout to resolve a photo mismatch or a physical constraint.

The regular silhouette comparison still runs on the detailed, repaired build. Compare `body-study/decision.json` with the `body_study` entry in each candidate's `validation.json` to see how the overlap changed. When the wheel and glass parts are recognizable, the entry also reports the finished wheelbase, tire part and windshield angle. Review the renders for gaps and surface transitions that the filled outline can hide.

## Selecting parts

The planner describes up to eight surfaces by role and color. The workshop looks up compatible shapes from the supported catalog and provides their names and dimensions in each draft and revision. A window opening, a clear pane and a structural wall require different parts. Ordinary solid fills try available stock of the specified color before substituting a fallback.

Use `course("slope", 0, 0, 1, 8, 72, "F")` for an eight-stud line of matching slopes over a connected support. The compiler finds an exact span with the fewest seams and balances widths on ties. It only combines profiles with matching attachment planes. It prefers exact color and uses a single available substitute if the span is impossible in that color. Supported families include `slope`, `ramp`, `cheese`, `bow`, `curve`, `inverse` and `undercurve1`. The row runs along positive x for front and back faces and positive z for left and right faces. Each part goes through the same collision and assembly checks as an individual `piece`.

## Matching construction examples to sections

After the initial inspection, strategy G looks up techniques separately for each numbered feature. The subject limits which families of assemblies can contribute. Directional words like “front” carry no weight. A glass facade can use a window study and a tree can use a branch from another set. Unmatched features remain on the checklist without a donor. The feature-to-example mapping, including unselected candidates, is in `feature-studies.json`. Possible parts still have to be supported by the construction language.

The packaged assembly index covers named submodels and excerpts from root-level placements. Each study includes its source, author, reuse terms, dimensions, part rows and available stud data.

For an architectural subject the designer can use `lattice` for a rectangular frame with paired inserts, `gable` for sloping panels with hinge pairs and `woodland` for layered branches. The roof tool offers a glazed front, a loft window, seams and a flue. These are optional. The designer can still create its own sections using individual parts.

## Choosing parts and colors together

The workshop planner records how it identified each surface color in `target.json`. A user request takes priority. The material search protects recognized color names and codes in the prompt, along with the planner's verbatim color phrases. The catalog can show wider options in nearby opaque shades. It puts a larger penalty on shifting a shade observed in an image or characteristic of the subject. The visual reviewer also receives the part savings estimated for the actual draft. The designer should keep intentional seams and contrasting accents.

After local repairs, the workshop can make one additional candidate. The engine tries wider pieces of the same profile across uninterrupted rows in a named section. It prices each option by pieces saved and perceptual color distance. A shade change must save at least three pieces and overcome the color penalty. A same-color improvement can save just one. The engine compares the complete set of stud and socket locations and runs the usual collision, support and assembly checks. The decision is recorded in `stock-trial.json` and the candidate's Lua program ends with `fitStock(...)` so it can be replayed.

The original stays eligible. The usual visual vote includes the extra candidate when its images differ. The local search consumes no model credits. More images can increase the cost of the vote. The part savings can contribute at most 0.12 points on the ten-point scale, and only when color and photo scores hold up. A different shade needs a visual assessment to win. See `ranking.json` for the calculation.

## Trees and ground cover

`woodland` accepts an optional final style. Use `"slender"` for a narrow fir beside a building or a sparse maple. Use `"layered"` for a broader canopy and denser leaf clusters. Omitting the style preserves the original tree construction. The trunk grows on a two-by-two patch, and each branch carries a small spray turned around a molded stem socket. The validator checks that each rotated spray attaches to a plate, fits without collisions and contains at most five plant elements. The number of these attachments is in `validation.json` under `leaf_sprays`. Recheck clearances in the full scene whenever changing the seed or height.

`understory` adds low plants with an optional flower. The planner sees both tools for architecture and when it retrieves the woodland technique for another subject.

## Reviewing and editing a region

The workshop inspects the whole assembly after local repair. Up to four extra views focus on named features while retaining occlusion by the rest of the model. See `v1/details.json` for frame names, target IDs, part counts and image digests. The critic sees the request, original reference images, targets, measured outlines, four ordinary views and these close-ups. It does not see the assembly donors. The reviser receives the program and the relevant construction studies for features that still need work. This is a full-model review with targeted edits. There is no paid approval round after every part.

The designer puts a unique `-- @section entrance` marker before a self-contained block. A revision to a program with multiple markers returns up to three complete changed blocks. `vision-1.txt` records the response, `vision-1-patch.json` the base and changed IDs, and `vision-1.lua` the assembled result. Unknown or repeated names, an interrupted edit, and text before the first marker cannot replace a working build. Old and incomplete drafts without usable markers use the full-program format. If a multi-block edit fails, the engine checks the edits independently and can retest a surviving pair. Every candidate must pass the same physical and assembly checks before selection.
