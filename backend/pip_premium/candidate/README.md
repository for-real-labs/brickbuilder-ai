# Premium assembly experiments

Use this package to investigate completion, appearance, construction and cost on the same briefs. It has no web selector or customer delivery path. The six-subject development pilot produced no approved deliveries on either workflow. Keep the existing Premium workflow in service.

## One job

From the backend directory, set `LDRAW_DIR` to the installed official library and `ANTHROPIC_API_KEY` in the calling environment. The existing isolated Python workspace must be available. Run each paid attempt in a new private directory on persistent storage.

```sh
uv run python -m pip_premium.candidate 'A compact tabletop observatory' \
  --arm candidate --max-parts 300 --out "$HOME/pip-trials/observatory-1"
```

Use `--arm baseline` for the merged one-by-one planner and builders. Use `--arm sculpt` for an experimental whole-model silhouette, surfacing and finish sequence. All three use the same customer brief, packaged set archive, supplier snapshot, model and $1.50 ceiling. Repeat `--photo PATH` for reference images. `--inventory PATH` accepts the existing inventory upload formats. `--larger-parts` supplies the standard design guidance. Photos, the prompt, inventory information and selected study material can be sent to the model. Keep trial outputs private.

A successful local run writes the approved source, ordered guide, inventory and preview. Use `result.json` for the outcome. A draft, including a fully replayed draft awaiting visual approval, is ineligible for delivery. Never execute the generated task scripts on the host. The checked MPD captures any host adjustments that were absent from a script.

### Retired grid numbers

In supplier builds the candidate accepts an obsolete grid number only
when the official LDraw file redirects to a stocked grid part with a
single, uncolored, identity placement and no other geometry. The new
number goes through all checks and into the guide. Old and new names
consume the same lot. This rule never applies to an uploaded inventory,
a part that already has its own stock entry, or a different pose.

### Paired curves

An overhang can carry two independently fitted contours on the same beam.

```python
def design(f):
    f.box(0,0,0,2,18,2,72)
    f.box(0,12,2,2,6,6,70)
    f.box(0,0,8,2,17,2,0)
    f.skin(0,0,8,[25,25],[(0,.5),(4,3),(8,3),(12,.5)],under=True)
    f.skin(0,0,10,[25,25],[(0,.5),(4,3),(8,3),(12,.5)])
```

For the lower surface, start at the bottom of the beam. Each target is a
positive drop in plates. Keep the entire depth clear of existing parts and
reserved cuts. The fitter uses upright, molded inverted parts, matching
their upper studs to the underside of the beam. A stepped stud gets a
spacer in its stripe color unless the design supplies a backing color.
Only a physical check of the finished model can verify connections, clearance
and installation order.

### One-stud extensions

If the first whole-model packing leaves separate groups after ordinary
alignment and seam repairs, the host can extend the nearest course one stud
onto a free upward stud or under a free socket. It uses upright connectors on
the stud grid and the current plate color. Only the loose root can supply the
new material. Groups of eight or more pieces need two distinct support
columns. A donor and its extension must fit in a single piece. Explicit
openings, occupied cells and the floor stay protected. The guest tries these
bonds once. Its proposal still needs the full inventory, clearance, load,
mounting and guide checks. A failed alternative leaves the original error
available to the builder.

### Optional side detail

After a whole-model design passes the physical checks, the host looks at all
four upright projections. It marks up to eight exposed rectangular areas on
level, opaque brick or plate walls. The drawing uses the current surface color
and requires matching stock for a side stud and backing plate. A marked area
is a suggestion. The builder still has to fit the mounts inside the wall.

When at least one area has two or more rows and construction funds remain,
one optional request sees the numbered drawing, original brief, photos,
palette and compatible parts. It may decline or return up to two designs.
Each uses a background, painted bands and local details. Identical panels
share a definition. The host fills the remaining cells with smooth tiles and
checks the entire assembly and guide. A malformed response, conflict or
truncation leaves the earlier geometry available for the same visual vote.
This call has a 1,200 token limit in the construction budget and cannot grant
approval. Shortened recovery runs skip this pass.

### Construction examples and mounting order

The sculpt planner receives up to three relevant, locally rendered examples with
their footprints and part counts. They use the same isolated Python workspace,
stock checks and connection tests as the design. A job caches these studies. The
builder keeps the selected tools, their dependencies and original customer input.
An empty response can retry with the requested scale and a narrower palette.

At planning time each illustrated construction is measured with all of its
supports. For each proposed size that contains the example, the study gives
spare width and depth in whole studs and height in whole plates. A suggested
X/Z exchange applies only to the proposed envelope. The original dimensional
and inventory constraints still apply to the entire assembled model.

- Coupled static wheel layouts use the 4.6-stud 85489a. The beam color must
  be available at the required length and, for `drive=True`, on the piston
  and second linkage as well. The full linkage extends slightly past 12
  studs on the current meshes. Leave clearance for the projecting end caps.
  On a linkage critique, the optional `slim_rods` variant uses outward-facing
  4274 half pins in 85489a wheels or 3700 supports. The crosshead moves one
  stud inboard. Each pair of 15712 clips grips one 30374 bar, with 10 LDU
  of shaft beyond each clip center. The pin's full-depth shaft can compress
  on insertion only at a measured seat. Both static collision grids, other
  obstacles and the assembly sequence still apply.
  This measures an assembled display pose. It does not verify a moving stroke.
