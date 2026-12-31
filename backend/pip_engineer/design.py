"""Design contract for the photo-guided Python engineer."""

import re

from pip_agent.sandbox import build_kit
from pip_premium_chatgpt.engine.paths import LIB

from . import landmarks
from .footprint import searches
from .vision import ask

CONTRACT = """
Apply the spatial plan first. Choose a common body frame with real width, height and depth. Build the volume around a connected core with front, flanks and rear. Track all three axes of each child frame. The head, eyes, side markings and projecting features share its orientation. Build paired appendages from distinct shoulder mounts with independent sweep and pitch. Check the side and rear profiles mentally. Separate parallel sheets at different depths still read as a relief.

Return ONE complete executable restricted Python script inside a python fence.
math and random, functions, lists, dicts, loops OK. No other imports, files, classes, with, globals,
getattr, underscore attributes, str.format, print debugging, or predefined models. Use string part IDs.
module("name") labels subsequent pieces for diagnosing errors. Use descriptive distinct names per section.
part(pid) gives .w .d (stud width/depth) .h (plate height), .studs (x,z,h) from low footprint corner.
put(pid,color,x,y,z,yaw=0,f=world) places by CENTER of body footprint, BOTTOM height, then rotates
about center. Global +x right, +y up in PLATES (2.5 per stud), +z away from camera in studs.
Studs of a 2x4 centered at (0,0) are x=±.5 z=±.5,±1.5. Align all seams. Positive yaw turns +X to -Z.
frame(x=0,y=0,z=0,yaw=0,pitch=0,roll=0,parent=world) returns a local system, same units.
Applied in order yaw then pitch then roll then translate in parent. Angles degrees.
A=swivel(x,y,z,yaw,angle,color,f=F,lift=3,side=1,reach=1) uses two 87087 and lift+reach 85861. On a front-facing F (pitch 90), yaw sets the in-plane bearing, angle swings local +X out of that plane. Use negative angle toward the camera (e.g. -32 for a projecting head), positive away (e.g. 25 for swept wings). Side ±1 offsets the root -1.2*side studs along the unswept local Z. Attach a plate at local zero in A. Leave clear space behind a swept branch. Lift 1..12, reach 1..8.
T=loft(profile,color,y=0,f=world,recesses=[],bricks=False,backed=False) builds overlapping elliptical plate layers and returns the top frame. Profile entries (width,depth,number_of_plates) in order along local up. Odd diameters center on stud 0, even on -0.5. For a rounded body or skull use [(4,4,2),(6,6,4),(4,4,2)]. Reserve wells for mounts with recesses=[(x,z,first_layer,stop_exclusive)] e.g. [(0,0,0,3)]. Uses 3024 3023 3623 3710 3666. Set bricks=True to pack thick sections with 3001 and 3004 instead of repeated plates. Keep the first two cross-laminated layers unless already on a solid studded backing (backed=True). Attach shells to the final exposed studs.
F,B,T=core(x,y,z,rows,color,f=world,width=4) creates a connected 3D spine with opposed side studs. Prefer for a body with two skins. Bottom covers x..x+width-1 and z..z+1 in parent. Width 4 uses 11211 and 3020, width 2 uses 11211 and 3022. F faces camera, B faces away. Both have side studs at local x=0..width-1, y=0, z=0,2,...,2*(rows-1), local +z UP. B reverses x. T is the top frame at (x,y+5*rows,z). Use shaped two-layer sheets at y=0 on both banks with spine_width equal to core width. This seats inner strips directly on even stud rows and bridges them vertically. Omit vertical=True. Keep each half-row 1,2,3,4 or 6 studs long. Attach angled sections to studs on these skins. Allow clearance for turns. Always start from a connected base.
D=podium(0) makes a curved black display base centered at world 0,0,0 with a 20x20 stud top, five plates high. Requires 3001 44728 3022 3068b 3039 93606 3024 3023 3623 3710 3666. D is the top stud grid at (.5,5,.5). Build the whole model in D starting y=0. Use integer x,z from -10..9 where a,b=sorted((abs(x+.5),abs(z+.5))) and a<6 or (a<8 and b<9).
Example: put('87087',0,0,7,1) side stud faces camera. Its face frame is
F=frame(0,8.75,0.5,pitch=90) # base+1.75 plates, z−.5. Also works on 11211 (two studs at x±.5).
put('3024',0,0,0,0,f=F) # local x right, local z UP studs, local y OUT toward camera plates.
Repeat side studs spaced 5 plates vertically for 2 studs pitch. Sideways panels are ideal for sculpting.
A=frame(x=2,z=3,y=1,yaw=22,parent=F) rotates a subassembly on F's stud (2,3) after one plate.
Use round 1x1 plate pivots on otherwise CLEAR planes (no neighboring exposed studs in the way).
For dual anchors yaw=degrees(2*atan(1/4)) rotates local (4,1) to parent (4,-1).
For LDraw experts place_ldu(pid,color,(X,Y,Z),matrix=None) uses raw LDU, Y DOWN, 20/stud 8/plate.
sheet(cells,color,y,f=world,layers=2,vertical=False,tile=False) uses 1 to 24 layers to fill a connected mask of
(x,z) INTEGER STUD CENTERS in frame f with cross-laminated plates. y=bottom. Use 2+ layers.
Example sheet([(x,z) for x in range(-9,10) for z in range(-8,9) if (x/9)**2+(z/8)**2<=1],0,0,layers=5)
builds a rounded interlocked display floor with top at y=5, integer studs. tile=True tiles last layer.
Use sheet also in sideways frames for load-bearing shaped panels. Keep stud grid phase consistent!
F=spine(x,y,z,color,rows,f=world) places a vertical stack at studs (x,z) and (x+1,z), height
5*rows plates above y. Returns its side frame with studs at local x=0,1 z=0,2,...,2*rows-2.
Use sheet with vertical=True on F at y=0 to anchor upright sculptural skins, spars and supports.
A=pivot(x,y,z,yaw,color,f=world,lift=1) places a stack of 1 to 12 round plates on a stud at that
position and returns the rotated top frame. Build a beam on A with a clutch at local (0,0,0),
e.g. put('3460',color,3.5,0,0,f=A) runs 8 studs along local +x. Stagger lift to avoid collisions.
vane(length,color,f=world,edge=None,side=1) builds a smooth tapered double-wedge with a curved
root, contrasting edge stripe and pointed tip. Runs along +X from x=0 to length-1, studs at z=0 and
z=side (side=1 or -1), height six plates. Length 6,8,10,12. Prefer for feathers, fins, thin petals,
rotor blades. Example vane(10,272,pivot(x,y,z,angle,272,f=F,lift=2),379). Allow six plates
between overlapping layers, and keep risers clear of neighboring blades. Use varied angles and
tighter overlap at roots. Clad the exposed support studs with smooth tiles and curved slopes.
blade(length,color,f=world,edge=379,side=1,hooked=False) for broad tapered shells with a curved claw under the tip. Length 10 or 12, extends along +x, three rows toward side ±1, pivot lift >=3. Use hooked=True for a swept 40379 tail under the shell when the photo shows long curved tips. Leave room below and behind the hook.
plume(length,color,f=world,edge=71,side=1,curved=False) wider sculpted vane with three stud rows z=0,side,
2*side. Use only lengths 6,8,10,12 (including after arithmetic). Extends one plate below its mount beyond x=1. Use for dense natural fans. On a sideways
panel, fan outward from the outermost column of studs, two studs between roots, alternating
between outer column at lift=2 and one stud inboard at lift=9. Use side=-1 for rightward,
side=1 for leftward fans (accent below). Shorten successive blades to match the visible tips. Use curved=True to mount a projecting
11089 curved bar on a hollow stud instead of the straight rim. Allow 2 extra studs of length.
fairing(x,y,z,color,f=world,wide=False) smooth tapered shell of #50956 and #50955. Place on a
sheet at y. Center x BETWEEN studs, broad end at z, tip at z-9. Width 6, height 4 plates.
Mount on x±0.5 at z-2 through z-5. wide=True gives 8 studs across and requires a full sheet
beneath. Useful for streamlined bodies and long curved panels.
sweep(x,y,z,color,f=world) smooth S-shaped support with two 7324 elbows and a hinge.
Mount on one upright stud. The terminal stud rises about 25 plates, 2.5 studs to the left,
tilted 21 degrees toward the right. Returns its local frame. Use for curving thin stalks.
bank(x,y,z,angle,color,f=world) twin hinges for a heavy tilted object. Support on FOUR studs at
x,z±.5 and z±1.5 at height y. Return moving frame with the same axes as f, tilted so +X
rises for angle=21. Its mounting studs are x=0,z=±.5,±1.5. Use 21,-21,45 or -45. Clearance
example: put('3710',0,0,0,.5,90); put('3710',0,0,1,.5,90); B=bank(0,2,.5,21,0)
sheet([(x,z) for x in range(-3,3) for z in range(-2,2)],0,0,frame(z=.5,parent=B)).
Use on turned heads, roofs and raised decks. Build every detail relative to B.
bend(x,y,z,rise,reach,color,f=world) makes an S-curved narrow rod. Starts on one stud, rise
vertical round bricks, hinge, reach round bricks leaning left 23 degrees, second hinge then
one brick leaning right 22 degrees. Returns top stud frame. Example T=bend(x,y,z,8,4,330);
put('4032a',70,-.5,0,.5,f=T) starts a wider cylinder. Add 3941 cylinders, 30367 dome, 59900 tip.
deck=dais(rx,rz,color,f=world) makes a smooth rounded rectangular 5-plate display base from
-rx..rx and -rz..rz with real quarter-circle corners. rx,rz integers 6..18. Returns list of (x,z)
local stud centers at y=5. For f=frame(x=0.5,z=0.5) iterate for cx,cz in deck then x,z=cx+0.5,cz+0.5 before world-space tests and placement. Leave mounting studs free when tiling deck.
H=tilt(x,y,z,angle,color,f=world) puts a 3937/3938 hinge on studs x±0.5,z at y, returning the
moving top frame with studs x=±0.5,z=0. Use -23 or -45. Pitch -23 lowers the +Z end. To achieve an upturned
profile pointing right, use bank with positive angle. For clearance, elevate
the hinge well above the surrounding surface on a narrow neck. Put two hinges in parallel for strength.
All joins must be measured by BrickBuilder. No glue, fake links, floating or intersecting parts,
no tile-to-plate bonds, no studs pressing into a tilted surface. Use layers of overlapping plates to
bridge seams. Plan support first, skins last. Remember curved slopes often clutch at only ONE end.
"""

