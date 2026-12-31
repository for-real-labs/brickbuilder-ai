# Pip Engineer

Experimental local photo-to-Python designer. In local Pip lab, select
**Engineer · Claude Sonnet 5.6** under **Engine & model**. Choose a reference
photo and click **Save & generate**. The run label is local history metadata.
Study photo shows the photo analysis. Render shows the revisions. Select &
export records the outcome, spending and predicted part uptake. The saved
harness excludes the photo. Choose it again when starting a new session.

## Command line

From the backend environment, set
`ANTHROPIC_API_KEY` in the parent process and point `LDRAW_DIR` at an unpacked
official parts library. Use a fresh private job directory per generation.

```sh
export PIP_STUDWORK_JOB="$(mktemp -d)"
python -m pip_engineer reference.png --inventory parts.csv --budget 1.90
```

The optional parts CSV uses the header `part,color,quantity` followed by
rows such as `3023,4,2`. Supply normalized LDraw IDs and numeric LDraw colors.
Pip Lab accepts the same file alongside the photo. The list and image go to
Anthropic and stay in the local run. A new run needs fresh attachments.

The list determines which IDs may appear, including inside helpers, repairs and
the final instructions. Quantities and colors are flexible. The photo guides
placement, scale, shape and pose. The report's `inventory_usage` records ID
coverage and how many pieces also fit the original color and quantity counts.
Omit the CSV for open-palette photo experiments. No set model is needed.

For isolated subjects on transparent backgrounds, a validated inventory build
can undergo local fitting even when no paid review fits the remaining budget.
Pip matches rigid copies of its fan blade templates, compares alternative
lengths and angles, then moves unshared pivot columns to nearby supporting
studs. It can also try a narrower angled rail under the original cap of an
independent cylinder stack. These proposals must pass workshop validation.
If a fit improves the front outline, `stock_fits` records the measured
silhouette overlap by revision. Silhouette overlap alone does not check colors or depth.

With compatible parts available, Pip also tests slender Technic stacks on
exposed studs. The `curved_stem` helper connects 62462 joiners with 2780
pins and adds a 40378 bend. Its end can take either a 40379 tip or a bar
mount using 78258 and 85861. Use yaw in 22.5-degree increments for mesh
alignment. The angled mount returns a local stud frame.

For repeated upright colored features, the local fitter compares their
projected directions, spacing, visible color areas and stock color matches.
The weights are experimental and tuned on one reference. A thinner support
can be selected with up to six percentage points less overlap when summed
angle error falls by more than 0.2 radians and the combined error falls by
more than 5%. Inspect `stem-fit/fit.json` for these measurements. The
workshop still checks each proposed export. Static checks cannot establish
the strength of thin supports.

Additional positional photos should show the same set. Engineer aims for $1.
The default and maximum spend limit is $1.90 in Claude API calls, including analysis, design, edits and comparison. Compute and
parts are excluded. The workshop reserves estimated input with a margin and the entire
allowed output before streaming. A lost response retains the reservation. When a call
cannot fit, inspect the report instead of restarting in a fresh job as a retry.

Sonnet studies the photos. The same model receives the photos, that study and dimensions from
individual part meshes. Its Python script runs in Pip's restricted subprocess. Use a
separate unprivileged sandbox account or container on shared machines. Never run a
generated script directly. Every revision starts from the script, discards any claimed
connections, checks the actual placements and renders two views. Sonnet can edit ranges
of the source after seeing errors and renders.

Inspect `runs/engineer/report.json` and the numbered revision folders. A draft is
diagnostic. Only a verified instruction export gets a root `model.ldr`. The visual
comparison is an estimate. Inspect the renders as well. The upload checker uses an
open palette. It cannot guarantee retail color availability, balance, clutch strength
or that a hidden connection matches the original design.

The surface audit tests for triangle edges crossing the interior of another
triangle, including on angled assemblies. It does not detect every kind of
containment or prove insertion clearance. The script may be revised even after
passing the checks when the visual comparison reports differences. Each new
candidate must pass independently. The last selected passing file survives
failures and budget exhaustion. With fitting enabled, the editing loop sets
aside the smaller of $0.27 and 25% of the cap after the first successful
build. The final comparisons still have to fit within the same job budget.