- Paired 62361 arches can be compared with a recessed six-stud tile. A 3023b
  spacer seats on the 2458 bearing. The smooth tile spans the spacer and
  both end supports at height eight above the floor. Raising the tile one
  plate conflicts with the arch lip. Explicit cuts and contrasting colors
  in the lining footprint prevent the substitution.
- The flanged cylinder alternative can compare a recessed hub on a side-facing
  four-stud drum or a smooth cap on a two-stud round plate. Only the last
  layer changes. Keep the original configuration when an extra projection
  or closed stud would interfere. Upright drums retain their top connections.

- `f.rod(x,z,h,a,length,color,base=0,drop=1)` clips a vertical bar one stud
  out from the wall. The 60897 plate can attach to a stud below or an exposed
  socket above. The bottom of the bar is at h minus the drop in plates. Use
  half-plate increments from 0.5 through 6 for 3L or through 8.5 for 4L.
  `f.rail(x,z,h,a,length,color,base=0)` uses two 61252 clips per horizontal
  bar. For straight runs of 3, 4 or 6 through 96 studs it selects the fewest
  stocked 3L and 4L bars spanning that length. Adjacent ends provide no
  structural support. Each shaft needs its own clear axial insertion path.
  Use both helpers for static details only.
- `f.barrel(...,rail=accent)` fits rails one stud outside both shoulders
  on a horizontal cylinder at least eight studs long. Reserve two studs at
  either end of each run for the end fittings. With contrasting bands, the
  visual comparison can also try side rails in the first accent color.
  A blocked installation or missing lot still rejects that option.
- `f.seat` builds a two-stud-wide chair with a sideways curved back on two studs.
  `f.control` builds a static steering wheel on a round jumper. Reserve their full
  heights of eight or ten plates for a seat and seven plates for the control.
- `f.column` makes flanged posts with paired stays or a plain or conical shaft.
  `f.links` builds a narrow segmented strip with optional tapered armor. These
  are checked display poses. Neither helper certifies movement or working loads.
- `f.piston(x,z,h,height,color,rod,band,a,cap)` has a 4×4 footprint and takes
  a quarter turn. The default uses plain flanges. On shafts at least 18 plates
  high, `cap=1` mounts one small tile on each side. Reserve a stud around the
  head. At 21 plates, `cap=2` can fit wider discs with an extra course to
  keep the deck clear. Leave two studs around the head. These are static.
- `f.optic` can use an in-stock printed eye or clock face. A missing print
  cannot silently become a different part or color. A three-stud dish seats
  on a round jumper directly on the two side studs. Column caps keep two
  extra layers to clear the molding.
- `f.axle(...,large=True,fairing=color)` spans the 92402 tire with a
  six-piece arch on four mounting studs. Reserve the outer three columns
  on each side over six rows, from z−3 through z+2. Tie the end supports
  to the chassis from two to six plates above the floor. The lips add
  about one stud to the outside width. The standard crown is 13 plates
  high. Use `flush=True` for an 11-plate crown. Both share one footprint.
- `f.band(...,colors=[c,c],base=b,slim=True)` seats a one-plate light or
  marking between two matching rows. The polished packing leaves mounting
  studs at measured glazing sockets and can tile the remaining ledge.
  On a raked roof, the outer pillars match the body. Pass an explicit
  `edge` color, including black, for contrasting supports.

A disconnected cluster of loose trim may belong on an existing child. On the
first sculpting task, the host can move each such cluster into the local frame
of its sole connected instance. All copies must then have identical local parts,
colors and poses. The core stays intact. A shared brace or a loose cap without
a connection rules out this repair. Every proposed installation must pass the
same independent, cumulative, insertion and replay checks.

If a loose outer piece blocks an interior assembly, the first task can try
installing the outer pieces last. The host follows the measured insertion ray
and checks both sample grids. It keeps connected covers intact and installs
loose finishing pieces individually. Every resulting installation is checked
again, including after repeat detection. An earlier named assembly stays fixed.
The procedure changes only the installation order and grouping.

### Planning around available parts

The first search separates equipment families before measuring dimensions.
The scale comparison rotates through distinct feature queries before
returning more choices for each one. Each candidate must fit a proposed
envelope. Width and depth may be exchanged. The user’s dimensional limits
still apply to all projections on the final axes.

The art plan keeps the original customer blocks, scale guidance, inventory
restrictions, individual part colors and illustrated studies. It includes
mounting recipes for the features and examples in the study. The subsequent
construction and repair calls select tools separately. All choices still go
through actual assembly and stock checks.

### Selecting a construction example

The candidate uses related section headings in the same reference set as
supporting evidence only when the local section also matches the requested
hardware. Duplicate headings count once. A shared modifier or ambiguous name
alone cannot establish a match for a compound request. The baseline keeps its
original search behavior.

For each example the first three of six pair probes prioritize the requested
part terms in actual LDraw titles. The remaining probes follow the measured
connections in order. Try up to three distinct usable sections and offer at
most two. Prefer a matching joint with a verified mount. Retain attribution and
measurements in the job cache. Only the selected mount keys enter the builder
workspace. A file already present there stays in place.

In a private development replay of 105 feature queries, the first illustrated
joint shared a non-generic part term with the requested parts in 83 cases, up
from 47. The first card included a measured mounting recipe in 84 cases, up
from 82. Coverage fell from 101 to 98. A stack of round bricks illustrated
why a word match alone is insufficient for a request for segmented joints.