QUALITY = """
Recreate the photographed official LEGO build as precisely as possible. Match its pose, scale,
individual contours, gaps, colors, distinctive parts, sculpted surfaces and fine details even on
peripheral subjects. Invent the hidden engineering. It must look beautiful in 3D, not a pixel mosaic.
Build turned or tilted features in their own moving frames. Sketch their orientation mentally
before placing any of their parts. If a sloping profile is one of the main landmarks, rotate
the entire volume on bank(), including its markings. Do not fake a sloping posture with an
upright block and just one angled accessory. For thin projecting spikes use the 61406p05
tooth. Put it with put('61406p05',0,3.5,0,.5,-90,f=A) on studs (0,0),(0,1) in frame A.
If you see a curved claw or barb under a fan use plume(...,curved=True). Include the complete
root of each fan, covering its support studs and filling the spaces between pivots with
slopes or tiles. Avoid identical repeated angles where the reference varies.
Use richly varied real pieces. Preserve fan angles using separate rotated assemblies where needed.
Aim at official piece density (hundreds of placements for a large display model, up to 3000).
Write bespoke parametric functions and repeated sections. Include every section in this script.
Engineer a connected skeleton before cladding. Use sheet for large shapes and dais for rounded display bases. Prefer the bank, bend and plume tools over straight stacks and rectangular bars wherever a contour turns or tapers.
Anchor branches with spine + sheet(vertical=True) + pivot. In a sideways sheet carve the exact
stepped silhouette and taper with real curved slopes, tiles and wedge plates. Use multiple depth
planes and tapering layers for volume. Important: for a swept spoke or feather, choose an integer
stud mount perpendicular to its sweep, place pivot and build from that stud outward. For a row
of fanning elements, space roots 2+ studs apart and stagger depth to avoid clashes. Don't use
off-grid x or z except aligned half studs on even widths or inside a pivoted frame. Use sweep on top of a column of round bricks when a smooth S curve is visible, bend for angular stems. Use fairing for smooth shields and streamlined panels, particularly the broad curved rear surfaces of animals. Wrap prominent eyes in a contrasting patch and keep the high side of each curved slope toward the center of a rounded surface. No loose details or arbitrary tilt. Use just one
coherent coordinate scheme anchored to integer studs. Verify yaw 0 dimensions: 3001 = 4x2,
3020 = 4x2, 3004/3023 = 2x1. Plate seams must be crossed.
Use the image as ground truth. The attached study contains uncertain guesses. Prefer measured
part data and what you see. Start coding directly. Keep script compact (under 5500 tokens). The workshop can fix mistakes after rendering.
"""


