# Pip Engineer · Photo-guided Python construction

- **Date** 2026-12-30
- **Agent** Pip Engineer (`pip-engineer`)
- **Pull request** [#671](https://github.com/for-real-labs/brickbuilder-ai/pull/671)

## What changed

- The local Pip lab lets you upload a reference photo, inspect renders and checks by stage, and download the selected design, source and part report. The Pip lab link precedes the credit balance to preserve its position beside Tools.
- A local experimental mode studies one or more photos and writes a custom Python build in Pip's restricted subprocess. It uses Claude Sonnet 5.6 throughout.
- The script can create rigid coordinate frames, cross-laminated shapes, side mounts and rotating supports. The saved vehicle model tool is unavailable.
- The workshop measures joints, renders the result, tries to reseat loose details and sends the script and errors back for line edits. Only a model with a replayable guide and successful strict instruction regeneration qualifies for export.
- Engineer targets $1.00. The default and maximum limit is $1.90 in model charges. All calls go through the Premium ledger.

## Why

A designer working from a photograph needs to invent a hidden structure and repeat angled assemblies. Moving the coordinate math into the kit gives the designer room to experiment.

## What stayed the same

The new id is for local comparisons. Premium, existing scripts, public routing, supplier policies and validation rules are unchanged.

## Results

The first development experiment included two truncated photo studies, a truncated Opus design, a lost Sonnet draft due to a status handling bug, a completed Sonnet draft and two truncated repair calls. The entire attempt cost $1.285106. The 758-piece draft used 40 of 54 predicted IDs, but had 84 disconnected groups and 114 overlaps. It was rejected. Matching IDs do not prove correct recognition or placement.

A second photo-only generation used $0.964530 across 16 Claude calls, including revisions and a rejected pose. It ran in stages during development. The workshop replayed its final script with identical placements and step markers. The frontend parser counted 1,498 pieces and 625 steps, including 68 bench groups. The connected build passed the upload, replay and additional triangle crossing checks. It used 17 of 45 predicted IDs across 589 placements. The colors and outstretched pose read as a kingfisher. The blocky head and body, rigid reeds and straight wings remain visibly different from the reference. The visual review also rated it different.

The optional pivot search reduced the image difference but lost the visual comparison. Pip kept the original pose. A separate local experiment on an earlier draft showed that alternating the direction of the plate layers can resolve a blocked instruction sequence.

A separate unattended $0.99 trial stopped after repeating a design at $0.899732. The connected draft still had twelve transverse mesh crossings. The workshop now counts those faults even on drafts with instruction ordering errors. Repair calls see a rejected edit and why it failed.

Continuing the second design with explicit feedback about the wings brought its full ledger to $1.839748. Claude selected a 1,456-piece, 616-step build with 18 of the 45 predicted IDs. It still judged the likeness different. A separate developer-guided branch from that trial tested the new surface and hinge tools, including the claw seated in a hollow stud. The guided layout used 1,422 pieces and passed 657 steps with 58 bench groups. This was an experiment in converting manual techniques to reusable tools. The guided layout was never supplied to the designer.

The workshop can also compare uniformly scaled silhouettes for transparent references and try bounded edits to bent supports, tapered pieces and their pivots. The dimensional search improved a guided test from 0.6109 to 0.7069 IoU. On another guided variation I changed the shoulder layout and proportions. The resulting 1,382-piece build reached 0.7414 IoU, passed 634 steps including 56 bench groups and loaded in the offline viewer. The earlier 1,498-piece baseline measured 0.5749. These scores measure silhouettes only. They do not indicate the fraction of the design reproduced correctly.

The unattended photo-only trial first qualified at $0.613572 and finished its design loop at $1.495098. Claude chose revision 14 (1,545 pieces, 658 steps, 0.6002 silhouette IoU). The local fitter used that revision's Python and the original photo. It raised a side mount, adjusted nine tapered groups, extended paired side tiles and tested a hinge at different heights and stud offsets. No guided layout was provided. Earlier comparisons favored the original. Including silhouette measurements with both views led Claude to select the upward hinge with a one-stud offset. The other tilt failed a mesh intersection check.

The chosen variant reached 0.7492 silhouette IoU, with 1,524 pieces in one component and 714 instruction steps, including 82 bench groups. The frontend parser and offline viewer loaded the export. Its cumulative API ledger was $1.614698 including repeated development comparisons. This was a staged continuation of one unattended generation. Claude still rated it DIFFERENT, citing the torso, head, feathers, reeds and water. No validation rules changed.

The next stage added a fairing primitive to the Python sandbox and a local search for curved surface treatments. It finds repeated aligned plates, replaces curved strips with supported mirrored wedges, and tries curved ends on shorter tapered groups. On a shallow field of clear pieces and translucent tiles it can add height and extend existing planting. A fresh comparison sees the incumbent alongside workshop-approved versions. The lab follows the selected folder through both review stages.

I ran the new stage on the 1,524-piece photo-generated assembly. Claude chose the tapered shell, eight revised tips, raised water and additional plants over the earlier result and two other alternatives. It still rated the likeness DIFFERENT. The silhouette IoU decreased from 0.7492 to 0.7364. The export has 1,597 pieces in one component, no reported overlaps or transverse crossings, and 756 instruction steps including 82 bench groups. The cumulative ledger reached $1.684816 for 28 Claude calls including the repeated comparisons. This continues the same trial during development. A fresh unattended test of the entire updated pipeline on other sets remains outstanding.

Added an optional small-attachment pass. Claude receives the photo, validated views, the last critique and local coordinates of isolated pivot groups. It can generate fresh Python for each attachment or rotate it. Added an adapter repair, curved support tool and a tiled round base replacement. None of the matching logic requires subject names or set identifiers.

The staged continuation reused Claude's recorded attachment proposal while testing mechanical repairs. The original offset plate intersected another mounting column. The fitter seated the replacement on its own stud and extended it between the adjacent projections. The selected build also changed two side panels, replaced two hinged stalks with 7324 curves and replaced the lower plinth layers with four 6162 bricks and a tiled rim. Claude selected it and still rated it DIFFERENT. The export had 1,414 pieces, 680 steps, 38 bench groups, one component, no reported intersections and 0.7346 outline IoU. The local viewer loaded the export. The cumulative 30-call ledger was $1.765876. The head, wings and body remain visibly different from the photo. Real assembly and a fresh end-to-end run remain unverified.

## Contours and photo-only repeat

The designer can use a wider tapered shell. The final comparison can include checked alternatives for projecting tips, curved caps and inset trim. The fitter can discard wider elements when they prevent a connected instruction sequence and replay the independent edits. Revisions reserve a portion of the cap for comparisons once there is a valid design. A truncated attachment proposal no longer ends local fitting.

In the staged run Claude preferred five broader vanes, a rounded crown and a highlighted inset. The selected build passed with 1,404 pieces, 738 steps, 42 bench groups and 0.7423 front silhouette IoU. Cumulative Claude charges for that trial were $1.791514. The reviewer still flagged the overlong gray tips, flat torso and exposed joints.

A separate run started with the photo alone. It first qualified at $0.513194 and stopped at $1.205846 when the optional attachment proposal hit the output limit. Its selected export had 1,501 pieces, 740 steps and 0.6409 silhouette IoU. During development I replayed the limit from the saved result to exercise the new fallback. The broad shell variant failed instruction planning. The rounded cap and tapered projections passed independently and Claude chose that treatment. The resumed trial reached $1.227554 including the additional comparison. It had 1,500 pieces, 739 steps, 67 bench groups and 0.6373 silhouette IoU. It used 14 of 46 predicted IDs. Both trials were rated DIFFERENT. Both selected guides passed the frontend parser and offline viewer smoke test. No completed set model or instructions were used. These costs exclude local computation and separate experiments.

The recovered result is a staged continuation. A clean run of all changes together, performance on other sets and physical assembly remain unverified. The focused backend suite passed 167 tests with one existing NumPy warning.

## Fitting curved panels into visible openings

The fitter can add new curved assemblies where the transparent photo shows more material than the current render. It uses the renderer's camera transform to project the candidate panels. It checks clearances on both sides of the support and rejects proposed additions that obscure contrasting trim. A trial improved the silhouette by covering the face, which prompted the depth check. Rear risers now rotate with their panels so the end plate does not cut into the round plate.

I continued both photo trials from saved scripts. No extra design prompt, completed set file or instructions went into the search. Claude selected the new geometry in both comparisons and judged both DIFFERENT. The earlier development build gained a curved panel at the upper wing root. Its front silhouette IoU increased from 0.7423 to 0.7473. It has 1,410 pieces, 744 steps and 42 bench groups at $1.814272 cumulative model spend. The second trial gained four assemblies and increased from 0.6373 to 0.6678. It has 1,531 pieces, 768 steps and 67 bench groups at $1.249572 cumulative spend. The updated models passed software validation, frontend parsing and offline viewer smoke tests. Both still have visible openings and different feather layering from the photo.

## Joint fitting of rotating assemblies

Pip can now score neighboring rotating sections together. It uses the visible outline, spacing between tips and actual mesh clearances to try paired rotations and length changes. It can cover the row of pivots with a curved strip. The first two-point mounting experiment failed instruction replay because the long plate closed over the second support. Placing both supports first fixed the sequence without changing any validators.

I continued both saved photo-generated trials. Claude preferred the revised design in each comparison and rated both DIFFERENT. The first gained eight pose changes and two curved covers including one with two supports. It reached 0.7730 front silhouette IoU, up from 0.7473. It has 1,454 pieces, 788 steps and 42 bench groups. The cumulative charge was $1.836220 over 33 calls. The second gained nine pose changes and two single-support covers. It reached 0.7052 from 0.6678, with 1,564 pieces, 801 steps, 67 bench groups and $1.271990 over 27 calls. The frontend parser and offline viewer opened both exports. The full renders still show bulky wing roots, a thin neck connection and different feather spacing. These are development continuations. This was followed by the fresh trial below.

## Fresh single-photo trial and local finishing passes

A new Claude run used one reference image with a $1.59 cap and 15 revisions. It received no previous design, set model or official instructions. The initial draft had 67 faults. Version 9 first qualified at 1,009 pieces and 483 steps. Claude then wrote a new tilted head with tapered beak halves and a silver fish. The unattended result after joint fitting cost $1.245186 for 1,074 pieces and 547 steps. It reached 0.7251 front silhouette IoU. Replaying a failed revision with the new local clearance search corrected a collision by rotating a branch two degrees. The replay passed all 541 steps without another provider call.

I continued from the saved wing pose. Pip can now compare shorter hinge supports, covers across wider pivot arrays, a round deck with raised water, curved stem replacements, round caps, trim and foliage. The double supports trapped pieces in instruction replay on this wider span. Single supports passed and need physical testing. Claude chose the narrower smooth shell over two validated wider variants. It also preferred the high left feather tips to a version with higher silhouette overlap. The cumulative API charge including four staged comparisons was $1.382972 across 27 calls. The selected version has 1,110 pieces, 53 unique part IDs and 627 steps including 55 bench groups. It uses 19 of 40 photo-predicted part IDs. No inventory was used to verify the predictions.

The frontend parser and offline viewer opened the selected export. I replayed the local finishing operations from the saved wing pose, corrected a trim shade mismatch and reproduced all 1,110 final placements including colors, ignoring order. The revised pipeline combines optional variants in a single detail comparison. That selection has not been tested in a second full paid run. Claude still rated the staged result DIFFERENT at 0.7322 front silhouette IoU. The wing gaps, head, narrow torso, tail and splash remain visibly different. Costs exclude local compute and independent development trials.

## Repositioning wing mounts and paired wedges

I continued the same photo trial. The search moves independent posts to nearby studs and tries tapered shells with recessed curved tips. Claude rejected the first three protruding variants and selected an inset version. A separate routine recognizes two single-pivot tapered panels, adds spacers and changes both angles. It reproduced the tighter prototype without hardcoded placement indices. Claude preferred an intermediate opening over both the tightest and original angles in separate comparisons with the original.

After 31 metered calls the total was $1.496666 including rejected comparisons. The selected export has 1,108 pieces, 56 part IDs, 625 steps and 54 bench groups. It contains 20 of 40 photo-predicted IDs. Projected overlap was 74.26%. The inset model with the original beak scored 74.32%. Claude rated both DIFFERENT. The broad layered wings, rounded head and torso, tail and water remain unresolved. The frontend parser and offline viewer opened the export. No physical testing or fresh end-to-end run of the combined changes was performed.

## Photo footprint searches, shell fitting and local repairs

Pip can search individual LDraw meshes outside the category of the subject. I used the visible two rows of four studs and the outline of the back to look for a six by ten stud panel. The only matching result was windscreen 45705. The original photo study did not guess this ID. It is absent from the local supplier catalog, so neither availability nor original inventory is established. The alternative mounts to two plates and a brace. Two separately turned slopes replace a row concealed by clear decoration.

In the staged continuation Claude preferred the single shell and separated tail. The generation totaled $1.525908 across 32 calls. The result has 1,082 pieces, 58 part IDs and 619 verified steps with 54 bench groups. It uses 19 of 40 initial guesses. The measured front silhouette overlap stayed at 74.26%. This comparison shows a visual difference inside the silhouette. Claude still rated it DIFFERENT. The frontend parser and viewer opened the export.

A new photo-only study independently requested both a six by twelve and a six by ten shell with a four by two grid. The latter retrieved 45705. Claude initially designed a wider multi-piece cover. I added a separate fit for this arrangement and kept measured suggestions available in later sculpting passes. Pip can also shift pairs of fans inward and shorten them while recentering the projection for comparison.

Two new repairs succeeded on a saved 1,525-piece draft. Pip attached three loose leaf plates by their offset sockets and exchanged two adjacent dark blue bricks in a tilted course. Replay verified 695 steps. The draft came from the $0.344176 point of the new generation. This is an offline replay, not a fresh total. The repairs and wide cover option were added after that generation started.

## Fresh run seven and second mounting layout

A fresh generation used only the reference photo and ran 15 revisions, pose fitting and visual review. Its selected build had 1,464 pieces, 714 steps, 49 part IDs and 66.86% silhouette overlap. It used 22 of 46 photo guesses and omitted 45705. The 23 calls cost $1.236938. I continued on the same ledger after the model finished. Claude preferred the retrieved shell on its existing wing pose to both the incumbent and a version with shorter wings.

Pip now recognizes two six-stud rails around a captured insert and can turn the tapered tips sideways on staggered side studs. It fits the parts relative to the local frame and preserves the volume of the supporting brick courses. Claude chose the revised tips. The final staged version contained 1,473 pieces, 728 steps, 49 distinct part IDs and 67.14% silhouette overlap. The cost was $1.288958 including both follow-up comparisons. The frontend loaded both exports and their guides. The shape match and beak adaptation were replayed separately after the fresh run. Their combined automatic selection has not been verified in a new paid run.

The earlier 1,082-piece study is still visually closer. The fresh run and staged continuation both received DIFFERENT. Large gaps at the shoulders and the broad wing panels, head, reeds, tail and water still need work. No inventory or physical assembly has been verified.

## Reusing nearby branches and reframing the display

The local fitter can transplant a long tapered branch onto another pivot, reuse shorter branches down a fan and fit two-post curved covers over flat trim. The alternate lower pose moves only panels on paired side studs. A single round brick on each three-plate post resolved a trapped placement without relaxing the planner. Related passes can raise a display, shift stems to exposed studs, rebuild multicolor water, extend contrasting trim, restore vertical trim or fit paired slopes to a stepped tail. These are pattern-based alternatives with fixed poses, developed on this example. They depend on compatible local geometry. The engine still needs independent photo review to choose among them.

I replayed the passes in stages on the seventh photo generation. The first two comparisons retained the previous result. Claude then chose the lighter shoulder covers, followed by the splayed tail and smoother belly. The final staged build has 1,240 pieces, 56 IDs and 717 steps. It uses 20 of 46 initial ID predictions plus the footprint match 45705. The cost for the generation and all follow-up reviews was $1.406886 across 29 calls. No new set model, inventory or instructions were used.

The mask score rose from 67.14% to 68.17%, below the earlier study at 74.26%. Claude still rated it DIFFERENT. The wings, head, chest, reeds and water need more work. No new unattended generation verified the combined selection path. Local compute and engineering time are excluded from the API cost.

## Photo registration and rigid placement

Pip now registers a photo against the stationary height of a model. It searches nearby seats and angles for movable branches using the other parts as obstacles. It can shift a whole stalk or paired hinge deck on the mounting grid. Finishing options smooth exposed steps and bridge a wide screen. Every exported choice still needs workshop verification and the budgeted Claude visual comparison. Pip Lab follows the nested selection and displays the final comparison.

On the saved seventh photo study, the final stage moved 13 branches, one stalk and one paired hinge deck. The front silhouette rose from 68.17% to 75.77%. Claude selected the 76.43% version with smoother wing edges over a 76.55% version that covered the chest studs. The earlier study measured 74.26%. The same search separately improved the original v7 draft from 59.64% to 61.97%. Running the fitter on the earlier 1,082-piece study yielded no verified improvement.

The final staged export has 1,260 pieces, 56 IDs and 729 steps. Local replay matched every selected placement. The cumulative generation cost including staged comparisons was $1.447422 across 30 Claude calls. The detached-looking beak, wing surfaces, water and foliage still differ. Claude rated it DIFFERENT. This verifies the last stage on a saved generation. A new unattended run has not verified the combined workflow.

## Fresh photo run and fitting replay

The next unattended single-photo generation produced 1,197 pieces and 621 steps at $1.292492. Front silhouette overlap reached 75.56%. The photo study proposed 64 IDs and a stud-grid query retrieved windscreen 45705. The unattended run found a working mount through revision. The new fixture probes were developed afterward. On the first valid tiled draft, a locally tested mount replaced 29 pieces of cladding with the shell and its support, preserving a validated 1,246-piece build with 587 steps.

The updated workshop tests support positions before showing Claude example code. It can replace nonstructural cladding, shorten complete spacer courses below paired hinges, fit curved covers between front-facing mounts, move an occupied post to an unoccupied seat, and test wider slopes and plant leaves. The detail library has one named end-stud mold so far, fish 64648. Its holder uses the rear socket of a headlight brick. A new check rejects coincident opposing studs after an invalid trial passed the triangle intersection test. The water fitter can now include a separately built blue deck. All candidates still go through instruction validation.

I developed the new fitting passes against the saved unattended assembly and asked Claude to compare variants in stages. It chose the curved shoulders, the molded fish, raised eye, wider tail, leaves and round water display. Claude rejected two longer curved tip variants. The selected model uses 26 of the 64 predicted IDs plus 45705. The best silhouette overlap was 78.15%. Claude preferred the 76.29% version with the round display. That version contains 1,174 pieces across 56 IDs and replayed 653 steps. The cumulative cost for this generation including all three follow-up comparisons was $1.392396 over 24 calls. The measure excludes earlier generations and local computation.

A local replay of the complete fitting sequence on the unattended assembly reproduced all 1,174 LDraw placements of the selected candidate. The replay skipped the paid ranking call. The frontend parser imported the full guide and the offline viewer advanced through the opening steps. 215 focused backend tests passed with the existing NumPy warning. Claude still rated the result DIFFERENT. The head markings, feather layering, tail, stems and splash need work. A new unattended run with the combined changes and performance on other subjects remain unverified.

## Recovering truncated revisions and fitting paired hinges

A new unattended photo-only run qualified at $0.613176. Its final revision hit the model output limit. The best saved assembly had 1,237 pieces, 563 steps and 62.27% front silhouette overlap at $1.16835. Replaying from that checkpoint with the new recovery path selected a 1,162-piece build at 71.20% and $1.316118 cumulative Anthropic cost. The code can also try a half-stud correction on misaligned display grids and fit paired tapered jaws around a fish attachment. These proposals require suitable module names and geometry.

I applied the new wing turntable and paired hinge fitting code to the stronger previous 1,174-piece photo study. Claude selected the wider neck support and then a curved cap with brighter trim. That continuation reached 77.49% overlap from 76.29%, with 1,192 pieces, 61 IDs, one component and 672 steps. Total Anthropic cost for this generation including all comparisons was $1.447256. The exported file matched the selected guide byte for byte. The frontend parser imported all placements and the local viewer loaded and advanced.

Both trials are staged. Claude rated the final design different from the reference, including the face, wing shapes, foliage and water. Neither test establishes physical buildability, repeatability or performance on other subjects. No set model, set inventory or instructions were used in these trials.

## Fitting tapered tips and narrowing the tail

Engineer now compares rotations and mirrored six-stud wedges at existing pivots. It combines the visible silhouettes before scoring so that changing an outer tip also changes the scale of the whole model. The long wedge is carried by a plate under its hollow row and a tile under its sloped edge. A plain two-wide studded support collided with the slope. The optional tail and cheek proposals require the corresponding geometry, attachment graph and module labels.

On the earlier photo study the new wing passes improved centered front overlap from 77.49% to 79.59%. A different saved study improved from 72.98% to 74.43%. Claude rejected an interim wide tail despite 79.76% overlap because of the visible gap. I used that critique to change the mounting to half-stud jumpers and match the exposed support color. The compact option reached 79.67% with 1,205 pieces, 64 IDs, one connected assembly, no detected overlaps and 686 steps. Recorded cost was $1.470704 for 27 Anthropic calls on the first generation, including prior stages. The two wing fits and later tail and cheek fits reproduced the compact export byte for byte in staged local replay. The frontend parser loaded every placement and the offline viewer opened and advanced.

The compact option was selected during development and has not had another Claude comparison or a fresh end-to-end run. Reproducibility on other subjects, physical assembly, part availability and near-replica fidelity remain unverified. No validation tolerances changed.

## Parts-list experiment

The optional CSV defines the allowed LDraw IDs in Pip Lab and the CLI. Quantities and colors are flexible. The workshop checks expanded placements and the instruction export. The report also measures exact stock matches. The photo guides geometry. No set model or building instructions were supplied.

The preceding photo-only staged trial reached 77.57% centered silhouette overlap with 1,281 pieces and 651 steps at $1.3317. The earlier compact version reached 79.67%.

For [10331](https://v2.bricklink.com/en-us/catalog/set/10331-1/inventory), I mapped 834 regular pieces to 130 distinct LDraw IDs, excluding spares. Variant mappings are provisional. Anthropic charged $1.345882 across the exploratory draft, study and strict run combined. The last strict draft stopped with four foliage intersections. I added a stock-aware plant socket repair and replayed the unchanged script locally. It passed with 964 pieces, 31 listed IDs, 548 steps and 50.98% overlap.

A separate developer-guided refinement of the exploratory script passed with 1,245 pieces, 27 listed IDs and 670 steps at 75.82% overlap. A pointed feather variant reached 75.66% with 1,208 pieces, 30 listed IDs and 642 steps. All three exports have zero unlisted IDs. The staged designs still require human decisions. The score covers silhouette only. Physical strength, exact appearance and reproducibility on other subjects remain unverified.

## Automatic fitting of inventory builds

I replayed the unchanged last strict Python draft through the updated workshop and local fitting path with paid review disabled. The 964-piece repaired starting point scored 50.98% centered silhouette overlap. Changing paired blade lengths and angles raised it to 62.55%. Moving unshared 85861 pivot columns and refining angles in two passes reached 73.24%. A thinner angled rail scored 72.77%, so the fitter retained the straight supports. The separate experiment with higher display columns also scored worse.

The local selection has 932 placements, 519 replayed instruction steps and 31 distinct IDs, all listed. Only 275 placements also match the original color and quantity limits. The final LDraw export matched the independently tested fit byte for byte. I checked the offline viewer and comparison page. No additional Anthropic calls were used. This isolates the local repair and fitting changes on an existing draft. A fresh design loop, other subjects and physical construction remain unverified. Tall straight reeds and gaps at the wings are still visible.

## Curved support replay

I added a curved stem using pin joiners, pins and two animal-tail elements. The fitter compares the direction and spacing of repeated colored regions and can substitute angled supports under existing caps. A local replay of the unchanged Claude script selected 913 pieces across 34 listed IDs, 500 steps and no unlisted IDs. The fitted export matched the separately tested variant byte for byte. Exact matches under the original color and quantity limits increased from 275 to 303. No extra paid calls ran.

The reference seed heads measured roughly 23° and 14°. The replay changed them from vertical to 18° each. The winner's silhouette overlap fell from 73.24% to 68.11%. I allowed a loss of up to six percentage points for an improvement in both tilt and aggregate error. This heuristic was tuned on the kingfisher. The wings and base still differ substantially, and the stability of the pin and stud connections needs physical testing.

## Rebuilding repeated blades from listed parts

Pip can stagger the mounts of opposing groups of fronds, fit individual blade lengths and angles, cover gaps at exposed studs, and align dark tapered ends with photo edges. This geometry was tuned on the kingfisher and requires compatible supports and a transparent reference.

Replaying the saved Claude draft locally raised centered silhouette IoU from 68.11% with curved reeds to 74.21% with rebuilt wings. The exported model and script matched a separate run byte for byte. All 887 placements use 34 of the 130 listed IDs. Only 303 placements also match color within stock quantities. The frontend parsed 477 steps. The replay used no new API calls. The original experiment cost $1.346. The lower feathers, head and base still differ visibly, and physical stability remains untested.

## Joint fitting of curved tips from inventory

Pip now tests both handed cutout slopes and two trim positions across groups of compatible eight-stud blades. It scores relative color saturation, shape and inventory use. An alternative within 0.1 percentage point of the previous outline can win when it matches more actual pieces.

The saved Claude draft replayed locally with two 80178 tips, 881 placements, 35 listed IDs, zero unlisted IDs and 474 steps. Exact stock matches rose from 303 to 308. Centered silhouette overlap fell from 74.21% to 74.15%. The independent render and replay exports matched byte for byte. The photo still shows differences in the top feathers, head and base. Physical assembly remains untested. This pass added no model charges.

The 175 tests in test_engineer*.py and 40 tests in test_pip_engineer.py passed. The offline viewer loaded the export and advanced to step two.

## Fitting paired tooth plates and nearby stems

Pip found two tooth plates on separate pivots and a narrow insert on the same rotating panel. It tested offsets, angles, upper rim slopes and nearby foundation studs for two bent stems. This pass needs compatible geometry and was tuned on the kingfisher. A flat panel test exposed unsupported recessed sockets, so the upper rim now includes four additional 1x1 plates.

The corrected local replay from the saved Claude draft matched the separate export and placement script byte for byte. The head moved one stud up and one across to a 42° pose. Centered silhouette IoU rose from 74.15% to 77.02%. The export uses 883 pieces across 36 listed IDs and zero unlisted IDs. Exact color and count matches fell from 308 to 306. The eye, angular head, wings and base still differ from the reference. This replay made no new provider calls.

The backend suite passed 221 tests. The seven paired-tip tests passed after adding a separate flat assembly test for both offset positions. The offline viewer reached all 480 step numbers and returned to the complete model. Physical assembly remains unverified.

## Planning in three dimensions and checking four views

Claude estimates the body volume and axis, head frame and projection, separate left and right planes, and inventory-based joints before writing Python. The plan travels with repairs. A new swivel uses two 87087 side-stud bricks and round plate spacers. Compatible fan assemblies can also receive swivels and a tapered reverse shell during local fitting. The comparison uses front, side, rear and three-quarter renders of the instruction export. A flat group of identifiable paired tips or fans vetoes a near match.

On a replay of the saved inventory draft, the head assembly turned 24° toward the camera, five left feathers swept back 20–28° and six right feathers swept back 15–36°. The tapered shell added 101 pieces. Claude picked it over the other three options and rated it DIFFERENT. Front overlap was 76.20% versus 77.02% before adding depth. The torso and head still look angular. No set model or instructions were used.

The selected refit passed software validation with 1,025 pieces and 578 steps. Playwright navigated every step and checked five comparison tabs. All 37 distinct IDs were listed. Only 312 placements also fit color and quantity limits. Metered cost including the earlier work and two comparisons was $1.395882. Joint strength, physical stability and real-world assembly remain unverified.

The separate fresh photo and inventory trial produced a five-part spatial plan and used the swivel, but still had 181 faults after its first repair. The next edit hit the token limit at $0.59917 cumulative spend. No model qualified. Subsequent code can recover fully closed repair blocks before a truncated final block. That recovery has only been tested with synthetic responses.

## Building depth behind a projecting feature

Added elliptical sections with optional brick packing and recesses to the restricted Python kit. A specialized fit for a pair of projecting tooth plates uses this helper on existing geometry, keeps the projections independently mountable and moves the eye and cheek onto the outside of the new volume. The search tests neck positions against the reference silhouette. Earlier layers that passed a static overlap check but trapped the beak during assembly were discarded.

On the saved inventory design the final fitter inserted 22 bricks, moved the eye and cheek six plates outward and retained the 24° projection. The verified 1,047-piece export uses 39 listed IDs and 317 placements within color and quantity limits. The offline viewer navigated all 680 steps and the final replay reproduced the script and LDraw export byte for byte. Claude selected the new head from five alternatives, rated it DIFFERENT and flagged the rear, wings and base. The eye was hard to see on the review sheet. Centered front overlap decreased from 76.20% to 75.47%. The final comparison added $0.031626, bringing cumulative spend for this saved design to $1.427508. The new helper has not yet been verified in a fresh end-to-end generation. Physical stability remains untested.

## Opposed mounting frames and swept wings

Added a two-sided spine, a curved display base and inventory-aware local repairs. A bounded search checks swept feathers against the body and neighboring feathers, then replays the modified Python through the normal validator. A separate repair can replace one colliding long end cap with a shorter raised piece.

A fresh 10331 run used the photo, inventory and individual part meshes. Claude used the spine but finished 14 edits without a passing model. After the run, the new automatic end repair recovered draft 13 with 1,184 pieces and 542 steps. Both wings were still flat at 0°. A separate draft 4 experiment required manual changes to the shoulder backing, head, jaws, tail and vegetation. The fitted 1,217-piece version passed 589 viewer steps. The new automated wing search on the repaired body independently found 12 placements with 1,216 pieces and 587 steps. Both swept versions use 28 listed IDs, have 17° to 27° feather sweep and project the jaws 26.1° and 22.6°. Only 235 pieces match inventory color and quantity limits. The validator found one component and no overlaps.

Claude preferred the swept version over the flat one after four-view review but rated it DIFFERENT. The slab torso, exposed neck and separated feathers remain visible. Model charges including comparison were $1.616944. The revised loop has not demonstrated this quality unattended. Separately, a saved draft refitted with a curved rim passed 748 viewer steps with 1,153 pieces across 44 listed IDs. Its cumulative model charges were $1.447134 and the verdict was also DIFFERENT. No physical build was tested.

## Recovering depth from a flat draft

The inventory reviewer can turn flat pivot-and-frond loops into independent swept assemblies. The spine fitter closes the sides with ribs supported from below, shapes the reverse shell and surrounds a cylindrical neck mount. A separate fitter shortens projecting face plates and places curved caps on measured stud levels. Each candidate needs a full validation and instruction export before visual comparison.

Replayed the saved photo-only Claude draft 13 with the existing automatic end repair. Starting from its 1,184-piece flat-wing result, the solver found positions for all twelve feathers. Both banks now sweep 16° to 25°. The four-view comparison selected the swept, ribbed model with a curved display. After changing the breast curve orientation, a second comparison preferred the narrower chin. The final 1,292-piece export has 37 listed IDs and no unlisted IDs. Only 316 pieces fit the original counts and colors. The viewer replayed all 679 steps. Total generation and comparison charges were $1.666828 including the earlier run. No set model or official instructions were used.

The initial generation failed. This experiment exercised the automated repairs in stages on a saved draft. A fresh unattended run remains unverified. The model was rated DIFFERENT. Reference silhouette overlap dropped from 60.69% to 53.50% and the feathers remain too widely spaced. No physical build was attempted.
## Photo-guided wing coverage

The inventory comparison can now fit in-plane angles of swept blades, add supported curved extensions in reference gaps, pitch a compatible head while preserving objects held by its jaws, and lengthen the laminated blades with staggered seams. The changes preserve the ordinary mesh, inventory and instruction checks.

On the previous saved 10331 draft, the local engine adjusted nine joints and fitted eight extensions. Normalized front silhouette overlap rose from 53.50% to 61.17%. A 20° head mount with shoulder trim reached 61.26%. Extending eight blades reached 67.06% with 16° to 25° sweep retained. The last comparison cost $0.027486 and brought cumulative Anthropic charges to $1.694314. The model selected the longest variant and rated it DIFFERENT.

The final instruction export has 1,360 pieces, one component, no reported overlaps and 826 verified viewer steps. All 38 IDs appear in the supplied inventory. Only 320 placements fit the original color and count limits. The replay started with the saved draft, and the engine fits were run in stages. Fresh unattended results, unrelated subjects and physical stability remain unverified. Gaps between feathers, visible supports, a thin neck and the exposed torso still need improvement.
## Checking inferred anatomy against the export

Engineer now compares planned dimensions and signed directions with named body sections and measured tip and fan axes. It can fit fans on upright side studs and span the opposed core banks with anchored strips and vertical outer plates. Four-view review checks the silhouette, rear closure, direction of projections and shoulder gaps.

The fresh 10331 photo and CSV attempt stopped at $0.665910 without a verified guide. I resumed from the generated second revision using local backing and joint fitting. The integrated repair reproduced that restart script exactly and reduced 34 faults to 18. Claude reduced those to five and then zero. No hand-edited geometry from the separate 1,044-piece experiment was used for this result.

The resumed export has 1,046 pieces, all 40 used IDs on the list, one component, no reported collisions and 616 viewer steps. The measured torso spans 8 × 14.2 × 7.6 studs. The beak halves project 39.3° and 46.7° from the image plane. Left and right feather axes measure +8° and −7°. The reviewer returned DIFFERENT due to exposed supports, separated feathers and a blocky body. A later refinement ran out of output tokens. Combined Anthropic spend was $0.994108. The new code still needs a fresh uninterrupted run to establish repeatability.

262 Engineer tests passed. After adding offset seams for wider shoulders, 23 spatial and loft checks passed including the new regression. All 616 steps and all five comparison controls ran in the browser with no reported errors. The ZIP integrity check passed.

## Not verified

The revised loop has not yet demonstrated near-replica quality. Single-view photos hide internal connections. No claims of physical strength, retail availability, exact part inventory, or production readiness.

## Where it lives

See [the local command](../../backend/pip_engineer/README.md) and [tests](../../backend/tests/test_pip_engineer.py).