### Measured connection search

For a mechanism, check the exact connector in the pictured pair. A gear
request needs a gear on the shaft, a tire needs its rim and a hinge study
needs a clip on a bar or a pin in a hole. These are static examples. They
cannot establish range of motion, locking positions or load capacity.

The [reference shelf](../../pip_agent/examples/archive/README.md) includes
a compact lookup table for 833 sections. If a source description leads to
a stud attachment on an unrelated part, the candidate can search up to
four other sets by joint and stock. The alternative view isolates the pair
and up to six direct neighbors. Measurements refer to that crop. The two
parts alone are tested together. The whole model still needs independent
checks after reuse. Stale archive data disables the index.

On the same development sample, 11 of the 105 requests used these rules.
The number of first pairs matching the requested connector family and
required part rose from 1 to 11. Two examples each passed the family check
on the new search. Five first pairs could also mount on a studded plate.
Overall coverage rose from 98 to 99 and first mounts from 84 to 85.
First part-term matches fell from 83 to 82. These are search diagnostics,
not independent comparisons of the generated designs.

### Reusable units

A designer can work above a single stocked plate in the unit's own coordinates.
The first layer on that plate starts at h=1. Child units can contain more units.
Define one instance for each different design, including left and right designs
that need different wedge parts. Every installation uses a proper rotation.

```python
def design(f):
    f.box(0, 0, 0, 10, 2, 2, 72)
    body = f.unit("housing", 4, 2, 0)
    body.box(0, 0, 1, 4, 2, 3, 1)
    lens = body.unit("lens", 2, 2, 72)
    lens.part(15068, 0, 0, 1, 4)
    for x in (0, 2):
        body.mount(lens, x, 0, 4)
    f.mount(body, 0, 0, 2)
    f.mount(body, 6, 0, 2, 180)
```

For a horizontal mount, use the minimum X and Z of the rotated foot and
the support height. For an upright panel, pass `wall` with the anchor color
and use the same wall coordinates as `f.plaque`. The wall needs room for
spaced stud bricks. A child belongs to the parent that defined it. Each
installation consumes its own copy of the entire subtree. Check available
quantities after expansion, and validate the intact assembly order and guide.

### Fitting a continuous surface

The isolated builder can specify the desired profile without choosing each slope.
For example, this eight-stud panel has two stripes and a flat seat two plates high.

```python
def design(f):
    f.box(0, 0, 0, 8, 10, 2, 1)
    f.skin(0, 0, 2, [1, 1, 15, 1, 1, 15, 1, 1], [(0, 0.5), (3, 3), (7, 3), (10, 0.5)])
```

Specify one color per stud across the run. The profile points give distances
in studs from the starting edge and heights in plates above the deck. Use
`axis="x"` to run along X. Place structural mounts first. The fitter can step
over them or narrow an outer edge while retaining a full-width row and a
continuous path. Check the finished silhouette in the rendered views.

`f.relief` fits the same profiles to a braced vertical plate. Its distance
axis runs from the viewer's left or upward with `axis="up"`. Reserve two
studs in front. The inlays and their support plates travel together during
mounting. Round `f.barrel` covers now use the dish's actual rim depth.
The deeper standalone medallion remains available separately.

The fitter samples the upper contour every half stud. It penalizes tall steps,
reversed slopes and lost peaks. Stock and quantity checks constrain each strip.
It may miss a feasible combination when several partial layouts have the same
end height and tangent. Independent assembly validation, the full parts ledger
and the ordered replay remain authoritative.

Explicit whole-build limits such as `Maximum width 8 studs` or
`The model must fit within 10 studs of depth` use the extrema of the rotated
part meshes, including projections. X measures width, Z depth and Y height.
The parser recognizes a narrow set of English limits in studs, plates, bricks
or LDU. Other phrasing still relies on the design and review stages.

### Visual targets

The sculpt planner may specify up to three focal regions. Give each a name, a box in
global stud and plate coordinates and up to four accent colors. The editor and reviewer
receive the visual goals and the finished views. The camera estimates projected area
of the selected material inside each region, including the contribution from behind
the nearest glazed surface. Its close-ups help distinguish a hidden interior from an
empty one. The estimates cannot identify an object or establish quality. If the
design shifts away from its initial coordinates, rely on the full views.

When at least one square stud of a view shows transparent plastic over the
background, the editor and reviewer also get a separate material key for
up to two views. It distinguishes a clear panel, a panel backed by opaque
parts, an opaque surface and background. The original views stay unchanged.
A background pixel can be an intentional opening, and the key alone cannot
show that the edges of a window meet its frame.

For a six-stud wide enclosure, `f.skylight(x,z,h,color,glass=40,closed=True)` uses
two opposing curved panes and a tiled roof in a 6 by 12 footprint. Support both ends.
An open version has two narrow rails. Compare an open variant only when consistent
with the request. Both versions require the same fit and instruction checks.

### Spoked discs

