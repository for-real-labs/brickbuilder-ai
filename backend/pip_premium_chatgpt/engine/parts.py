"""Certified orthogonal System elements and two kinds of rigid modules.

Every body envelope and every top stud comes from official geometry. Underside
clutch, which LDraw doesn't type, is registered for a small checked vocabulary.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .brickwith import COMPONENTS, MODULES, RIM_COMPAT
from .catalog import db
from .ldraw import IDENTITY, Instance, geometry, palette

RECT = {
    "plate": [
        "3024",
        "3023b",
        "3623",
        "3710",
        "78329",
        "3666",
        "3460",
        "4477",
        "60479",
        "3022",
        "3021",
        "3020",
        "3795",
        "3034",
        "3832",
        "2445",
        "3031",
        "3032",
        "3035",
        "3030",
        "3958",
        "3036",
        "3033",
        "41539",
        "3027",
        "3028",
        "3029",
        "92438",
    ],
    "brick": [
        "3005",
        "3004",
        "3622",
        "3010",
        "3009",
        "3008",
        "3003",
        "3002",
        "3001",
        "2456",
        "3007",
        "3006",
        "6111",
        "6112",
    ],
    "tile": ["3070b", "3069b", "63864", "2431", "6636", "4162", "3068b", "26603", "87079", "69729"],
}
NAMED = dict(
    # Structural ties in a joint must remain one part, even in a fallback finish.
    tie2="3023b",
    tie4="3710",
    tieBlock="3003",
    studPost="32952",
    ponyEmblem="63864",
    ponyRoundel="98138",
    nyPlate="87079",
    crest911="42918",
    turboBadge="15068",
    rocker="13547",
    trimBack="35459",
    sideGlass="87552",
    steering="3829c01",
    steeringRim="2819",
    ovalTile="1126",
    halfRoundTile="1748",
    handle="48336",
    curveWall4="48092",
    curveWall3="5152",
    arcTile="27507",
    raisedArch="16577",
    mudguard="35789",
    inverted45="3660",
    undercurve1="24201",
    cornerWall="85080",
    cornerPlate="79491",
    windscreen="6267",
    glazing="65735",
    round="4073",
    post="3062b",
    flower="24866",
    bar="35480",
    disk="4032a",
    drum="3941",
    dot="98138",
    coin="14769",
    grille="2412b",
    quarter="25269",
    cheese="54200",
    cheese2="85984",
    curve="11477",
    curve2="15068",
    undercurve="32803",
    fairingRight="41749",
    fairingLeft="41750",
    quadrant="5852",
    archCap="7126",
    bow="50950",
    bonnet="93606",
    slope="3040b",
    slope2="3039",
    slope3="3038",
    slope4="3037",
    ramp="4286",
    ramp2="3298",
    ramp4="30363",
    log="30136",
    masonry="98283",
)
NAMED.update(
    cone="59900",
    dome="30367c",
    taper="98100",
    tooth="49668",
    leaf="2423",
    fence="15332",
    window="60592",
    wideMasonry="15533",
    arch="3659",
    arch2="6182",
    scoop="37352",
    ridge="93273",
    steep="28192",
    inverse="4287",
    inverse2="3747b",
    ingot="99563",
    platter="60474",
)
NAMED.update(
    arc4="61678",
    sweep="42918",
    bow2="24309",
    hump="78522",
    hood="88930",
    airfoil="44126",
    fin="42022",
    roll="3573",
    lily="4728",
    frond="2417",
    wedgeA="41769",
    wedgeB="41770",
    wedgeC="43722",
    wedgeD="43723",
    wedgeBrickA="41767",
    wedgeBrickB="41768",
    keel="43712",
    point="66956",
    domeEdge="5907",
    domeCorner="5906",
    cornerCap="7126",
    bevelLeft="80177",
    bevelRight="80178",
    rim="27925",
    outerRim="79393",
    round3="30357",
    round6="6003",
    halfLog="6192b",
    jumper="18674",
    offset="15573",
    palm="6148",
    blade="3565",
    trefoil="32607",
    bamboo="30176",
    canopy="6255",
    petals="35473",
    pad="77850",
    toes="27261",
    stem="15279",
    wingLeft="47397",
    wingRight="47398",
    roundEnd="18980",
    shell="76797",
    shield="22385",
    socket="14418",
)
# Ball and socket centres relative to the LDraw origins.
BALLS = {"14417": (0, 4, -20), "22890": (30, 4, 0)}
SOCKET_CENTER = (30, 4, 0)
EYE_TILES = {"14769", "14769p01", "14769p0d", "18674", "98138", "98138p0b", "98138pz0"}
PLANTS = {"32607": 1, "6148": 1, "3565": 1, "30176": 3, "35473": 2, "6255": 2}
BRACKETS = {"99207", "44728", "99781", "73825", "36841"}
SIDE = {"4070", "87087", "11211", "32952", "47905"} | BRACKETS
TIRES = {"18977", "15413", "41897"}
# Same 20 x 30 rim envelope and through axle socket at z=-20..0.
RIMS_BY_SIZE = {48: ("56145",), 56: ("56908",)}
ROAD_RIMS = frozenset(r for rims in RIMS_BY_SIZE.values() for r in rims)
ROLLING = TIRES | ROAD_RIMS | {"3749", "18976", "24308a", "87083", "15462", "32073", "32123"}
WHEEL_ARCHES = {"27507", "76795", "16577", "3660", "35789", "80015"}
HINGES = {"60471", "44567b"}
TILTS = {"3937", "3938"}
# The hinge brick has a common transverse pin 10 LDU below the top plane.
TILT_AXIS = np.array([0, 10, 0])
TILT_ANGLES = (12, 15, 30, 35, 40, 42, 44, 45, 48, 50, 55, 60, 65, 68, 70, 72, 73, 76)


def tilt_rotation(degrees):
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


TILT_ROTATIONS = {s * t: tilt_rotation(s * t) for t in TILT_ANGLES for s in (-1, 1)}
# Two horizontal hinge axes. Keep the original windshield orientations separate.
ROOF_ANGLES = (
    18,
    22,
    25,
    27,
    29,
    30,
    32,
    35,
    38,
    40,
    42,
    45,
    48,
    50,
    52,
    55,
    58,
    60,
    62,
    65,
    68,
    70,
)


# A 48336 handle and 60470a twin clips use a 3.18 mm bar two LDU
# below the plate top. Both end connectors lie along the X axis.
CLIP_AXIS = np.array([0, 2, -20])
CLIP_ROTATIONS = {
    k: tilt_rotation(k) for k in (-10, -9, -8, -7, -6, -5, -4, 0, 30, 40, 45, 50, 51, 55, 60)
}


def clipped_leaf(handle, degrees):
    pitch = CLIP_ROTATIONS[degrees]
    pivot = handle.xyz + handle.matrix @ CLIP_AXIS
    return Instance(
        "60470a", match("60470a", handle.color), pivot - pitch @ CLIP_AXIS, pitch, handle.section
    )


def pivot_lid(base, degrees):
    rot = TILT_ROTATIONS[degrees]
    return Instance(
        "3938", match("3938", base.color), base.xyz + TILT_AXIS - rot @ TILT_AXIS, rot, base.section
    )


FAIRINGS = {"41749": -1, "41750": 1}
# Both click hinge primitives put the common axle two LDU below the top
# plane and ten beyond the back edge. LDraw's clh4.dat indexes the fingers
# in 22.5 degree steps. Only the two downward poses used here are registered.
HINGE_AXIS = np.array([0, 2, -20])
S45 = 2**-0.5
PITCH = np.array([[1, 0, 0], [0, S45, -S45], [0, S45, S45]])
S22, C22 = np.sin(np.pi / 8), np.cos(np.pi / 8)
HINGE_PITCHES = {
    22.5: np.array([[1, 0, 0], [0, C22, -S22], [0, S22, C22]]),
    45: PITCH,
}


def locking_leaf(fixed, degrees=45):
    matrix = HINGE_PITCHES[degrees] @ np.diag([-1, 1, -1])
    origin = fixed.xyz + HINGE_AXIS - matrix @ HINGE_AXIS
    return Instance("44567b", match("44567b", fixed.color), origin, matrix, fixed.section)


LAYOUT = (
    set().union(*RECT.values())
    | set(NAMED.values())
    | SIDE
    | HINGES
    | TILTS
    | {"60594", "60607", "35787"}
    | set(BALLS)
    | ROLLING
    | WHEEL_ARCHES
    | {"6081", "43898", "60470a", "34103"}
    | EYE_TILES
    | {"87747"}
    | {"3700", "11833", "60474", "4740", "27925", "3679", "3680"}
)
# Layout envelopes are expanded into the actual stocked elements before analysis.
APPROVED = ((LAYOUT - MODULES.keys()) | COMPONENTS) & db("available").keys()
DIRS = {"F": (0, 0, 1), "R": (1, 0, 0), "B": (0, 0, -1), "L": (-1, 0, 0)}
COLOR_CODES = set(
    map(
        int,
        [
            "0",
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "9",
            "10",
            "11",
            "12",
            "13",
            "14",
            "15",
            "19",
            "22",
            "25",
            "26",
            "27",
            "28",
            "30",
            "33",
            "34",
            "36",
            "40",
            "43",
            "46",
            "47",
            "68",
            "70",
            "71",
            "72",
            "73",
            "74",
            "78",
            "80",
            "85",
            "92",
            "134",
            "151",
            "179",
            "191",
            "212",
            "226",
            "272",
            "288",
            "297",
            "308",
            "320",
            "321",
            "322",
            "323",
            "330",
            "335",
            "378",
            "379",
            "462",
            "484",
            "503",
        ],
    )
)
# LDraw underside steps in plates, starting at local -Z. The socket above
# a recess can accept the stud on a second, higher mounting plane.
RECESSES = {
    "80177": (0, 0, 2),
    "80178": (0, 0, 2),
    "66956": (0, 1),
    "42918": (0, 0, 0, 0, 0, 0, 1, 2),
    "93606": (0, 0, 1, 2),
    "61678": (0, 0, 1, 2),
    "29119": (0, 1),
    "29120": (0, 1),
    "11477": (0, 1),
    "15068": (0, 1),
    "3573": (0, 0, 0, 3),
    "5907": (0, 3),
    "93273": (0, 1, 1, 0),
    "24309": (0, 0, 1),
    "50950": (0, 0, 1),
}
# Bottom rows with clearance for adjacent studs, but no clutch. Index from -Z.
CLEAR_ROWS = {
    "22385": (0,),
    "66956": (0,),
    "42918": (6, 7),
    "24309": (2,),
    "3573": (3,),
    "78522": (2, 3),
    "50950": (2,),
    "93273": (1, 2),
    "28192": (1,),
    "4287": (0, 1),
    "3747b": (0, 1),
    "5907": (1,),
}




# Additional verified finishes outside the default generation palette.
# The current supplier inventory and LDraw palette must still agree.
EXTRA_FINISHES = {
    "22483": {84},
    "37762": {84},
    "93552": {84},
    "5520": {84},
    "3023b": {29},
    "11609": {29},
    "4032a": {18},
}


@lru_cache(maxsize=256)
def colors(part):
    allowed = COLOR_CODES | EXTRA_FINISHES.get(part, set())
    return {int(c) for c in db("available").get(part, {})} & allowed & palette().keys()


def layout_colors(part):
    """Available finishes for a design footprint, before expanding its components."""
    if part == "11477":
        return colors("29119") & colors("29120")
    return colors(MODULES.get(part, part))


@lru_cache(maxsize=512)
def rgb(c):
    v = palette()[c][1]
    return np.array([(v >> k) & 255 for k in (16, 8, 0)], float)


@lru_cache(maxsize=8192)
def match(part, c):
    options = layout_colors(part)
    if not options:
        raise ValueError(f"No colors for {part}")
    if c in options:
        return c
    if c not in palette():
        raise ValueError(f"Unknown color {c}")
    # Dark grey is unavailable on several road rims. A nearest RGB match
    # could produce a bright metallic (or a green hub) on a dark wheel.
    if part in ROAD_RIMS and c == 72 and 0 in options:
        return 0
    preferred = {
        297: [191, 484, 19, 14],
        134: [484, 70, 25],
        80: [179, 71, 72],
        179: [80, 71, 72],
        47: [43, 40, 15],
        43: [47, 40, 9],
        40: [33, 47, 72],
        308: [70, 0],
        6: [70, 308],
        330: [288, 378, 2],
    }.get(c, [])
    for n in preferred:
        if n in options:
            return n

    def dist(a):
        v = rgb(a) - rgb(c)
        return float(v @ v) + (palette()[a][2] != palette()[c][2]) * 30000 + (
            palette()[a][3] != palette()[c][3]
        ) * 1500, a

    return min(options, key=dist)


@lru_cache(maxsize=4)
def rotation(direction):
    """Local low end -Z to the given outward direction."""
    a, _, b = DIRS[direction]
    return np.array([[-b, 0, -a], [0, 1, 0], [a, 0, -b]], float)


ROOF_ROTATIONS = {
    (hand, deg): rotation(hand) @ tilt_rotation(deg) for hand in ("L", "R") for deg in ROOF_ANGLES
}


def roof_lid(base, hand, degrees):
    rot = ROOF_ROTATIONS[hand, degrees]
    return Instance(
        "3938", match("3938", base.color), base.xyz + TILT_AXIS - rot @ TILT_AXIS, rot, base.section
    )


def lattice_panes(frame, tint):
    # Local transforms of the two closed inserts in OMR 5770, Building.ldr,
    # Takeshi Takahashi, CC BY 2.0, https://library.ldraw.org/omr/sets/1401
    return [
        Instance(
            "60607",
            match("60607", tint),
            frame.xyz + frame.matrix @ [shift, 4, 4],
            frame.matrix @ rotation(hand),
            frame.section,
        )
        for shift, hand in ((32, "L"), (-32, "R"))
    ]


@dataclass
class Profile:
    low: np.ndarray
    high: np.ndarray
    sockets: np.ndarray
    studs: np.ndarray
    width: int
    depth: int
    height: int


@lru_cache(maxsize=256)
def profile(part):
    if part not in APPROVED and part not in MODULES:
        from . import backfill, mechanical

        if mechanical.has_profile(part):
            return mechanical.profile(part)
        if part in backfill.tested():
            return backfill.supported(part)
        raise ValueError("Unregistered " + part)
    g = geometry(part)
    low, high = g.low.astype(float), g.high.astype(float)
    if part in ("73825", "36841"):
        up = part == "73825"
        return Profile(
            np.array([-10, -32 if up else 0, -14]),
            np.array([10, 8 if up else 20, 10]),
            np.array([[0, 8, 0]]),
            g.studs,
            1,
            1,
            5 if up else 1,
        )
    if part in ("29119", "29120"):
        return Profile(
            np.array([-10, -16, -20]), high, np.array([[0, 0, -10], [0, -8, 10]]), g.studs, 1, 2, 2
        )
    if part == "67810":
        return Profile(
            low, high, np.array([[-20, 32, 0], [0, 32, -20], [0, 32, 0]]), g.studs, 2, 2, 4
        )
    if part == "35787":
        # The right-angle corner is the only full stud socket. The other
        # two corners of the 2x2 square sit directly on the diagonal.
        return Profile(low, high, np.array([[-10, 8, -10]]), g.studs, 2, 2, 1)
    if part == "60607":
        return Profile(low, high, np.empty((0, 3)), g.studs, 1, 2, 8)
    if part in BALLS or part == "14418":
        seats = np.array([[-10, 8, 0], [10, 8, 0]])
        return Profile(low, high, seats, g.studs, 2, 1, 1)
    if part == "15279":
        return Profile(low, high, np.array([[0, 0, 0]]), g.studs, 1, 1, 8)
    if part == "87747":
        # Only the portion outside the socket is exposed. The pin is checked separately.
        high[1] = 4
        return Profile(low, high, np.array([[0, 4, 0]]), g.studs, 1, 2, 6)
    if part == "99781":
        # One plate on top, one side-facing row hanging over its edge.
        return Profile(
            np.array([-20, 0, -14]),
            np.array([20, 20, 10]),
            np.array([[-10, 8, 0], [10, 8, 0]]),
            g.studs,
            2,
            1,
            1,
        )
    if part in BRACKETS:
        # The upright lip is half a plate thick, beyond the 1x2 foot.
        return Profile(
            np.array([-20.0, -32 if part == "99207" else 0, -14]),
            high,
            np.array([[-10, 8, 0], [10, 8, 0]]),
            g.studs,
            2,
            1,
            5,
        )
    if part in HINGES:
        return Profile(low, high, np.array([[-10, 8, 0], [10, 8, 0]]), g.studs, 2, 1, 1)
    if part == "60470a":
        return Profile(low, high, np.array([[-10, 8, 0], [10, 8, 0]]), g.studs, 2, 1, 1)
    if part == "48336":
        return Profile(
            np.array([-20, 0, -26]), high, np.array([[-10, 8, 0], [10, 8, 0]]), g.studs, 2, 1, 1
        )
    if part == "27261":
        # The claws drop a plate below the underside of the 1x2 mounting strip.
        low[1] = 0
        return Profile(low, high, np.array([[-10, 8, 0], [10, 8, 0]]), g.studs, 2, 1, 1)
    if part == "2819":
        # The back of the hub ends in an open stud tube (stud4a) from
        # y=19 to 24. Mount on one centered stud, with the cross bore free.
        return Profile(low, high, np.array([[0, 24, 0]]), g.studs, 2, 1, 3)
    if part == "3829c01":
        return Profile(g.low, g.high, np.array([[-10, 8, 0], [10, 8, 0]]), g.studs, 2, 1, 6)
    if part == "3937":
        return Profile(low, high, np.array([[-10, 24, 0], [10, 24, 0]]), g.studs, 2, 1, 3)
    if part == "3938":
        return Profile(np.array([-20, 0, -10]), high, np.empty((0, 3)), g.studs, 2, 1, 2)
    if part == "6267":
        return Profile(
            np.array([-120, 0, -20]),
            high,
            np.array([[x, 96, -10] for x in range(-110, 120, 20)]),
            g.studs,
            12,
            2,
            12,
        )
    if part == "35459":
        return Profile(np.array([-30, 0, -10]), high, np.empty((0, 3)), g.studs, 3, 1, 1)
    if part == "6081":
        sockets = np.array([[x, 32, z] for x in range(-30, 40, 20) for z in (-20, 0)])
        return Profile(low, high, sockets, g.studs, 4, 2, 4)
    if part == "43898":
        # The centre tube is recessed a plate behind the lip.
        return Profile(np.array([-30, 0, -30]), high, np.array([[0, 8, 0]]), g.studs, 3, 3, 2)
    if part in ("48092", "5152"):
        # The ends and (for the large corner) the middle sit above
        # matching seats in the rounded plate.
        k = 4 if part == "48092" else 3
        seats = np.array([[x, 24, z] for x, _, z in g.studs[:, :3]])
        return Profile(
            np.array([0, 0, -20 * k]), np.array([20 * k, 24, 0]), seats, g.studs, k, k, 3
        )
    if part == "35789":
        # Reserve the mounting brick, leaving the rounded apron over the tire.
        feet = np.array([[-10, 32, 10], [10, 32, 10]])
        return Profile(np.array([-40, 0, -30]), high, feet, g.studs, 2, 1, 4)
    if part == "3660":
        # All four studs point up. Only the rear row has clutch underneath.
        feet = np.array([[-10, 24, 0], [10, 24, 0]])
        return Profile(np.array([-20, 0, -30]), np.array([20, 24, 10]), feet, g.studs, 2, 2, 3)
    if part == "16577":
        # Only the two ends of the eight-stud arch have clutch underneath.
        feet = np.array([[-70, 48, 0], [70, 48, 0]])
        return Profile(np.array([-80, 0, -10]), np.array([80, 48, 10]), feet, g.studs, 8, 1, 6)
    if part == "80015":
        # The underside has paired sockets on the two straight tabs and
        # a fifth socket on the diagonal (6 LDU stud radius at 50, -50).
        sockets = [[a, 8, -b] for x in (-10, 10) for a, b in ((x, 70), (70, x))]
        sockets.append([50, 8, -50])
        return Profile(
            np.array([-20, 0, -80]), np.array([80, 8, 20]), np.array(sockets), g.studs, 5, 5, 1
        )
    if part in WHEEL_ARCHES:
        # Verified sockets at the ends of the quarter circles, not in
        # the wheel opening. 76795 has a two stud wide mounting strip.
        small = part == "27507"
        k, h = (4, 1) if small else (5, 3)
        pads = [(x, z) for x in (10, 30) for z in ((70,) if small else (70, 90))]
        sockets = [[a, 8 * h, -b] for x, z in pads for a, b in ((x, z), (z, x))]
        if small:
            # The centre stud of the matching 4x4 corner wall seats here.
            sockets.append([50, 8, -50])
        return Profile(low, high, np.array(sockets), g.studs, k, k, h)
    if part in ROLLING:
        return Profile(low, high, np.empty((0, 3)), np.empty((0, 6)), 0, 0, 0)
    if len(g.studs):
        low[1] = 0
    if part in PLANTS:
        # The stem is the address, even when the foliage overhangs a ledge.
        h = PLANTS[part]
        sites = np.array([[x, 8 * h, z] for x, _, z in g.studs[:, :3]])
        if part == "32607":
            low[1] = -4
        if part == "6255":
            low[1] = g.low[1]
        w, d = (1, 2) if part in ("6148", "3565") else (1, 1)
        return Profile(low, high, sites, g.studs, w, d, h)
    if part in FAIRINGS:
        # Only the raised 3x2 pad clutches. The sloping skirt extends
        # three plates below it and the tapered end has no clutch.
        sign = FAIRINGS[part]
        sockets = [[sign * x, 24, z] for x in (0, 20, 40) for z in (-10, 10)]
        return Profile(low, high, np.array(sockets), g.studs, 3, 8, 6)
    if part == "5852":
        return Profile(
            low, high, np.array([[-10, 0, 10], [10, 0, 10], [-10, 0, -10]]), g.studs, 2, 2, 2
        )
    if part == "13547":
        return Profile(np.array([-10, 0, -70]), high, np.empty((0, 3)), g.studs, 1, 4, 3)
    if part in ("32803", "24201"):
        # Inverted curved slope with stepped upper studs and no clutch below.
        return Profile(low, high, np.empty((0, 3)), g.studs, 2 if part == "32803" else 1, 2, 2)
    if part == "5906":
        return Profile(low, high, np.array([[-20, 40, 0], [0, 40, -20]]), g.studs, 2, 2, 5)
    if part in ("80177", "80178"):
        # Only the two sockets in the full-width rear row are needed.
        # The cutaway nose falls short of its nominal three-stud depth.
        return Profile(
            np.array([-20, 0, -30]), high, np.array([[-10, 8, 20], [10, 8, 20]]), g.studs, 2, 3, 3
        )
    if part in RECESSES:
        steps = RECESSES[part]
        w = round((high[0] - low[0]) / 20)
        sites = [
            [low[0] + 10 + 20 * x, high[1] - 8 * rise, low[2] + 10 + 20 * z]
            for x in range(w)
            for z, rise in enumerate(steps)
        ]
        return Profile(
            low, high, np.array(sites), g.studs, w, len(steps), round((high[1] - low[1]) / 8)
        )
    if part in ("6003", "30357"):
        k = 6 if part == "6003" else 3
        return Profile(
            low, high, np.array([[x, 8, z] for x, _, z in g.studs[:, :3]]), g.studs, k, k, 1
        )
    if part in ("47397", "47398", "18980"):
        sites = np.array([[x, 8, z] for x, _, z in g.studs[:, :3]])
        w, d = (6, 2) if part == "18980" else (3, 12)
        return Profile(low, high, sites, g.studs, w, d, 1)
    if part == "76797":
        sites = [[x, 24, z] for x in (0, 20, 40) for z in (0, -20, -40) if x - z <= 60]
        return Profile(low, high, np.array(sites), g.studs, 3, 3, 3)
    if part == "4728":
        # A 2-stud diameter molded flower on a single stud. Its center is the address.
        return Profile(low, high, np.array([[0, 24, 0]]), g.studs, 1, 1, 3)
    if part == "2417":
        low, high = np.array([-50.0, 0, -70]), np.array([50.0, 8, 50])
        sockets = np.array(
            [[x, 8, z] for x, z in ((0, 0), (0, -60), (-40, 0), (40, 0), (-40, 40), (40, 40))]
        )
        return Profile(low, high, sockets, g.studs, 5, 6, 1)
    if part in ("41769", "41770", "43722", "43723", "41767", "41768"):
        # Only the full-width rail on a tapered plate has assured clutch.
        sockets = np.array([[x, high[1], z] for x, _, z in g.studs[:, :3]])
        return Profile(low, high, sockets, g.studs, 2, len(g.studs), round(high[1] / 8))
    if part == "43712":
        sockets = [[x, 24, z] for x in (-10, 10) for z in range(-90, 20, 20)]
        sockets += [[x, 24, z] for x in (-30, 30) for z in (-10, 10)]
        return Profile(low, high, np.array(sockets), g.studs, 4, 6, 3)
    if part == "3679":
        return Profile(low, high, np.empty((0, 3)), g.studs, 2, 2, 1)
    if part == "2423":
        # Conservative 3x4 rectangle around two end sockets and six top studs.
        low, high = np.array([-30.0, 0, -70]), np.array([30.0, 8, 10])
        sockets = np.array([[0, 8, 0], [0, 8, -60]])
        return Profile(low, high, sockets, g.studs, 3, 4, 1)
    if part in ("85080", "79491"):
        return Profile(
            low,
            high,
            np.array([[x, high[1], z] for x, _, z in g.studs[:, :3]]),
            g.studs,
            2,
            2,
            int(high[1] / 8),
        )
    if part == "11833":
        # Open ring. The four inner studs of 60474 would graze a 27925 rim.
        sites = np.array([[x, 8, z] for x, _, z in g.studs[:, :3]])
        return Profile(low, high, sites, g.studs, 4, 4, 1)
    if part == "27925":
        # Quarter ring about (-10,0,10), nominal radii 20 and 40 LDU.
        return Profile(low, high, np.array([[20, 8, 0], [0, 8, -20]]), g.studs, 2, 2, 1)
    if part == "79393":
        # Quarter ring with radii 40 and 60 LDU, center at the file origin.
        return Profile(low, high, np.array([[50, 8, -10], [10, 8, -50]]), g.studs, 3, 3, 1)
    if part == "4740":
        return Profile(low, high, np.array([[0, 8, 0]]), g.studs, 2, 2, 1)
    if part in SIDE:
        low[2] = -10
        if part == "47905":
            high[2] = 10
    w, h, d = (int(round(float(s) / unit)) for s, unit in zip(high - low, [20, 8, 20]))
    if max(abs((high - low) - [w * 20, h * 8, d * 20])) > 0.6:
        raise ValueError(f"Uncalibrated bounds {part}")
    sockets = []

    for x in range(w):
        for z in range(d):
            if z in CLEAR_ROWS.get(part, ()):
                continue
            if part == "49668" and z != 1:
                continue
            if part in ("3659", "6182") and x not in (0, 3):
                continue
            if part == "60474" and x in (0, 3) and z in (0, 3):
                continue
            sockets.append(
                [
                    round(low[0] / 10) * 10 + 10 + 20 * x,
                    round(high[1]),
                    round(low[2] / 10) * 10 + 10 + 20 * z,
                ]
            )
    if part in ("18674", "14769", "14769p01", "14769p0d"):
        # Open underside tube (stud4) accepts a single centered stud as well.
        sockets.append([0, 8, 0])
    return Profile(low, high, np.array(sockets), g.studs, w, d, h)


@lru_cache(maxsize=1)
def rectangles():
    options = {}
    for kind, numbers in RECT.items():
        for n in numbers:
            spec = profile(n)
            options[kind, spec.width, spec.depth] = (n, "B")
            if spec.width != spec.depth:
                options[kind, spec.depth, spec.width] = (n, "R")
    return options


def dims(n, direction):
    s = profile(n)
    return (s.depth, s.width, s.height) if direction in ("R", "L") else (s.width, s.depth, s.height)


def centered_lens(x, z, y, base, direction, section, accent):
    """Mount a circular lens concentrically on a round 2x2 jumper."""
    carrier = standard("18674", x, z, y, base, direction, section)
    dot = NAMED["dot"]
    lens = Instance(dot, match(dot, accent), carrier.xyz - [0, 8, 0], carrier.matrix, section)
    return [carrier, lens], 2, 2, 2


def centered_trim(name, x, z, y, base, direction, section, accent=71):
    """Attach a one- or three-wide tile to an even-width row of jumpers."""
    tile = NAMED[name]
    width = profile(tile).width
    count = (width + 1) // 2
    step = abs(rotation(direction)[:, 0]).astype(int)
    jumpers = [
        standard("15573", x + 2 * i * step[0], z + 2 * i * step[2], y, base, direction, section)
        for i in range(count)
    ]
    center = (jumpers[0].xyz + jumpers[-1].xyz) * 0.5 - [0, 8, 0]
    emblem = Instance(tile, match(tile, accent), center, rotation(direction), section)
    return jumpers + [emblem], 1 + width * step[0], 1 + width * step[2], 2


def diagonal_pair(x, z, y, ink, direction, section, fill):
    """Two opposing triangular tiles. Lift both clear of the unused studs."""
    center = np.array([20 * x + 10, -8 * (y + 2), 20 * z + 10])
    opposite = {"F": "B", "B": "F", "L": "R", "R": "L"}
    mounts, tiles = [], []
    for dr, c in ((direction, ink), (opposite[direction], fill)):
        rot = rotation(dr)
        socket = center + rot @ profile("35787").sockets[0]
        mounts.append(
            standard("3024", round(socket[0] / 20), round(socket[2] / 20), y, c, "B", section)
        )
        tiles.append(Instance("35787", match("35787", c), center, rot, section))
    return [*mounts, *tiles], 2, 2, 2


def broad_slot(x, z, y, base, direction, section, accent):
    """Center a two-stud oval on three 1x3 jumpers, leaving a half-stud reveal."""
    middle = np.array([20 * (x + 1), -8 * (y + 1), 20 * (z + 1)])
    turn = rotation(direction)
    plates, face = [], []
    for part, row, dr in [("1748", -1, "B"), ("3069b", 0, "B"), ("1748", 1, "F")]:
        at = middle + turn @ [0, 0, 20 * row]
        plates.append(Instance("34103", match("34103", base), at, turn, section))
        face.append(
            Instance(part, match(part, accent), at - [0, 8, 0], turn @ rotation(dr), section)
        )
    return [*plates, *face], 3, 3, 2


def centered_slot(x, z, y, base, direction, section, accent):
    """Center a round-ended 1x2 tile on two parallel jumper plates."""
    along_z = direction in ("F", "B")
    row = (0, 1) if along_z else (1, 0)
    anchors = [
        standard("15573", x + row[0] * i, z + row[1] * i, y, base, direction, section)
        for i in range(2)
    ]
    center = (anchors[0].xyz + anchors[1].xyz) * 0.5 - [0, 8, 0]
    tile = NAMED["ovalTile"]
    insert = Instance(tile, match(tile, accent), center, rotation("R" if along_z else "F"), section)
    return [*anchors, insert], 2, 2, 2


def standard(n, x, z, y, c, direction="B", section=""):
    # The small palm's unrotated blade points along +X, the others along -Z.
    R = rotation(direction) @ rotation("L") if n in ("6148", "30176") else rotation(direction)
    s = profile(n)
    if n == "2819":
        # Center the hub over a two-stud jumper, leaving the rim overhung.
        mid = np.abs(R[:, 0]) * 10
        return Instance(n, match(n, c), np.array([20 * x, -8 * y - 24, 20 * z]) + mid, R, section)
    if n in ("3829c01", "48336", "35789"):
        return Instance(
            n,
            match(n, c),
            np.array([20 * x, -8 * y, 20 * z]) - (s.sockets @ R.T).min(axis=0),
            R,
            section,
        )
    if n == "15279":
        return Instance(n, match(n, c), np.array([20 * x, -8 * y, 20 * z]), R, section)
    if n in PLANTS:
        first = (s.sockets @ R.T).min(axis=0)
        xyz = np.array([20 * x, -8 * y, 20 * z]) - first
        return Instance(n, match(n, c), xyz, R, section)
    w, d, h = dims(n, direction)
    center = np.array([20 * x + 10 * (w - 1), -8 * y - 4 * h, 20 * z + 10 * (d - 1)])
    if n in BALLS or n in ("14418", "27261"):
        return Instance(n, match(n, c), center - [0, 4, 0], R, section)
    if n == "99781":
        return Instance(n, match(n, c), center - [0, 4, 0], R, section)
    if n in BRACKETS:
        # Use the foot's studs for registration rather than the wall's overhang.
        return Instance(n, match(n, c), center - [0, (s.low[1] + s.high[1]) / 2, 0], R, section)
    xyz = np.rint(center - R @ ((s.low + s.high) * 0.5))
    return Instance(n, match(n, c), np.round(xyz, 4), R, section)


def rosette(x, z, y, outer, inner, center, petals, section):
    """Four circular arcs around a jumper, with a centered leaf and flower."""
    # A narrow spacer clears the corner studs below the round plate.
    origin = np.array([20 * x + 30, -8 * (y + 3), 20 * z + 30])
    parts = [
        standard("3020", x + 1, z, y, outer, "R", section),
        standard("11833", x, z, y + 1, inner, "B", section),
        Instance("18674", match("18674", inner), origin + [0, 8, 0], IDENTITY, section),
        Instance("18674", match("18674", center), origin, IDENTITY, section),
    ]
    for direction in DIRS:
        turn = rotation(direction)
        c = outer if direction in ("B", "L") else inner
        parts.append(
            Instance("27925", match("27925", c), origin + turn @ [10, 0, -10], turn, section)
        )
    parts.append(Instance("32607", match("32607", petals), origin - [0, 8, 0], IDENTITY, section))
    parts.append(Instance("24866", match("24866", center), origin - [0, 16, 0], IDENTITY, section))
    return parts


def flush_eye(x, z, y, direction, base, cheek, rim, iris, section, framed=False):
    """A 4x4 or 6x6 field of side studs with a single stud of total projection.

    The 4 LDU bracket, 8 LDU backing and 8 LDU face use the exact 20 LDU
    depth of one stud. All four outer corners have solid tiles behind the rim.
    """
    if direction not in ("L", "R"):
        raise ValueError("Flush eyes require a left or right wall")
    out = []
    size = 6 if framed else 4
    for off in range(0, size, 2):
        out.append(standard("99207", x, z + off, y, base, direction, section))
        out.append(standard("44728", x, z + off, y + 5, base, direction, section))
        if framed:
            out.append(standard("44728", x, z + off, y + 10, base, direction, section))
    for h in (1, 4, 7, 8, 10, 13) if framed else (1, 4, 7, 8):
        n = ("3009" if framed else "3010") if h in (1, 4, 10) else ("3666" if framed else "3710")
        out.append(standard(n, x, z, y + h, base, "R", section))

    normal = np.asarray(DIRS[direction])
    side = np.array([normal[2], 0, -normal[0]])
    frame = np.array([side, -normal, [0, 1, 0]]).T
    center = np.array([20 * x, -8 * y - 10 * size, 20 * z + 10 * (size - 1)]) + 14 * normal

    def put(n, color, layer, u=0, v=0, turn="B"):
        pos = center + frame @ [u, -8 * layer, v]
        out.append(Instance(n, match(n, color), pos, frame @ rotation(turn), section))

    span = 40 if framed else 30
    support = "3022" if framed else "3023b"
    for i in (-span, span):
        put(support, base, 1, 0, i)
        put(support, base, 1, i, 0, "R")
        for j in (-span, span):
            put(
                "3068b" if framed else "3070b",
                cheek if i * side[2] > 0 and j > 0 else base,
                1,
                i,
                j,
            )
    # White selects the full two-stud printed eye. A colored iris uses a
    # round jumper with a smaller round pupil on the face plane.
    put("3022" if iris == 15 else "18674", iris, 1)
    for turn in DIRS:
        u, _, v = rotation(turn) @ [10, 0, -10]
        put("27925", rim, 2, u, v, turn)
        if framed:
            put("79393", cheek if u * side[2] > 0 and v > 0 else base, 2, turn=turn)
    if iris == 15:
        put("14769p01", 15, 2, turn="R" if direction == "L" else "B")
    else:
        put("98138pz0", 0, 2)
    return out


def facade(x, z, y, direction, base, kind, a, b, c, section=""):
    """A 1x1 or 2x2 vertical mounting pattern with a declared collision envelope."""
    if kind in ("flushEye", "framedEye"):
        return flush_eye(x, z, y, direction, base, a, b, c, section, framed=kind == "framedEye")
    if kind == "insetEye":
        if direction not in ("L", "R"):
            raise ValueError("Inset eye requires a side wall")
        # Two centered studs shift the whole assembly by half a stud.
        anchor = [standard("15573", x, z + i, y, base, "B", section) for i in range(2)]
        eye = facade(x, z, y + 4, direction, base, "brightEye", a, b, c, section)
        eye.append(standard("3004", x, z, y + 1, base, "R", section))
        for h in (9, 10):
            eye.append(standard("3023b", x, z, y + h, base, "R", section))
        eye.append(standard("3069b", x, z, y + 11, base, "R", section))
        for piece in eye:
            piece.xyz = piece.xyz + [10, 0, 0]
        return anchor + eye
    u = np.array(DIRS[direction], float)
    along = np.array([u[2], 0, -u[0]])
    sideways = np.array([along, -u, [0, 1, 0]], float).T
    if kind in ("pull", "plaque", "mirror"):
        width = 4 if kind == "plaque" else 2
        step = np.abs(along).astype(int)
        mounts = [
            standard("87087", x + k * step[0], z + k * step[2], y, base, direction, section)
            for k in range(width)
        ]
        origin = np.mean([p.xyz for p in mounts], axis=0) + [0, 10, 0] + 18 * u
        tile = "2431" if width == 4 else "3069b"
        return mounts + [Instance(tile, match(tile, a), origin, sideways, section)]
    if kind in ("strut", "vent"):
        mount = standard("87087", x, z, y, base, direction, section)
        face = mount.xyz + [0, 10, 0] + 18 * u
        part = "63864" if kind == "strut" else "2412b"
        if kind == "vent":
            face += [0, 10, 0]
        return [mount, Instance(part, match(part, a), face, sideways @ rotation("R"), section)]
    if kind in ("valance", "printedValance"):
        if direction not in ("F", "B"):
            raise ValueError("The rolled valance faces the road or the rear")
        # Studs forward, flat row above, radius rolling down under the car.
        mounts = [standard("32952", x + k, z, y, base, direction, section) for k in range(8)]
        seat = np.mean([p.xyz for p in mounts], 0) + [0, 10, 0] + 10 * u
        out = mounts[:]
        for side in (-1, 1):
            out.append(
                Instance(
                    "6081",
                    match("6081", base),
                    seat + 32 * u + 40 * side * along,
                    sideways @ rotation("F"),
                    section,
                )
            )
            out.append(
                Instance(
                    "3069b",
                    match("3069b", base),
                    seat + 32 * u + 60 * side * along,
                    sideways,
                    section,
                )
            )
        out.append(Instance("3710", match("3710", a), seat + 32 * u, sideways, section))
        plaque = "2431"
        out.append(
            Instance(plaque, match(plaque, b), seat + 40 * u, sideways @ rotation("F"), section)
        )
        return out
    if kind == "bumperGuard":
        post = standard("32952", x, z, y, base, direction, section)
        seat = post.xyz + [0, 20, 0] + 10 * u
        down = sideways @ rotation("R")
        return [
            post,
            Instance("3623", match("3623", a), seat + 8 * u + [0, 10, 0], down, section),
            Instance("63864", match("63864", a), seat + 16 * u + [0, 10, 0], down, section),
        ]
    if kind == "outlet":
        post = standard("87087", x, z, y, base, direction, section)
        seat = post.xyz + [0, 10, 0] + 10 * u
        return [
            post,
            Instance("3062b", match("3062b", a), seat + 24 * u, sideways, section),
            Instance("4073", match("4073", a), seat + 32 * u, sideways, section),
            Instance("4073", match("4073", b), seat + 40 * u, sideways, section),
            Instance("4073", match("4073", b), seat + 48 * u, sideways, section),
        ]
    if kind in ("lampBar", "letteredBar"):
        if direction not in ("F", "B"):
            raise ValueError("Lamp bars face the front or rear")
        posts = [standard("87087", x + k, z, y, base, direction, section) for k in range(10)]
        band = np.mean([p.xyz for p in posts], 0) + [0, 10, 0] + 18 * u
        if kind == "letteredBar":
            return posts + [
                Instance("4162", match("4162", a), band, sideways @ rotation("F"), section),
                *[
                    Instance("3070b", match("3070b", b), band + sgn * 90 * along, sideways, section)
                    for sgn in (-1, 1)
                ],
            ]
        return posts + [
            Instance("6636", match("6636", a), band, sideways, section),
            *[
                Instance("3069b", match("3069b", b), band + sgn * 80 * along, sideways, section)
                for sgn in (-1, 1)
            ],
        ]
    if kind == "aeroMirror":
        if direction not in ("L", "R"):
            raise ValueError("Mirror arms extend from a side")
        # A two-stud grip on the door supports the round outer edge.
        # Slope the top of the housing outward over the round pillar.
        arm = standard("77850", x - 1, z, y, base, "B", section)
        post = standard("47905", x, z, y + 1, a, "F", section)
        center = post.xyz + 10 * u
        return [
            arm,
            post,
            standard("3062b", x + int(u[0]), z, y + 1, a, "B", section),
            standard("3024", x, z, y + 4, a, "B", section),
            standard("11477", x - int(u[0] < 0), z, y + 4, a, direction, section),
            Instance(
                "1126", match("1126", b), center + [0, 10, -18], tilt_rotation(90).round(), section
            ),
            Instance(
                "1748",
                match("1748", base),
                center + [0, 10, 18],
                tilt_rotation(-90).round() @ rotation("F"),
                section,
            ),
        ]
    if kind == "coupeMirror":
        if direction not in ("L", "R"):
            raise ValueError("Wing mirrors need a side")
        # The round end of the carrier provides one stud of overhang.
        # Use the matching curved slope as a tapered body-color shell.
        post = standard("87087", x, z, y, base, "F", section)
        center = post.xyz + [0, 10, 18] + 10 * u
        frame = tilt_rotation(-90).round()
        return [
            post,
            Instance("35480", match("35480", b), center, frame, section),
            Instance(
                "11477",
                match("11477", a),
                center,
                frame @ rotation("L" if direction == "R" else "R"),
                section,
            ),
        ]
    if kind == "sportMirror":
        if direction not in ("L", "R"):
            raise ValueError("Wing mirrors need a side")
        # One end of the rounded plate grips the stalk. The other
        # projects one stud beyond the door, under a beveled cap.
        post = standard("87087", x, z, y, base, "F", section)
        center = post.xyz + [0, 10, 18] + 10 * u
        frame = tilt_rotation(-90).round()
        return [
            post,
            Instance("35480", match("35480", b), center, frame, section),
            Instance("99563", match("99563", a), center + [0, 0, 8], frame, section),
        ]
    if kind == "wingMirror":
        if direction not in ("L", "R"):
            raise ValueError("Wing mirrors need a side")
        # A one-stud stalk picks up a slim, forward-facing plate. The
        # exposed underside frames the glass and the bevel faces the road.
        post = standard("87087", x, z, y, base, "F", section)
        glass = post.xyz + [0, 10, 18] + 20 * u
        frame = tilt_rotation(-90).round()
        return [
            post,
            Instance("3623", match("3623", a), glass, frame, section),
            Instance("99563", match("99563", base), glass + 10 * u + [0, 0, 8], frame, section),
            Instance(
                "25269",
                match("25269", base),
                glass - 20 * u + [0, 0, 8],
                frame @ rotation("R" if direction == "R" else "F"),
                section,
            ),
        ]
    if kind == "rakedLens":
        if direction != "F":
            raise ValueError("Raked headlamps face forward")
        # Shift a two-stud hinge onto the middle of a three-stud nacelle.
        # The second jumper returns to a single optical axis at the dish.
        foot = standard("34103", x, z, y, base, "B", section)
        bearing = Instance(
            "3937", match("3937", base), foot.xyz - [0, 24, 0], rotation("F"), section
        )
        lid = pivot_lid(bearing, -76)

        def lens_layer(n, color, rise):
            return Instance(
                n, match(n, color), lid.xyz - rise * lid.matrix[:, 1], lid.matrix, section
            )

        return [
            foot,
            bearing,
            lid,
            lens_layer("15573", base, 8),
            lens_layer("4073", b, 16),
            lens_layer("43898", a, 24),
        ]
    if kind == "lens":
        base_part = standard("87087", x, z, y, base, direction, section)
        anchor = base_part.xyz + [0, 10, 0] + 10 * u
        return [
            base_part,
            Instance("4073", match("4073", b), anchor + 8 * u, sideways, section),
            Instance("43898", match("43898", a), anchor + 16 * u, sideways, section),
        ]
    if kind == "offsetFlare":
        if direction not in ("L", "R"):
            raise ValueError("Wheel arches attach to a side wall")
        # Half-stud offsets at the crown leave a single stud for the bridge.
        # Each curved wing grips two jumpers backed by separate side posts.
        mounts = [standard("32952", x, z + i, y, base, direction, section) for i in range(6)]
        center = (mounts[2].xyz + mounts[3].xyz) / 2
        for i in (-40, 0, 40):
            for dy in [10, 30]:
                mounts.append(
                    Instance(
                        "15573",
                        match("15573", a),
                        center + along * i + [0, dy, 0] + u * 18,
                        sideways,
                        section,
                    )
                )
        for dr, sign in (("L", -1), ("B", 1)):
            pivot = center + [0, 100, 0] + along * sign * 10
            mounts.append(
                Instance(
                    "76795", match("76795", a), pivot + 42 * u, sideways @ rotation(dr), section
                )
            )
        mounts.append(
            Instance(
                "3023b",
                match("3023b", a),
                center + [0, 20, 0] + 26 * u,
                sideways @ rotation("R"),
                section,
            )
        )
        mounts.append(
            Instance("3024", match("3024", a), center + [0, 30, 0] + 34 * u, sideways, section)
        )
        mounts.append(
            Instance(
                "11477",
                match("11477", a),
                center + [0, 20, 0] + 26 * u,
                sideways @ rotation("B"),
                section,
            )
        )
        return mounts
    if kind in ("slenderFlare", "layeredFlare"):
        if direction not in ("L", "R"):
            raise ValueError("Wheel arches attach to a side wall")
        # Lower the lip using a half-plate-thick down bracket.
        # The smaller tire sits one plate higher in the wheel well.
        large = kind == "layeredFlare"
        mounts = [standard("99781", x, z + i, y, base, direction, section) for i in (0, 2)]
        pivot = (mounts[0].xyz + mounts[1].xyz) / 2
        depth = 38 if large else 30
        for dr, sign in (("L", -1), ("B", 1)):
            center = pivot + [0, 80, 0] + sign * along * 20
            turn = sideways @ rotation(dr)
            for offset in range(22, depth, 8):
                mounts.append(
                    Instance("80015", match("80015", a), center + offset * u, turn, section)
                )
            mounts.append(Instance("27507", match("27507", a), center + depth * u, turn, section))
            foot = center + depth * u + sign * along * 70 + [0, 10, 0]
            mounts.append(Instance("3070b", match("3070b", a), foot, sideways, section))
        middle = pivot + [0, 10, 0] + depth * u
        return mounts + [Instance("3069b", match("3069b", a), middle, sideways, section)]
    if kind == "closeFlare":
        if direction not in ("L", "R"):
            raise ValueError("Wheel arches attach to a side wall")
        # Use the outer pair of sockets on each molded arch. Moving the two
        # quadrants a stud apart on each side lets them sit lower and still
        # clear the entire rolling cylinder. The center closes on a third mount.
        mounts = [standard("11211", x, z + k, y, base, direction, section) for k in (0, 2, 4)]
        pivot = mounts[1].xyz
        center = pivot + [0, 100, 0] + 34 * u
        # A single molded slope meets the two curved shoulders.
        for part, pad in (("3022", 18), ("15068", 18)):
            mounts.append(
                Instance(part, match(part, a), pivot + [0, 20, 0] + pad * u, sideways, section)
            )
        for quadrant, sign in (("L", -1), ("B", 1)):
            mounts.append(
                Instance(
                    "76795",
                    match("76795", a),
                    center + sign * along * 20,
                    sideways @ rotation(quadrant),
                    section,
                )
            )
        return mounts
    if kind in ("archLip", "archPair", "wheelFlare", "archFlare", "archCurve"):
        if direction not in ("L", "R"):
            raise ValueError("Wheel arches attach to a side wall")
        # A four-stud bridge fits below the fender and picks up both
        # inner sockets on each 5 x 5 chamfered quarter. That keeps
        # the crown flush with the shoulder above the wheel bearing.
        slim = kind in ("archLip", "archPair", "wheelFlare")
        part = "27507" if kind in ("archLip", "archPair") else "76795"
        hole = 70 if slim else 90
        pad = 8 if part == "27507" else 24
        # A pair of 1x2 side-stud bricks carries both quarter circles.
        # Keep the 1x1 mounts for older chassis and less common colors.
        paired = kind in ("archPair", "wheelFlare") and base in colors("87087")
        mount = "11211" if paired else "87087" if slim else "32952"
        sites = (0, 2) if paired else range(4 if slim else 2)
        mounts = [standard(mount, x, z + k, y, base, direction, section) for k in sites]
        # Match the stud nearest the top of each quadrant. The two
        # mirrored arcs share the same centre in the wheel opening.
        center = np.mean([p.xyz for p in mounts], axis=0) + [0, 10 + hole, 0] + (10 + pad) * u
        if kind == "archCurve":
            # The wide track sits behind a one-plate spacer.
            spacer = np.mean([p.xyz for p in mounts], axis=0) + [0, 20, 0] + 18 * u
            mounts.append(Instance("3022", match("3022", base), spacer, sideways, section))
            center += 8 * u
        return mounts + [
            Instance(part, match(part, a), center, sideways @ rotation(d), section)
            for d in ("L", "B")
        ]
    if kind == "throat":
        # Compact two-stud vertical curve. The high end is recessed by
        # one plate, with the lower stud picking up the spacer underneath.
        post = standard("32952", x, z, y, base, direction, section)
        center = post.xyz + [0, 20, 0] + 10 * u
        return [
            post,
            Instance("3024", match("3024", a), center + [0, 10, 0] + 8 * u, sideways, section),
            Instance("11477", match("11477", a), center, sideways, section),
        ]
    if kind == "recessedPupil":
        # A headlight brick sets the mounting plane four LDU inside
        # the side of the head. The eye tile rests just above the sill.
        head = standard("4070", x, z, y, base, direction, section)
        eye = Instance("98138pz0", 0, head.xyz + [0, 10, 0] + 14 * u, sideways, section)
        return [head, eye]
    if kind == "pupils":
        head = standard("47905", x, z, y, base, direction, section)
        return [
            head,
            *[
                Instance(
                    "98138pz0",
                    0,
                    head.xyz + [0, 10, 0] + sign * 18 * u,
                    sideways @ (np.diag([-1.0, -1.0, 1.0]) if sign < 0 else IDENTITY),
                    section,
                )
                for sign in (-1, 1)
            ],
        ]
    large = kind in (
        "panel",
        "port",
        "gear",
        "rosette",
        "eye",
        "prop",
        "sails",
        "turbine",
        "fan",
        "shield",
        "ring",
        "glint",
        "amber",
        "songbird",
        "brightEye",
        "feather",
        "dial",
    )
    if not large and kind not in (
        "dot",
        "square",
        "lamp",
        "flower",
        "iris",
        "orchid",
        "daisy",
        "bud",
        "spray",
        "claw",
    ):
        raise ValueError("Unknown face " + kind)
    n = "32952" if large else "87087"
    xstep, _, zstep = np.abs(along).astype(int)
    bases = [standard(n, x, z, y, base, direction, section)]
    if large:
        bases.append(standard(n, x + xstep, z + zstep, y, base, direction, section))
    center = np.mean([p.xyz for p in bases], 0) + 10 * u + [0, 20 if large else 10, 0]
    out = list(bases)

    def layer(part, level, color, horiz=0, vert=0, turn="B"):
        xyz = (
            center
            + (8 * (level - 1) + round(profile(part).high[1])) * u
            + along * horiz
            + [0, vert, 0]
        )
        out.append(Instance(part, match(part, color), xyz, sideways @ rotation(turn), section))

    if kind in ("dot", "square"):
        layer("98138" if kind == "dot" else "3070b", 1, a)
    if kind == "claw":
        layer("24866", 1, a, turn="F")
        layer("87747", 2, b)
    if kind in ("lamp", "flower"):
        layer("4073" if kind == "lamp" else "24866", 1, a)
        layer("98138", 2, b)
    if kind == "iris":
        layer("4740", 1, a)
        layer("4073", 2, b)
        layer("98138", 3, c)
    if kind == "orchid":
        layer("35473", 1, a)
        layer("24866", 3, b)
        layer("98138", 4, c)
    if kind == "daisy":
        layer("4728", 1, a)
        layer("98138", 4, b)
    if kind == "bud":
        layer("32607", 1, a, turn="F" if c == 0 else "R")
        layer("24866", 2, b)
    if kind == "spray":
        layer("3062b", 1, a)
        layer("30176", 4, a, turn="R")
        layer("24866", 7, b)
    if kind == "dial":
        layer("60474", 1, a)
        layer("4032a", 2, b)
        layer("14769", 3, c)
        for i in (-10, 10):
            for j in (-30, 30):
                layer("98138", 2, b, i, j)
                layer("98138", 2, b, j, i)
    if kind in ("ring", "glint", "amber", "songbird", "brightEye"):
        layer("60474", 1, a)
        layer("11833", 2, a)
        layer("18674", 2, c if kind in ("songbird", "brightEye") else a)
        for step in ("F", "R", "B", "L"):
            h, _, v = rotation(step) @ np.array([10, 0, -10])
            layer("27925", 3, b, h, v, step)
        aim = "R" if direction == "L" else "B"
        if kind in ("songbird", "brightEye"):
            layer(
                "98138pz0",
                3,
                0,
                turn=aim if kind == "songbird" else "B",
            )
        elif kind == "ring":
            layer("14769", 3, c)
        else:
            layer("14769p01" if kind == "glint" else "14769p0d", 3, 15, turn=aim)
    if kind == "shield":
        layer("60474", 1, a)
        layer("4032a", 2, b)
        layer("14769", 3, c)
    if kind == "feather":
        layer("3795", 1, a, 0, 40, "R")
        for h in (-10, 10):
            layer("2431", 2, b, h, 20, "R")
            layer("11477", 2, c, h, 80, "F")
    if kind == "prop":
        layer("3034", 1, a, turn="R")
        for v in (-1, 1):
            layer("3068b", 2, b, 0, v * 40)
            layer("3069b", 2, c, 0, v * 70)
        layer("4032a", 2, c)
        layer("14769", 3, c)
    if kind == "fan":
        layer("3034", 1, a, turn="R")
        layer("3034", 2, a)
        for v in (-1, 1):
            layer("26603", 2, b, 0, v * 50, "R")
            layer("26603", 3, b, v * 50, 0)
        layer("14769", 3, c)
    if kind == "sails":
        # Four open lattice arms on a 2x2 stud mounting pattern.
        layer("2445", 1, a, turn="R")
        layer("2445", 2, a)
        for sign in (-1, 1):
            for side in (-10, 10):
                layer("3460", 2, a, side, sign * 140, "R")
                layer("3460", 3, a, sign * 140, side)
            for dist in (90, 130, 170, 210):
                layer("2412b", 3, b, 0, sign * dist)
                layer("2412b", 4, b, sign * dist, 0, "R")
        layer("4032a", 3, c)
        layer("14769", 4, c)
    if kind == "turbine":
        layer("60474", 1, a)
        for sign in (-1, 1):
            for dist in (-10, 10):
                layer("3023b", 2, b, sign * 40, dist)
                layer("3023b", 2, b, dist, sign * 40, "R")
            layer("3069b", 3, c, sign * 50, 0, "R")
            layer("3069b", 3, c, 0, sign * 50)
        layer("4032a", 2, b)
        layer("14769", 3, c)
    if kind == "port":
        layer("4032a", 1, a)
        layer("14769", 2, b)
    if kind == "eye":
        layer("4032a", 1, a)
        layer("4032a", 2, b)
        layer("14769", 3, c)
    if kind == "panel":
        layer("3022", 1, a)
        for v in [-10, 10]:
            layer("2412b", 2, b, 0, v)
    if kind in ("gear", "rosette"):
        layer("60474", 1, a)
        for h, v in [
            (h, v) for h in [-30, -10, 10, 30] for v in [-30, -10, 10, 30] if abs(h) + abs(v) == 40
        ]:
            layer("3070b" if kind == "gear" else "24866", 2, b, h, v)
        layer("4032a", 2, b)
        layer("14769", 3, c)
    return out


def wheel(x, z, y, direction, rim, section="", size=0, offset=0, hub_part=None, plain_axle=False):
    if direction not in ("L", "R"):
        raise ValueError("Wheel direction must be L or R")
    if size not in (0, *RIMS_BY_SIZE):
        raise ValueError("Use the default wheel or a 48 or 56 mm road wheel")
    supports = []
    if offset:
        if offset != 1 or size != 48:
            raise ValueError("Half-stud offset is available on 48 mm wheels")
        # Put the jumpers below the cross-piece so they stop short of the
        # rotating sidewall. The bearing sits on the outboard studs.
        supports = [standard("15573", x, z + k, y, 0, "B", section) for k in (0, 1)]
        cap = standard("3022", x, z, y + 1, 0, "B", section)
        cap.xyz += 10 * np.array(DIRS[direction])
        supports.append(cap)
        y += 2
        if direction == "R":
            x += 1
    base = standard("3700", x, z, y, 0, direction, section)
    if offset:
        base.xyz += 10 * np.array(DIRS[direction])
    return [*supports, base, *wheel_parts(base, direction, rim, size, hub_part, plain_axle)]


def wheel_parts(base, direction, rim, size=0, hub_part=None, plain_axle=False):
    if plain_axle and size != 56:
        raise ValueError("The plain 5L axle needs two half bushes on the 56 mm wheel")
    hub_part = RIM_COMPAT.get(hub_part, hub_part)
    if hub_part is not None and hub_part not in RIMS_BY_SIZE.get(size, ()):
        raise ValueError(
            "Choose rim 56145 for 48 mm tires or 56908 for 56 mm tires"
        )
    # 75878 wheel standard. Axle pin engages the bearing from its outer face.
    u = np.array(DIRS[direction])
    o = base.xyz + 10 * u + [0, 10, 0]
    flip = np.diag([-1.0, -1.0, 1.0]) if direction == "L" else IDENTITY
    if size == 56:
        # 28 x 43 street tyre. Both compatible sockets end 20 LDU outboard
        # of the hub centre. An outer half bush spans 57..67 up to the stop.
        # The inner bush at -30..-20 retains the original Technic bearing.
        hub_part = hub_part or "56908"
        hub = o + 37 * u
        axis = flip @ np.array([[0, 0, -1], [1, 0, 0], [0, -1, 0]], float)
        # A straight black 5L axle spans -30.5..68.5 LDU in this same pose.
        # Both half bushes grip the shaft fully, with a small end exposed.
        shaft, color = ("32073", 0) if plain_axle else ("15462", 70)
        return [
            Instance(shaft, color, o + 19 * u, flip, base.section),
            Instance(hub_part, match(hub_part, rim), hub, axis, base.section),
            Instance("41897", 0, hub, axis, base.section),
            Instance("32123", 0, o - 25 * u, axis, base.section),
            Instance("32123", 0 if plain_axle else 71, o + 62 * u, axis, base.section),
        ]
    if size == 48:
        # 4L axle, integral stop outside the spoked hub. The half bush
        # retains it inboard of the bearing. The tyre clears the bearing
        # by 1.75 LDU at the widest point of the sidewall.
        hub_part = hub_part or "56145"
        hub = o + 27 * u
        axis = flip @ np.array([[0, 0, -1], [1, 0, 0], [0, -1, 0]], float)
        return [
            Instance("87083", 72, o + 9 * u, flip, base.section),
            Instance(hub_part, match(hub_part, rim), hub, axis, base.section),
            Instance("15413", 0, hub, axis, base.section),
            Instance("32123", 0, o - 25 * u, axis, base.section),
        ]
    rot = flip @ rotation("R")
    return [
        Instance("3749", 19, o, flip, base.section),
        Instance("18976", match("18976", rim), o + u * 10, rot, base.section),
        Instance("18977", 0, o + u * 16, rot, base.section),
        Instance("24308a", 72, o + u * 26, rot, base.section),
    ]
