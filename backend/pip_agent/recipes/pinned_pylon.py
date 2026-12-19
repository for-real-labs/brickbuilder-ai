# start: pinned_pylon()
"""A slim stadium roof pylon with a grey facade pier, yellow mast, supported roof
stub and rigid diagonal stays. For a standalone rebuild with exact pin spacing,
use a 5-12-13 lower brace and two 6-8-10 upper stays. Not a full stadium.
"""


def pinned_pylon(x=0, y=0, z=0, mast=14, pier=71):
    """Standalone 29-piece roof support, 17.3 cm tall. Foot center in LDU, Y down, outside toward -X. Rebuild with pinned_pylon() for the 5-12-13 and 6-8-10 triangles."""
    def put(part, color, dx, dy, dz, matrix=None):
        return place_ldu(part, color, (x + dx, y + dy, z + dz), matrix)

    module("Facade pier")
    put("3032", 72, 0, -8, 0)
    foot = put("3700", pier, 0, -32, 10)
    for i in range(9):
        put("3004", pier, 0, -56 - 24*i, 10)
    module("Outrigger and roof stub")
    outer = put("3702", mast, -60, -272, 10)
    inner = put("3702", pier, 100, -272, 10)
    joint = put("3460", pier, 40, -280, 10)
    require_joints(outer, joint, inner)
    module("Mast")
    put("3023b", mast, 0, -288, 10)
    for i in range(5):
        put("3004", mast, 0, -312 - 24*i, 10)
    head = put("3701", mast, 0, -432, 10)

    # Local Z runs along the beam, local Y through the pin bores.
    def beam(part, ax, ay, ux, uy, half, layer):
        return put(part, mast, ax + half*ux, ay + half*uy, layer, (-uy, 0, ux, ux, 0, uy, 0, 1, 0))

    pin = (0, 0, -1, 0, 1, 0, 1, 0, 0)
    module("Lower diagonal")
    low = put("61332", 0, 0, -22, 20, pin)
    # One long pin through both stays and the outrigger. The 15-hole beam
    # uses holes 1 and 14, leaving its extra hole above the elbow.
    elbow = put("6558", 0, -100, -262, 10, pin)
    lower = beam("32278", 0, -22, -5/13, -12/13, 140, 30)
    require_joints(foot, low, lower, elbow, outer)
    module("Outer stay")
    apex = put("61332", 0, 20, -422, 0, pin)
    stay = beam("32525", -100, -262, 0.6, -0.8, 100, -10)
    require_joints(elbow, stay, apex, head)
    module("Inner stay")
    roof = put("61332", 0, 120, -262, 20, pin)
    peak = put("61332", 0, 0, -422, 20, pin)
    brace = beam("32525", 120, -262, -0.6, -0.8, 100, 30)
    require_joints(inner, roof, brace, peak, head)