`f.spokes(x,z,h,a,rim,center,base=0)` mounts a fixed eight-stud open disc on two
adjacent side studs. Its spokes connect the four round corners to a raised hub.
Allow two studs of projection. The installation uses a separate named assembly and
reuses the same definition for equal colors across the four wall orientations.
The alternative uses paired rounded plates on both ends of each spoke. Two crossing
plates tie the rails to a central foot. For a more open outline, set
`f.slim_spokes = True`. Allow 2.4 studs of projection. Each one-stud arm joins
the central foot to a rounded end plate. Each quarter of the raised rim bridges
two end plates. The small round accents follow the hub color. All three
constructions are stationary details. They cannot stand in for a rotating wheel.

The alternate profile can recognize a two-stud thick vertical disc with four
apertures, a complete cross, matching front and back, a uniform rim and a backing
for both anchors. Other designs keep their painted geometry. Each candidate must
pass independent assembly checks, mounting, whole-model validation and review.
If an initial response was truncated, try the local variations and shorter edits
before spending on any more detailed geometry. After an initial response with a
cutoff or at least 5,400 output tokens, skip the paid silhouette alternative.
Otherwise it can request up to 2,400 tokens of numbered edits to the verified
design. Only complete edit groups get tested. A final correction carries the
original concern and measured spans into its comparison.

### Flat round glazing

Use `f.porthole(x,z,h,a,diameter=6,glass=47,base=0,rim=15)` for a smooth
circular pane. The two lower side studs sit on bricks starting at h, three
studs apart. Their upper partners start five plates higher. Leave a clear
six-stud disc centered at h+5.5 and two studs free in front. The measured
rim runs from h−2 to h+13. A 3031 foot carries a 3795 and two 3022 plates.
The cross supports both ends of each 79393 rim tile. Eight 25269 tiles
follow the inner arc around a single 3068b. Check the glass color against
all five clear part IDs and the rim against 79393. Each copy consumes
17 pieces and four wall anchors.

Omit the rim for the original dish. A reviewer can compare the two on the
same mounts. Another option recognizes a four-wide transparent cylinder inside
a six-wide painted surround with the same center and depth. It requires one
clear face and intact jambs. Both the original and the alternative must pass
the full inventory, assembly and replay checks before delivery.

### Recovering interrupted designs

The continuation carries the original request and images, inventory constraints,
scale, measured helper placements and a bounded excerpt of the program. Keep
the exact complete lines locally. Replace only the unfinished final line and
append the remaining code. Discard a second cutoff or a restarted function.
A compact redraw keeps the same measurements. An incomplete repair cannot
replace a checked draft.

### Single-row panels

A one-row plaque spans 4, 6 or 8 columns on two spaced side studs. The optional grille color on a band adds paired round end details to this plate. The base must be available for both the plate and the anchors. Colored ends follow the original row order at every quarter turn. In response to a light or grille critique the host can compare a center grille on long single-color bands. It leaves existing multicolor markings alone.

### Small wheel arches

Use the guard color with the curved option on a small axle to seat two parallel bowed slopes on each shallow arch. The curved option takes precedence over the flat cap. The contour pass leaves the adjoining chassis deck intact near the crown. If the bearing course fails its first bond, the next packing can span the axle with an existing continuous plate instead of cutting it into separate colors. Each proposal still needs to pass the full support test.

For a flat cap on 98282, the four center studs can carry explicit one-plate
markings. The remaining spaces go to the stock-aware tiler. The builder keeps
the original 2×2 cover if no marking fits entirely on it. Duplicate markings
and overhanging conflicts still fail validation.

### Rounded segments

Set `f.ribbed = "banded"` or `"open"` before painting a series of upright
4×4 cylinders, each three plates high. The bottom plate can use a separate
accent color. Centers can move one stud in either horizontal axis at each
step. A 4032a ring carries a 65138 shoulder, which leaves four studs on top.
Two remain aligned across a one-stud offset. The banded option adds four
35480 plates around the core.

The host can propose the banded option for a critique of a stepped or
segmented shape. A cut corner, occupied seat, inconsistent color or
insufficient stock prevents the affected replacement. Inspect the result
for excess gaps and load on the mounting points. The segments form a rigid
display pose. They do not provide articulation.

### Upright curves

Set `f.round_walls = True` to follow a stepped vertical outline with rounded corners. The planner offers this option when the starter and curved brick are in stock. A shape repair can also offer it as an alternative to the last verified design. The host recognizes continuous runs of three filled cells around a missing fourth cell. It leaves square corners, explicit cuts, flat areas, mount seats and changes within a color band intact.

The 79491 starter plate turns one quarter turn relative to the 85080 bricks to keep both diagonal sockets engaged. A 27925 cap can close a remaining exposed course. A second packing keeps an ordinary tie layer at each end of the wall. Reserve each whole stack against available quantities, then check the resulting inventory, fit, structural support, installation order and full guide as usual. A failed offer cannot replace the current model.

### Last local repair

After a failed edit or an exhausted repair allowance, a whole-model job can try one unused construction option for the last visual critique. It starts from the checked program and keeps the mounting requirements fixed. A failed fit, repeated pose set or missing review allowance leaves the draft in place. The preflight estimates room for a full comparison at the last measured context size. The actual request still needs a separate reservation in the section review budget. No repair or final review funds transfer between stages.

The old design stays visible for comparison. A previous rejection cannot turn into an approval by selecting the same geometry again. A new winner must pass grouping, construction checks, the final multi-angle review and exact guide replay.

### Open cylinders