For an isolated object on transparency, the runner also fits the selected
draft to the reference when the budget allows a final comparison. Disable
this with `--no-fit-pivots`. Local search can raise single-stud mounts,
rotate projections, vary matching tapered groups, extend paired side tiles
and substitute a hinged support for a stack of plates. It works on Claude's
placements and their connection graph. Each candidate must pass the workshop
again. Claude reviews both views of the alternatives beside the original.
The report records the choice and the selected folder. The original design
program stays in its revision directory. The selected variant contains a
placement script, parts and regenerated guide.

When budget remains after pose selection, the fitter can propose a second
visual review. It recognizes repeated tapered subassemblies, curved strips
covering a sheet of plates, and shallow clear pieces on a translucent field.
It tries curved rims, replacement fairings and raised foreground details.
Each candidate goes through the full workshop. The comparison includes the
incumbent and uses the photo and two rendered views per option. The
`surface_review` field holds this comparison. When selected, `surface_folder`
is relative to the accepted revision, including any intermediate pose folder.
The lab exports that variant. The measured outline is only one factor in selection.

If the remaining API budget is at least $0.14 and the comparison still
reports differences, Claude can make up to six edits to small attachments.
The engine identifies isolated branches on front-facing round studs. Claude
can turn a branch or write a fresh local Python assembly anchored to the
stud. Replacement scripts run in the restricted worker. The fitter can
omit a colliding adapter and center a decorated bar between two projecting
neighbors. A round foundation and curved stalks are also possible at this
stage. Every candidate must pass the full workshop. The reference and
validated renders go to the final comparison. The report stores
`detail_review` and, if changed, `detail_folder` relative to the accepted
revision. The lab uses that folder for all export artifacts.

The detail comparison can include another candidate with broader tapered
surfaces, a continuous curved roof, contrasting inset trim or pointed ends.
The matcher checks local part arrangements. If the deeper surfaces prevent
a valid assembly sequence, the fitter checks the independent changes alone.
A truncated optional attachment response is discarded and recorded in
`accents-error.txt`. Local candidates can still qualify for comparison.

On a transparent reference, Pip can also try adding curved panels to gaps
visible between existing sections. It samples the front studs and rear sockets
of plates facing the viewer, projects proposed extensions into the camera used
for review and checks the missing area against the color of the support. The
search checks up to 512 sites, ranks the projected shapes and tests up to 400
placements for at most 14 additions. A depth comparison filters options that
would hide existing detail. A candidate needs a valid instruction sequence
before it can enter the detail comparison. The extra images count against
the same budget as the rest of the job.

For adjacent tapered groups on round pivots, the same final review can also
include a coordinated pose. Pip renders angle and length options into masks,
then scores neighboring pairs against the reference. A spacing penalty
discourages tips from crossing in the picture. The search checks each move
against fixed parts and other groups. Where a row of pivots has accessible
studs, Pip can add a curved cover on one or two round supports. Both posts
go in before the cover plate. If the covered assembly fails the workshop,
the uncapped pose can qualify through its own replay.

The candidate's `fit.json` stores pivot indices, relative degrees and replacement
lengths in studs. A length of zero preserves the original pieces. The
`covers` records include mount and brace indices for the posed build, followed
by the angle in degrees and lift in plates. A null brace denotes a single
support. Check these attachments by hand before ordering parts.

## Sculpting tools

A script can choose a local frame and build with individual parts or use the
following helpers. Each helper emits regular individual placements into the
same restricted runner. The workshop checks the resulting geometry and joints.

- `vane` and `plume` make tapered surfaces 6, 8, 10 or 12 studs long. The
  optional curved rim plugs a claw into a side stud. The reach extends beyond
  the nominal length. Stagger the mounts of neighboring elements.
- `blade(length, color, f=world, edge=379, side=1)` builds a 10 or 12 stud
  tapered shell with a contrasting edge and projecting curved point. Leave
  three plates below the mount and stagger the depth of overlapping shells.
- `fairing(x, y, z, color, f=world, wide=False)` places a mirrored pair of
  tapered wedges on a short plate support. The broad end is centered between
  studs at x and extends from z to z−9. Use a six-stud width or set wide
  for an eight-stud width. Place it over a supported sheet at height y.
