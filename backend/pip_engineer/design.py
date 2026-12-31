"""Design contract for the photo-guided Python engineer."""

import re

from pip_agent.sandbox import build_kit
from pip_premium_chatgpt.engine.paths import LIB

from .footprint import searches
from .vision import ask

CONTRACT = """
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
    guesses = re.findall(r"#([0-9]{2,7}[a-z]?)\b", study)
    return list(dict.fromkeys(guesses))[:70]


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
    found = searches(study)
    if found:
        rows.append(
            "Possible parts by footprint and stud pattern, independent of subject. Verify orientation and visible contours against photo before use."
        )
        rows.extend(found.values())
    return "\n".join(rows)


def design(run, photos, study, cap):
    prompt = (
        QUALITY
        + CONTRACT
        + "\nStudy:\n"
        + study
        + "\nMeasured W x D x H at yaw 0:\n"
        + catalog(study)
    )
    return ask(run, "design", prompt, photos, cap, model="sonnet", tokens=22500)