In a whole-model program, use `f.ring(x, z, h, width, color, courses=1, rim=None)` for an upright open cylinder with a floor and tiled rim. The outside diameter is 4, 6 or 8 studs. A 4×4 support centered beneath the floor seats the four quadrants. One to eight courses give a total height of `3 * courses + 2` plates. Keep an insert in the central `width - 4` square starting at `h + 1`. The model still needs to pass the actual joint, collision, stock and assembly checks.

The alternate contour can recognize a circular recess with a full floor, a one-stud wall and a level lip. Its rim needs the exact same color and height as the painted material. A marked surface, an occupied seat or a missing lot prevents this replacement. The reviewer can compare an eligible curved option in an existing review slot.

### Measured two-part details

Each technique card shows the source section on the left and one isolated joint on the right, at independent scales. In `pairLDU`, A sits at the origin with identity rotation. `Bxyz` and the row-major `Brot` place B in that frame. `pullB` is the direction that releases B from A in isolation. Each `open` entry gives the owner, connector kind and index, position and axis or span in A’s frame. These are candidates that appeared unused in the source. Other parts in the new design can obstruct them.

A numeric `mount.key` is available only when the measured pair fits intact on a 1×1 plate. Use `f.pair(key,x,z,h,a=0,colors=None)` in a sculpture or `pair(m,key,x,z,h,a=0,colors=None)` inside a task or named child. The corner is the front left of the rotated footprint. Yaw takes quarter turns in degrees. `WDH` gives the unrotated width and depth in studs and clearance in plates including studs. Paint support under `studXZ` and, where possible, `braceXZ` relative to the original corner. The helper rotates those offsets and preserves their studs in painted volumes. Supply two stocked colors in A,B order to override the defaults. A regular task must build its own supports.

Jobs keep the measured offsets and rotations in `pair-mounts.json`. The isolated builder receives only the two-part recipes it has been shown. It still checks actual inventory, collisions, connections, assembly, handling and exported instructions on the finished result. The recipe itself makes no claim about motion or strength.

In a local study of 90 feature searches, 87 returned examples. All 163 selected pairs could be reconstructed from the cards. Of these, 133 supported a level grid mount and 71 had a second compatible grip. All 532 placements on tiled test bases passed the four-orientation check and replay. These fixtures measure geometry only. The frozen autonomous study predates this change.

### What changes

* The planner measures stock and considers several scales. It selects techniques independently from the local archive. The builder sees up to four small examples, up to two per feature, with measured geometry, joined parts, connectors, stock alternatives and credit. The studio caches study results within a job.
* Up to six tasks run in fresh contexts. A builder can create local children, rotate them, use distinct handed elements, repeat a unit at many positions and snap to measured supports. Loose parts within a definition make its initial core. Referenced children attach in declaration order. Every instance must pass its own checks and mount intact on the previous work.
* The grid measures additional parts on demand. It uses a level bottom socket plane, integer stud spacing and the physical envelope at each quarter turn. A scan found 382 extra candidate IDs outside the fixed tables. Of these, 377 passed an isolated test on a 1×1 plate in all four quarter turns. The grid tries a central socket on this physical probe before exposing a shortcut. Every use still needs the actual fit and inventory checks.
* For sculpted foundations, `contour(m,x,z,h,[(depth,xOffset,width),...],color,top=None)` crosses two courses of plate strips over a varying profile. Preserve the bends and openings in that profile. Repeated straight cuts can still require a brace.
* The host can align loose components, bridge open seams with stocked plates or add same-color spacers below reserved studs. An explicitly flexible internal seat can move one stud horizontally before acceptance. Later tasks must engage the selected studs. Exact seats stay fixed. Alternative fits, including optional panel finishes, compete only after passing geometry checks.
* For a flat task the host can identify identical rigid branches from the contact graph. Each candidate copy has to pass independent build and installation checks. The expanded pose multiset must be unchanged. The verified guide records actual copies, installation directions and orientation. Before approval the host replays the actual exported STEP order. It verifies each loose part and intact installation against preceding parts, checks arrows and placement text, and matches all poses to the source. The interactive viewer and booklet use the same sequence.
* Once a complete sculpture fits, an optional fresh designer sees its proof and proposes a compact change in silhouette. Both candidates need full checks before a formative comparison. The preference does not approve either model. Four short design passes can change surfaces, contours, finish and small markings. The host tests independent edit groups if their combination fails. It retains only complete replacement ranges on truncated responses. Alternative packing can stagger joints, tile the visible layer and brace open seams. After a whole-model row is selected, it looks for vertical and horizontal cuts around repeated details, then verifies each recovered installation. Stocked shortcuts include paired wedge vanes, tiled side markings, linked decorative discs, low rolled mudguards, swept glazing, rounded horizontal shells, two-stud concentric end caps, rigid angled wedge panels and pinned spoked wheels. A pair of measured side studs can locate a tapered extension along 3–4–5 and 8–6–10 triangles. The optional alternative reserves $0.27 for finishing and $0.075 for mandatory section reviews. The raised track requires measured tire contact with a level finished bed.
* A failed interface can trigger a parent repair and revalidation of the dependent suffix. The section reviewer explicitly picks a row of physically valid alternatives. The final review receives six full views plus detail crops and can request a localized correction. A failed revision retains the previous checkpoint. A rejected build cannot be rescued by skipping review.
* Supported keyed fits include the central bores of 3648 and 3649 and the 32123 family of half bushes, and the 85489a/b wheel centers. The 3673 crank pin supports an exact static seat in 85489a and full-depth holes in four straight beams. A 32556 pin can seat two full-depth beams beside the driver, with its stop registered at the beam interface. The 85489b crank remains excluded. The shaft must traverse the new seat, and both collision grids remain active. Pins, clips and bars retain the existing measured rules. An exposed connector is a candidate until the complete insertion path is checked. The support tests are conservative heuristics. Rotation under load, hinge motion, clutch force, handling and stability still require further evidence.