def predictions(study):
    guesses = re.findall(r"#([0-9]{2,7}(?:[a-z][0-9]{0,4})?)\b", study)
    return list(dict.fromkeys(guesses))[:70]


def contract_for(context):
    if "Supplied parts list (" not in context:
        return QUALITY + CONTRACT
    return (
        """
Recreate the pictured object as a beautiful dimensional sculpture, using only the IDs in the supplied list. Flexible quantities and colors. No set models. Write one complete compact script under 4800 tokens. Capture every major feature and angle. Use the available molded shells and distinctive parts in their photo locations. Build a connected skeleton before cladding. Translate the spatial plan into local frames before placing decoration. Preserve the planned side depth at the widest section with varying cross-sections, closing both flanks and tapering toward the neck. Aim the entire skull and both jaws in one shared facing frame. For each wing use its own shoulder and swept plane. Overlap the outlines of neighboring feathers from the reference view while staggering their depths to keep physical clearance. Keep the two wings independently adjustable. Use listed shapes for the visible surfaces and cover structural gaps.
"""
        + CONTRACT.split("Example: put(")[0]
        + """
Use frame, put, place_ldu, part, module, core, loft, swivel, podium and the following helpers. Use helpers only if all their parts appear in the list. No other helpers.
For yaw 180 use yaw=180,pitch=-90 on the rear (+Z) side. For 87087 or 11211 at x,y,z yaw 0, side studs face camera at F=frame(x,y+1.75,z-.5,pitch=90), x local=0 or ±.5, z=0. Local y is out, z is UP. Repeat side stud rows every 5 plates. Build the shaped outer skin on F.
sheet(cells,color,y,f=world,layers=2,vertical=False,short=True) makes a laminated mask of integer (x,z) stud centers using 3024 3023 3623 3710 3666. ALWAYS pass short=True. Do NOT pass tile=True. Alternate seams. For a round display use podium when supported or a 3-5 layer round sheet. Use sheets as inner shoulder mounts.
A=pivot(x,y,z,yaw,color,f=F,lift=3,pid="85861") stacks 1..12 round 85861 plates on a stud in F, returning a rotated mounting frame at the top. ALWAYS pass pid="85861". Positive yaw sends +X toward -Z. This rotates only in-plane. Prefer swivel for forward-facing heads and swept appendages. Build a sculpted 3D volume relative to A with the bottom plate clutching its origin. Use turned assemblies and layered markings in this plane. No hinge parts unless listed.
frond(length,color,f=A,edge=379,side=-1) forms a sweeping tapered fan blade along local +X. Length 6,8,10,12. Two stud rows z=0 and side. Includes curved #3565 palm leaf extending below distal underside by 3 plates. Uses 3023 3710 3666 15068 61678 11477 3565. Use separate swivel frames for depth and stagger root lifts for clearance. Rightward fans use side=-1, leftward side=1. Shorten towards bottom.
tapered_tip(color,f=A,edge=379,side=-1) uses 3020 15068 61678 85970 3565 for a long pointed outer blade on a 2x4 root. Same side and axes as frond.
For 61406p05 on a pivot use put("61406p05",0,3.5,0,.5,-90,f=A) on the pivot stud at 0,0. Use two separate pivot angles for an open jaw.
T=curved_stem(x,y,z,links,color,yaw=0,f=world,tip=False) stacks 1..12 x 62462 pin joiners (5 plates each) on ONE exposed stud using 2780 pins and a 40378 curved segment. With tip=True finishes in a 40379 S-curve, returning None. Otherwise returns a tilted single stud on 78258 + 85861, about 18 plates above the joiners. Use yaw in multiples of 22.5 degrees. 180 bends away from viewer and 202.5 bends away and right. Leave about 8 studs of depth clearance. Attach a 2x2 round plate centered at (0,0,0) in T to carry a cylinder. Use only when all required parts appear.
T=offset_post(x,y,z,rise,lean,color,f=world) stacks rise 85861 round plates, adds a 10-stud angled beam leaning right for lean=14 degrees and returns a tilted upward stud. Uses 85861 87087 3666 3710 3023 63864. Allow 3 studs clear in front. For tilted cylinders put('4032',70,-.5,0,-.5,f=T), then three 3941 centered the same way at heights 1,4,7, then 553 at 10. To add a fine tip q=frame(-.5,15.5,-.5,parent=T); place_ldu('78258',70,q[0],q[1]).
Stack round 85861 plates or 3941 cylinders where appropriate. 4032 plate and 553 dome fit 3941. Use an offset plate transition on a single stud. Skip unsupported connections. Never use 4073 or 3062b unless listed. Match grid, avoid clashes and tie layers. Hidden pieces must also be listed. No helper may introduce another ID.
"""
    )


def catalog(study):
    kit = build_kit({"ldraw_dir": str(LIB), "open_palette": True})
    ids = predictions(study)
    rows = []
    for pid in ids:
        path = LIB / "parts" / (pid + ".dat")
        if not path.is_file():
            rows.append(pid + " unavailable")
            continue
        with path.open(errors="replace") as source:
            title = source.readline()[2:].strip()
        info = kit.part(pid)
        rows.append(f"{pid} {title} {info.w}x{info.d}x{info.h}")
    found = {} if "Supplied parts list (" in study else searches(study)
    if found:
        rows.append(
            "Possible parts by footprint and stud pattern, independent of subject. Verify orientation and visible contours against photo before use."
        )
        rows.extend(found.values())
    return "\n".join(rows)


def design(run, photos, study, cap):
    prompt = (
        contract_for(study)
        + "\nStudy:\n"
        + study
        + landmarks.describe(photos)
        + "\nMeasured W x D x H at yaw 0:\n"
        + catalog(study)
    )
    return ask(run, "design", prompt, photos, cap, model="sonnet", tokens=22500)