- `tilt` makes a single hinge. `bank` uses two hinges to support a wider
  tilted assembly. The returned moving frame lets the designer build as if
  the platform were level. Check clearances on the descending side.
- `sweep` builds an S-shaped support from two 7324 elbows joined through
  opposing stud bricks, then tilts its end by 21 degrees. The fitter can
  also replace exact `bend` assemblies with a sweep while carrying their
  attached end sections along. Give each stem and its tip a distinct shared
  module name for this replacement.
- `bend` bends a stack of round bricks twice and returns an angled end stud.
- `dais` builds an interlocked display floor with rounded corners and returns
  the available stud positions. Reserve anchor locations before adding tiles.

The exact script contract is in [design.py](design.py). These are construction
techniques. There is no Kingfisher model or set-specific layout in the kit.

## Matching the outline

When the first photo isolates a subject on transparency, the report includes
silhouette intersection over union (IoU) for validated drafts. The photo and
front render are centered and scaled uniformly. The comparison measures the
outer shape and holes. It cannot verify the pose in depth, part choices, surface
detail or the assembly method. Camera differences can affect it.

On a validated draft that needs refinement, the runner can try small changes
to vane lengths, matching pivot angles and bent support heights locally. During the design loop it
proposes at most one candidate with a predicted IoU gain above two percentage
points. Checking this candidate consumes one revision. Only an independently
validated candidate can reach Claude for comparison. The comparison still
counts toward the same generation cap.

For an inventory build with two opposing groups of matching fronds on a
shared support plane, Pip can rebuild the groups on staggered plates. It tries
available blade lengths, angles and exposed studs against the transparent
photo. It can then cover gaps with curved slopes and align tapered ends with
dark edges. These local changes use only listed IDs and must pass the model
checks. Other support layouts skip this pass.

For two to six matching eight-stud blades, Pip can compare alternate curved
tips using listed slopes 80177 and 80178. It evaluates combinations of angles,
trim locations and tip shapes together. The search uses silhouette, relative
color saturation and the remaining inventory. For outlines within 0.1
percentage point of each other, the new tips win only if they match more
pieces in the listed colors within available quantities. Colors and counts
remain flexible. Every placed ID must still be listed.

For two tooth plates on separate round pivots on a common rotating panel,
Pip can try a narrower opening. It looks for a short central insert and a
two-layer panel with a six- or eight-stud upper edge. It extends the rim
with supported cutout slopes, tries two offsets for the tooth plates, and
compares raised mounting positions and angles. For compatible bent stems
it also tests nearby foundation studs against color regions in the photo.
The existing design stays in place unless the export validates and the
centered silhouette improves. This search depends on the draft's geometry
and a transparent photo. It does not infer arbitrary internal mechanisms.

## Local repairs and photo comparison

For a connected draft with up to six mesh clashes, Pip can rotate a branch
on a single round stud by up to 12 degrees. It replays the resulting script,
checks connectivity, and checks the meshes again. The original script stays
in `build.py` and an accepted adjustment is recorded in `seated.py`.
The adjusted design still has to pass the instruction planner and replay.

Photo review can also compare a shorter paired hinge mount, a curved round
stem with the original cap, and a circular tiled pool with raised clear
pieces. These are optional candidates for matching physical arrangements.
The pool requires separate base and surface sections, a five-plate black
foundation, and blue and clear elements. It skips surfaces supporting
other sections. The candidate preserves the original support locations.
The local searches use CPU time. Claude comparison calls and image inputs
count toward the generation cap.

On front-facing fans of four to eight standard plumes, the detail pass
can move independent round posts across nearby studs on the same plate.
It compares projected coverage for different lengths, heights and angles.
Long blades can carry a swept tip on a recessed side stud. A second pass
recognizes paired tapered panels on separate pivots and tries closing the
gap by changing the depth of one post and rotating both panels. Both
proposals must pass mesh checks, planning and replay before photo review.
These operations only apply to matching joint and part arrangements.

The photo study can include up to four footprint searches. For example,
`FIND 6x10 STUDS 4x2` asks for a six by ten stud footprint with four
columns and two rows of studs at the highest surface. The local search
prefilters individual LDraw part headers, checks the actual mesh bounds
and stud spacing, and considers a quarter turn. It supplies up to three
suggestions per query to the designer regardless of part category. A
match says nothing about the available colors or original inventory.