### Sculpting and refinement

After the first surface and contour passes, the sculpting editor can request one independent critique of the current checked model. It uses the six final cameras and crops alongside the original user inputs. It can identify up to two separate visible problems. Each occupies one of the two remaining construction calls. The builder sees a measured drawing of the latest checked geometry and examples related to the problem. An invalid edit leaves the next builder with the last working version. The critique keeps $0.08 in the section budget for comparisons. Missing feedback, a cutoff or insufficient review allowance leaves the normal finish and pattern tasks in place. An uncertain charge still stops the job. This critique has no approval authority.

The designer can propose a silhouette using four to eight cross sections through the complete display. Use X or Z in studs or H in plates. A station gives the coordinate on that axis, the minimum coordinates on the other two axes, then the two spans. For example, at Z=8.5 the row `[8.5,2,1,6,12]` extends from X=2 to 8 and H=1 to 13. A planner may turn the suggested footprint before assigning coordinates. Explicit customer dimensions keep their original axes.

The editor compares these targets with slices through the transformed LDraw triangles, including overhangs, studs, glazing and separate attachments. It receives up to four of the largest differences, including empty planes. This measures the outside edges and cannot distinguish an opening from solid material between them. The measurements inform edits. The reviewer still decides visual merit from the request and rendered result, and the physical checker still validates the complete assembly.

The sculpting arm uses one set of shared coordinates. A first builder draws solid regions, erases negative space, and anchors shaped parts, exposed mechanisms and side-mounted details. Subsequent builders receive the rendered result and edit the source. The host packs stock into staggered courses and tries alternative contours and seam reinforcement locally. It tests repeated branches and cuts before naming real installation units. A physical failure discards the option. A visual failure preserves the latest checked draft for diagnosis.

The two workflows trade off explicit control of assembly boundaries against automatic packing and discovery. Dense sculpture can take significant CPU time, and automatic cuts may still leave a single large core. Good silhouettes, glass, smooth transitions and the structural quality of thin protrusions need evaluation. A passing geometry check alone never earns a successful result.

### Changes after the frozen trial

The frozen comparison used c50869860. Keep that revision when auditing or resuming its private study directory. The later changes below are separate experiments. They need a fresh trial, new holdouts and independent physical tests before qualification.

* `f.shell` uses four side anchors and a molded edge with smooth, louvered or round inlays. It supports 4×4, 4×6, 4×8 and rotated panels. `f.porthole` supports a clear aperture between two jambs. `f.optic` supports 2, 3 and 4 stud faces on two wall studs. The largest seats a smooth 3×3 tile within 68325. Tool descriptions depend on available materials. Always check the full inventory including quantities after expansion.
* For a painted support under 85080 or 27925, an interior stud can obstruct the rounded corner. Only that cell can become a same-color tile. The real diagonal sockets must still engage. An explicit plate remains in place and a conflict still fails.
* `f.propeller` has two keyed hub options, 6041 and 41530. Both require complete engagement on a 4519 shaft held through a 3700 bearing and retained by a 32123 half bush. The clearance test uses the hub axis and blade vertex radius. It rejects intersection with the floor, other parts’ conservative bounds or another rotor’s swept envelope. It cannot certify a running mechanism, friction or loads.
* Related vertical branches can have the same span and different bonds or colors. The search considers significant cuts at matching elevations with at least two thirds of part IDs in common by count. Small captive pieces travel with the branch. Check the remaining core, clearance and attachment before accepting each instance. Different variants receive separate definitions. Only identical local poses, colors and parts can share a copy label.
* If the loose core is disconnected, test short supports between unused, measured stud and socket planes. A column can fill one to three plates vertically. A 1×2 plate can bind adjacent seats with a height difference of up to two plates, from above or beneath. The extra search considers at most 128 possible joins across at most 12 groups. It preserves the original placements, uses existing colors and stock, and screens the proposed supports for interference and floor clearance. A proposed connection still needs the normal whole-model strength, collision, insertion, quantity, replay and visual checks.
* Count every physical copy when checking loads. If an otherwise valid assembly hangs from one stud, the loose core can take a second support or a cross-bond through existing same-color material. A cut into a child cannot be indexed as a loose part. Only root cells are eligible for repacking. The revised components still require complete validation, including each intact installation and the expanded model.
* Level and stepped supports in the loose core must clear the existing floor. The weak-joint packing starts the next attempt along the perpendicular axis. It keeps the bottom two courses available for cross-bonding and retains tile preference on exposed faces.
* If a revision collides with the same pair twice despite repacking, restore the verified geometry, its matching render and the original defect for a different edit. This keeps the original approval and replay requirements.

In a separate development run under a 420-piece cap, the baseline retained 158 pieces without a final guide. An early candidate stopped with 244 pieces and 117 replayed steps. After the optical change an independent attempt used the new recessed faces. It passed internal visual review and all 160 steps with 296 pieces. Those three attempts cost $2.728656 combined in reported model usage. A successful attempt alone does not establish reliability or delivery cost.

