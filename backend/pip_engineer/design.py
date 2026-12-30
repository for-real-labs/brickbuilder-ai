"""Design contract for the photo-guided Python engineer."""

import re

from pip_agent.sandbox import build_kit
from pip_premium_chatgpt.engine.paths import LIB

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
sheet(cells,color,y,f=world,layers=2,vertical=False,tile=False) fills any connected mask of
(x,z) INTEGER STUD CENTERS in frame f with cross-laminated plates. y=bottom. Use 2+ layers.
Example sheet([(x,z) for x in range(-9,10) for z in range(-8,9) if (x/9)**2+(z/8)**2<=1],0,0,layers=5)
builds a rounded interlocked display floor with top at y=5, integer studs. tile=True tiles last layer.
Use sheet also in sideways frames for load-bearing shaped panels. Keep stud grid phase consistent!
F=spine(x,y,z,color,rows,f=world) places a vertical stack at studs (x,z) and (x+1,z), height
5*rows plates above y. Returns its side frame with studs at local x=0,1 z=0,2,...,2*rows-2.
Use sheet with vertical=True on F at y=0 to anchor upright sculptural skins, spars and supports.
A=pivot(x,y,z,yaw,color,f=world,lift=1) places a stack of lift round plates on a stud at that
position and returns the rotated top frame. Build a beam on A with a clutch at local (0,0,0),
e.g. put('3460',color,3.5,0,0,f=A) runs 8 studs along local +x. Stagger lift to avoid collisions.
All joins must be measured by BrickBuilder. No glue, fake links, floating or intersecting parts,
no tile-to-plate bonds, no studs pressing into a tilted surface. Use layers of overlapping plates to
bridge seams. Plan support first, skins last. Remember curved slopes often clutch at only ONE end.
"""

QUALITY = """
Recreate the photographed official LEGO build as precisely as possible. Match its pose, scale,
individual contours, gaps, colors, distinctive parts, sculpted surfaces and fine details even on
peripheral subjects. Invent the hidden engineering. It must look beautiful in 3D, not a pixel mosaic.
Use richly varied real pieces. Preserve fan angles using separate rotated assemblies where needed.
Aim at official piece density (hundreds of placements for a large display model, up to 3000).
Write bespoke parametric functions and repeated sections. Include every section in this script.
Engineer a connected skeleton before cladding. Use sheet for large shapes and rounded bases.
Anchor branches with spine + sheet(vertical=True) + pivot. In a sideways sheet carve the exact
stepped silhouette and taper with real curved slopes, tiles and wedge plates. Use multiple depth
planes and tapering layers for volume. Important: for a swept spoke or feather, choose an integer
stud mount perpendicular to its sweep, place pivot and build from that stud outward. For a row
of fanning elements, space roots 2+ studs apart and stagger depth to avoid clashes. Don't use
off-grid x or z except aligned half studs on even widths or inside a pivoted frame. Use continuous
upright stacked round bricks for long stems. No loose details or arbitrary tilt. Use just one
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