`footprint_matches` records those suggestions separately from the model's
guesses in `predicted_ids`. The counts in `selected_parts` describe the
final export after fitting. A part appearing in both lists may be counted
in both. A finishing pass can also infer a footprint from paired tapered
wedges, a supporting plate grid and a row of round caps. It can replace
the wedges with a continuous shell and brace. Short decorative slopes on
a display deck can become separate steep fins on jumper plates. Both
changes go through planning, replay and visual review.

Pip also compares a shorter span on paired arrays of independently
pivoting plumes. The fitter moves mounts to other studs in their support
planes, checks the meshes, and measures the entire centered outline
again after each change. It can use a footprint suggestion on a wide
fairing before the final comparison. A higher outline score still needs
visual review. The comparisons share the existing API cap.

When the checker finds several detached asymmetric caps, Pip tries
aligning the socket under each top stud with a unique nearby stud in
the same module. If replay identifies a trapped brick, Pip can exchange
its position with a different length brick of the same width, height
and color in that course. The new seam must pass independent replay.
The lab exports the verified placement script after either correction.

The final layout search uses transparent photo backgrounds. It estimates
scale from the stationary assembly, then tests pivot angles, nearby stud
positions, and rigid moves of hinged decks or tall posts. The full outline
is measured again with uniform centering and scaling. Candidates must pass
the workshop before Claude compares them with the incumbent. The same
budget covers that review. See `layout_review` in the report and the
layout folder's `fit.json` for measured movement. A higher silhouette
score alone cannot establish a matching model.

## Spatial planning and review

The photo study writes a proposed body volume and axis, head frame and
projection, independent left and right attachment planes, and mounting
techniques to `spatial-plan.txt`. Claude sees this plan before writing Python
and during revisions. Depth hidden by the photograph is an estimate. The
plan guides the designer and does not constrain every placement numerically.

`swivel(x,y,z,yaw,angle,color,f=F,lift=3,side=1,reach=1)` returns a mounting
frame. Two 87087 side-stud bricks turn a branch out of its original plane.
85861 round plates provide clearance below and beyond the joint. Choose
1–12 plates of lift, 1–8 of reach and side ±1. In a front frame pitched
90°, negative angles swing local +X toward the viewer. Positive angles
swing it away. Attach the first plate at the returned origin.

When the inventory permits it, a local fitting pass can also rebuild
compatible opposing fans on independent swivels and turn a whole branch
bearing two tapered plates. The search tests alternate attachment studs,
clearance, connectivity and instruction replay. It currently recognizes
3565 fans on narrow rails and paired 61406 or 61406p05 tips.

Each visual comparison uses front, side, rear and three-quarter renders
of the exported instructions in one sheet per candidate. The report
records projected width relative to height for each view, including a
second measurement excluding the bottom quarter to reduce base effects.
For recognizable paired tips and fans, a flat group vetoes a near match.
A mechanically valid export can remain available when Claude rejects
the likeness or the budget runs out. Check `near_replica` and the review
text separately from the selected build. Neither proves physical stability.

The optional torso pass recognizes a reverse panel made from 10–20
consecutive four-stud strips on matching 11211 mounts. It shifts the
panel four plates outward, inserts two tapered laminations and uses
15068 curved slopes to finish the sides. All added IDs must be listed.
This specialized fit follows the swivel search. Other structures rely
on the designer and the four-view critique.

## Building rounded sections

Claude can use `loft` in the restricted Python kit. Each tuple gives the
width and depth in studs and the height in plates. The helper fills an
elliptical cross section for each layer and returns the frame at its top.

```python
top = loft([(4, 4, 2), (6, 6, 4), (4, 4, 2)], 272, bricks=True)
put("3024", 0, 0, 0, 0, f=top)
```

The first two layers cross plate seams. Use `backed=True` only on an
existing studded backing. With `bricks=True`, three equal layers can
use 3001 and 3004 bricks and 3024 plates. The plate courses can also
use 3023, 3623, 3710 and 3666. Leave cells open for other assemblies
with `recesses=[(x, z, first_layer, stop_layer)]`, counting from zero
and excluding the stop layer. Check for unsupported overhangs and
exposed mounting studs. All ordinary workshop checks still apply.