### Measured alternatives and repairs

The opt-in checker also reads the open stud primitives `stud6` and `stud6a` on round elements. It requires an unscaled orthogonal frame and ignores inverted primitives. It does not infer a bar fitting through that stud. The original checker retains its previous feature set.

`f.tip(x,z,h,style,color,trim,end=None,a=None,base=0)` seats a closed tapered finish on a 2×2 deck. Choose `flare` for a nine-plate flared neck, `cup` for a six-plate round lip, `point` for a seven-plate cone or `dome` for a four-plate crown. A flare or cup takes a smooth end tile in the body color unless specified. Point and dome use the trim color on the center tile. Optional quarter turns in degrees mount the form on two wall studs with a backing plate. A relevant critique of an upright stack can trigger an equal-height alternative for a narrow stem with a wide end. A painted course or declared ring using the top keeps the original support. The ordinary stock, contact, installation and visual checks apply to each alternative.

When the surface comparison encounters two successive 85984 or 54200 slopes,
it checks for a rise of three or four plates over a single stud. A stocked
3039 or 3040b can replace the lower wedge and three plates of same-color
backing. The next step then sits on its rear studs or one intervening plate.
The width, color, direction and support must agree. A cut or a reserved contact
prevents the fit. This alternative is subject to the same full-model checks
and visual comparison as the original.

After the detail passes the sculpting workflow can compare the last checked design with a different surface treatment in the same review. It tries at most two bonds. It fits 2×2 or 3×3 quarter-circle walls under curved caps, then fits stud-supported ramps along exposed steps. The 2×2 brick needs a turned 79491 starter plate above ordinary studs. The algorithm keeps painted stripes, cladding mounts, explicit cuts and seats. Each actual placement must still pass the stock, collision, support and guide checks. Failed and unchanged alternatives leave the checked model available.

* The review history compares multisets of part IDs, colors and physical transforms. A new edit must differ from previously reviewed rows. A repair can retrieve a technique missing from the first draft, one matching reference crop per repair and at most two additional studies. The editor gets orthographic coordinate scales and two perspective views of the selected model. Quality review uses unmarked views.
* A 93273 crest rests on two raised sockets between its ends. For a different profile, `f.roof(..., flush=True)` fits the lip of 18972 or 65632 to the roof tiles and rear slope at five plates above the base. If the reviewer flags the glazing, the host can offer this fit once alongside the edited design.
* After an explicit count failure, a separate packing crosses the other axis and prioritizes spanning parts before tiles. It leaves the painted colors and volume in place. If the limit still fails, the repair includes the smallest measured count, common lots and incompatible colors. The same inventory and visual gates apply.

In a local replay of 43 development programs, 25 alternatives passed with different geometry, ten were identical and eight failed physical validation. A masked automated comparison favored four of six variants over their original finishes, with one tie. It favored the saved reference in all six comparisons. These are development observations. They do not change the frozen qualification result or confirm physical construction.

### Accounting

`charges.sqlite3` authorizes each model stream before it starts. Reservations and settled costs are in billionths of a dollar. The stored provider usage includes cache writes and reads, image input and billed reasoning in output. Truncations and failed calls stay in the ledger. An interrupted or uncertain call retains its reservation and blocks more calls. Job creation refuses to overwrite prior work. This is a single-host ledger requiring persistent storage. It does not restore an interrupted model conversation.

| Candidate stage | Model cap |
| --- | ---: |
| Research and layout | $0.18 |
| Construction | $0.72 |
| Repairs and continuations | $0.30 |
| Section reviews | $0.15 |
| Final review and recheck | $0.15 |

The model's task countdown is advisory. Authorization, maximum output and the no-retry client enforce the local spending policy. CPU seconds include child processes. Elapsed time and file sizes are diagnostic inputs. Production compute and delivery charges require independent metering. The $0.30 and $0.10 allowances are proposed ceilings for qualification.

## Paired evaluation

Use the private briefs CSV with unique IDs Q01 through Q12 and the original Q11 photo. Q01 is an original creation. The holdouts are Q05–08 and Q10–12. Keep stress subjects such as the narrow coupe and an unseen subject outside the release denominator. Preparation records content digests of the Python engine, example archive, supplier catalog, LDraw geometry, input photo and schedule, plus the model ID. The runner and evaluator check these again. Keep the prepared directory and code revision together. Approved results also record digests of the exact model, guide and inventory to detect later edits. Use separate directories for development runs and the release trial.

```sh
trial="$HOME/pip-trials/paired-1"
uv run python -m pip_premium.candidate.benchmark "$trial" prepare briefs.csv input.png --strategy sculpt
uv run python -m pip_premium.candidate.benchmark "$trial" run --limit 1
uv run python -m pip_premium.candidate.benchmark "$trial" blind private-sources.json
uv run python -m pip_premium.candidate.benchmark "$trial" report
```

Preparation freezes original prompts, the user photo and the candidate workflow. Use `--strategy candidate` to compare the earlier multi-task design against the same control. Mixing strategies in a cohort invalidates it. The randomized schedule contains three attempts per workflow and prompt. The run command makes paid calls and skips recorded attempts. Its limit counts additional jobs. Unsettled usage stops scheduling new attempts, including on a restart. By default the batch also stops after four candidate failures, when 33 of 36 becomes impossible. For a requested measurement of the full cohort, use `run --complete-study --limit 72 --workers 4`. This keeps the same acceptance criteria and per-job ceilings. It schedules up to four isolated jobs at a time. A full paired cohort can authorize at most $108 of model usage. Use storage that survives worker exits.

Run the blind command once after the paired trial. Only this offline command reads the private JSON mapping from prompt IDs to saved comparison MPD paths. It renders six matched views with consistent lighting. For models authored on different axes, add an optional `"front_degrees": {"Q01": 90, "Q01-1/candidate": -90, "Q01-2/baseline": 180}` entry alongside the paths. Use the angle that views the subject head on, measured from negative Z toward positive X. Unspecified bearings are zero. Set these from each model’s natural facing before rating. All six shots use the same relative camera angles. No bearing information is sent to the designer or shown on the labels. Incomplete geometry goes into `evaluation/incomparable.json`. Keep the key private. Each independent judge receives the anonymous images, original prompts and one shuffled CSV. Use `left`, `right` or `tie` and rate each side independently from 1 to 5.

| Axis | Evidence |
| --- | --- |
| Aesthetics | Recognition, silhouette, proportions, palette, curvature, finish and focal detail |
| Complexity | Distinct features, layered construction, interiors, mechanisms and purposeful modules |
| Parts | Useful specialized shapes, sideways work, economical reuse and availability |
| Buildability | Connection and clearance evidence, structural support, sequence and legible instructions |
| Fidelity | The original request, constraints and distinguishing details in any input image |

Use 1 for major deficiencies, 3 for a competent build and 5 for an exceptional result. Inspect anonymized instructions and physical evidence separately before completing buildability ratings. The render packet alone cannot certify buildability. A majority of three reviewers must prefer the candidate for a visual win. Ties and failed candidate jobs earn no win. A failed baseline loses its attempt. The report lists those unopposed completions separately and counts only blind votes toward the 24 wins. Repeated views of an archived model represent one historical design.

Supply measured candidate charges for **every** attempt in `costs.json`, keyed by trial ID such as `Q01-1`, with decimal `compute_usd` and `delivery_usd`. Include rendering, validation, guide generation, queue, storage and delivery exactly once. Record independent physical build outcomes in `physical.json` as booleans for `car`, `leg`, `wing` and `axle`. Require builders to work solely from the generated instructions. Leave missing evidence unset.

The report rejects incomplete pricing, unsafe deliveries, missing ratings or physical evidence, and attempts at or above $2. It requires 33 verified results, 24 wins and a holdout majority against each comparator, improved mean aesthetics, complexity and parts scores, mean attempt cost at most $1.60 and total candidate spend per successful delivery below $2. These local checks do not replace a production spending guard.

## Frozen study

A private trial at c50869860 ran 12 original briefs, three attempts each on both workflows. Seven prompts were held out. One uses the original input photograph. The saved comparison files were used only during offline evaluation.

| Metric | Pip #642 | Sculpt candidate |
| --- | ---: | ---: |
| Approved and replayed | 0/36 | 4/36 |
| Held-out approvals | 0/21 | 0/21 |
| Model requests | 381 | 577 |
| Truncated | 110 | 24 |
| Truncation spend | $11.598808 | $4.108604 |
| Model usage | $26.348012 | $29.078448 |
| Mean per attempt | $0.731889 | $0.807735 |

Every provider request settled. Both workflows stayed under the $1.50 model cap. With failures included, candidate usage was $7.269612 per approval before infrastructure. This misses the $2 objective. The most frequent last signal was a failed section visual review (16 cases). A replayed draft is still a failed attempt.

The baseline failed on all four trials that the candidate passed. Those four unopposed results carry no blind comparison credit. The offline comparison packet contains four eligible archived pairs. No human votes have been submitted. No release wins have been recorded.

For a separate diagnostic, a fresh automated critic received six aligned anonymous views, the brief and any input photo for each retained pair. The sides were randomized. The comparison includes unapproved drafts. The same model family was used for design and critique. These are exploratory preferences only.

| Comparator | Candidate preferred | Ties | Aesthetics | Complexity | Parts | Fidelity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Saved references | 0/29 | 0 | 2.41 vs 4.59 | 2.66 vs 4.31 | 2.31 vs 4.34 | 3.24 vs 4.83 |
| Pip #642 | 21/21 | 0 | 3.81 vs 1.05 | 3.81 vs 1.19 | 3.76 vs 1.62 | 4.57 vs 1.05 |

Scores are candidate vs comparator means out of five. No physical score was inferred from the images.

### Grouping check on preserved geometry

An offline paired test flattened the 29 retained candidate designs, including rejected drafts, to isolate grouping from model design. Both versions replayed all 37,845 physical placements. The follow-up put 5,141 pieces into distinct installations, up from 4,032. Twelve cases increased and 17 were unchanged. Nine of those gains came from the 16 retained held-out models. Larger variations reduced placements from exact repeat references from 2,516 to 2,058. The digital guides used 22,126 steps instead of 22,068. The study awards no quality credit for these counts.

For normal generation, keep existing definitions intact. When a root has loose parts and flat authored children, the host can recover assemblies from the loose core before installing the original children in order. Preserve deeper hierarchies. Test every proposed order again and fall back to the original verified task on a failed fit. This recovered four complete legs while keeping the six original panel installations on one test model. The alternate geometry is identical, with no additional model spend.