The optional face fitter recognizes one arrangement of a 90370 detail
and two projecting tooth plates on a swivel. It measures the two-layer
backing from its studs, reserves a channel for the tip mounts, places
a core behind the outer markings and searches twelve neck positions
and angles against the photo. It submits only a verified assembly to
the four-view comparison. This search needs an isolated reference
with transparency. The loft helper itself is available on any subject.

## Planning and checking depth

For a supplied inventory, plan body dimensions and axes, the direction of the head and its projections, the separate wing planes and the available joints before writing the script. The plan describes intended geometry. Check the exported geometry in the four views and use the measured angles to catch flat projections. A mechanically valid draft can still receive a DIFFERENT rating.

- `core(x,y,z,rows,color,width=4)` provides front and back mounting frames and a top frame. Attach the skins separately. Width 2 and 4 use different bridging plates.
- `podium(0)` provides a rounded display base and returns its deck frame. The optional pool fitter requires an isolated circular foundation and independent transparent water sections. It skips water that supports other assemblies.
- For front-mounted `swivel` and `frond` groups, the local search tries adjacent stud positions, standoff heights, yaw, joint direction, reach and blade offsets. It checks neighboring blades together while preserving the original sweep angles. It runs at most once per design loop, with a 150-second search limit. The script must pass the ordinary review again. See `before-clearance.py` for the previous version when a repair is kept.
- The short-end repair recognizes one local 61678 cap at a colliding 87087 mount and tries a raised 11477 when both replacement IDs are available. The original is retained if the review fails to improve.

These repairs use local geometry. They cannot infer hidden joints from one photo or establish physical strength.

## Recovering volume after mechanical repairs

Claude can flatten moving sections to make an invalid design pass. In the inventory review, Engineer now looks for these cases before comparing the final four-view sheets.

- When both measured fans are flat, the source fitter looks for a pivot feeding a frond in the same loop. It tries swivels with longer blades swept farther back. Both banks must yield placements before the normal full-model validation. Other pivots stay unchanged.
- A four-stud spine on a 2 × 4 brick with a shallow, two-color reverse panel can receive a wider foundation, vertical ribs, a stepped shell with curved slopes and an optional collar. The support geometry determines the frame, height and colors. This repair requires a separate panel module.
- On a rotated head with an overhanging two-plate base, the fitter can try narrower plates and opposed crown slopes at measured stud heights. It preserves the jaws and checks the entire assembly again.

These are optional construction alternatives for matching geometry. They add local solver time and candidate images to the budgeted visual comparison. A result can pass mechanical replay and still score poorly for visible shape.

## Fitting feather coverage to the photo

For a transparent reference and two banks of supported swept blades, the inventory reviewer tests in-plane rotations at the shoulder. It scores pixels newly covered within the reference and penalizes excess outside the outline. The motion keeps the out-of-plane tilt. A second pass searches for inventory-backed plates with curved ends that can seat under an existing edge. Mesh checks reject colliding moves and the planner must produce a verified guide before a variant goes to visual review.

A compatible single-post head carrying two projecting tips can try a raised pose. The fitter finds both jaws in the connection graph, moves attached pieces with each jaw, and can add curved trim at a supported molded shell. Another candidate lengthens a beam by two or four studs using alternating plate seams and retaining the original end assembly. These are optional candidates with specific joint and part requirements. The front silhouette score cannot establish an accurate replica.

### Comparing a spatial plan with the export

Engineer reads body width, height and depth, the head direction and independent root-to-tip vectors from the photo study. The repair prompt carries these targets forward. For a typical frontal fan loop the repair uses each bank’s signed depth angle. A side-stud mount can stay on its column while the solver searches for a clear joint pose. On a core bank, `sheet(cells, color, 0, f=F, layers=2, short=True, spine_width=4)` places inner strips across even side-stud rows and bridges them with vertical plates. Match the width to the core. The standard part and assembly checks still apply.

See `final_views.spatial_comparison` in the report. Positive angles point away from the camera. Measurements use the long axes of 61406/61406p05 and 3565 as proxies for a beak and feathers. The body envelope uses named torso sections in flat exports and includes exposed studs. Missing labels or unrecognized geometry can leave fields absent. The reviewer sees the measured angles, any reversed projections and four rendered views. A matching envelope or angle alone cannot establish surface fullness, structural strength or likeness.
