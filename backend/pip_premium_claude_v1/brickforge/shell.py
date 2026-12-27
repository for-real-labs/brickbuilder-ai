"""Deterministic body building for large models: outlines and solids -> voxels at stud x plate resolution -> a hollow,
interlocked shell of bricks and plates, finished with tiles on flat tops and slopes / curved slopes on the steps.

The author (the model) decides the shape, the colours and where things go; this module only turns that description
into parts, so the proportions of a big model come out as drawn and the script stays short."""
from __future__ import annotations

import math
import warnings

import numpy as np

from .api import BuildError
from . import sculpt as _sc
from . import fittings as _fit
from . import catalog

SHELL_DOC = """shell(shapes, wall=1, skin=2, mirror_x=None, finish="smooth", studs=None, edge=2, hollow=True) -> Shell
  Builds a whole body from a drawing of its shape. You give outlines; the software turns them into a hollow shell of
  interlocked bricks and plates, puts slope bricks and curved slopes wherever the drawn surface is inclined, tiles
  the flat tops, and reports the result. Proportions come out exactly as drawn, and a body of 300-600 parts takes
  30 lines. Use it for the main mass of every model above about 150 parts (car and truck bodies, hulls, fuselages,
  buildings, large animals), then add wheels and details by hand.
  shapes is a list, applied in order: solids add material (later ones overwrite earlier ones), cut() removes,
  paint() recolours, stud() sets an anchor for details, screen(), lid(), inset() and well() set real elements into
  the body. x, y in studs, z in plates, as everywhere.

  solid(side=None, top=None, front=None, color=..., x=None, y=None, z=None, edge=None)
      The blueprint solid: the intersection of up to three outlines, exactly like an engineering drawing.
        side  = [(y, z), ...]   outline seen from the side (y = distance from the front, z = height)
        top   = [(x, y), ...]   outline seen from above (plan)
        front = [(x, z), ...]   outline seen from the front (cross-section)
      Give at least one outline; a direction that no outline limits needs a range: x=(x0, x1), y=(y0, y1) or
      z=(z0, z1). Outlines are closed polygons (do not repeat the first point); 12 to 30 points give a true profile.
        arc(cx, cy, rx, ry, a0, a1, n=8) -> n+1 points on an ellipse from angle a0 to a1 (degrees; 0 = +first axis,
        90 = +second axis);  rounded(points, r=1.0, n=3) -> the same outline with every corner rounded by r.
      One solid is rarely enough for a real subject: combine several, each with its own outlines - for a car the
      lower body, the cabin (narrower, leaning in toward the roof), raised wings or a bonnet bulge; for a ship the
      hull and the superstructure. Solids must overlap each other by at least 1 stud and 2 plates to hold together.
      edge=0..4 gives the flat top of this one solid its own rim rounding instead of the shell's edge= (a flat roof
      panel with a tight rim, edge=1 or 2, on a body whose bonnet and deck are soft, edge=3).
  ball, box, cyl, cone, limb   simple solids: ball(cx, cy, cz, rx, ry, rz, color), box(x, y, z, w, d, h, color) from
      its minimum corner, cyl(cx, cy, z, r, h, color) upright, cone(cx, cy, z, r0, r1, h, color), limb((x0, y0, z0),
      (x1, y1, z1), r0, r1, color). Radii and w, d in studs; rz, h in plates.
  cylx(cy, cz, r, x0, x1, color)   a cylinder lying across the model (axis along x; r in studs): drums, round tanks.
  cyly(cx, cz, r, y0, y1, color)   the same along y: fuselages, boilers, engine nacelles.
  cut(shape, walls=True)        removes material: a load bed, a cockpit, a doorway. The opening gets its own walls
                                and floor. walls=False leaves it unlined (a wheel well - see well() below).
  paint(shape, color)           recolours the visible surface inside a shape without adding material: stripes,
                                sills, grilles, a roof in another colour, lamps. A
                                transparent colour goes through the whole wall: paint(box(...), "trans clear") turns
                                that piece of wall into a window, "trans red" into a tail light. The shape may be any
                                solid; let it reach through the surface (start a box at or outside the body side).
                                Windows in UPRIGHT walls become real glass panels (thin clear elements) when you
                                size them for panels: 2 or 4 studs long or a sum of those (6, 8...), 6 or 9 plates
                                tall, with wall under them - side windows of cars, cab and house windows. Other
                                sizes are filled with the frame colour around the panels that fit. Leave at least
                                1 stud of body between and around windows as pillars and frames. RAKED glass
                                (windscreens, sloping rear windows) is never painted: use screen() below. Paint
                                costs parts where it cuts across many layers: use it where it earns its place.
  screen(facing, x, y, z, width=12, tall=None, rake=40, color="trans clear", pillars=None) -> Screen
                                A real windscreen: one big clear element leaning on two hinges, set into the body.
                                facing="front" is a windscreen (leans back), "back" a rear window (leans forward).
                                x = its left cell, y = the row of cells its foot stands in, z = the height of the body
                                right in front of it (the scuttle or deck it rises from). Sizes, studs wide x bricks
                                tall: 12 x 4, 10 x 4, 10 x 3, 6 x 3, 6 x 2, 4 x 3, 4 x 2 (tall= picks between two of
                                one width). rake = lean from upright in degrees, 20 to 55 (None = upright).
                                Call it BEFORE drawing the cabin and draw the cabin from what it returns, so that
                                body and glass meet exactly:
                                  s.line = [(y, z) foot, (y, z) top] - the outer line of the glass in the side
                                  view: use these two points as the front (or rear) edge of the cabin outline;
                                  roof() below then gives the roof and the two top corners of that outline;
                                  s.y, s.top_y, s.top_z, s.back_y, s.high_z, s.roof_z, s.rake for anything else.
                                Then put s into the shapes list. The opening, the ledge for the hinges and a dash
                                shelf behind them are made for you. Width: either the element spans the cabin, or
                                (any vehicle with body-coloured screen pillars) it is 2 studs narrower than the
                                cabin and pillars="red" (a colour) builds a straight pillar of slope bricks on each
                                side of the glass, parallel to it, from the sill up to the roof. Do that for
                                windscreen AND raked rear window: without pillars= the body beside raked glass is a
                                thick stepped wedge. Each pillar stands on a solid foot of its own colour, so
                                frame and body are one piece and the side glass starts right behind the pillar.
  roof(front, back, x=(x0, x1), color=..., rail=None, y=None, z=None, edge=2) -> Roof
                                The roof of a cabin, laid flush on its frame. Use it for every vehicle roof: a roof
                                drawn by hand overhangs the glass like a lid or sits on it without a frame.
                                front, back = the screens it joins; None for an end that is an upright wall, with
                                y=(y0, y1) giving that end (None for the end a screen gives). x = the width of the
                                cabin. It builds a rail one plate thick right round the top of the cabin, passing
                                over the top edge of each screen as its header, and on that rail the roof panel,
                                2 plates thick, flat, with a rounded rim and round corners. rail = the colour of the
                                rail: the BODY colour where the roof has a colour of its own (a white roof on a green
                                car gets rail="dark green": the header and cant rail that frame the glass); leave it
                                out where roof and body are one colour. The ends of the roof lie where the lines of
                                the pillars reach it, so pillar, rail and roof meet without a step or an overhang.
                                It returns the solids - put it into the shapes list AFTER the cabin solid - and
                                  top.z = the height of the top of the roof; top.y0, top.y1 = its ends: draw the
                                  cabin outline up to (top.y0, top.z) and (top.y1, top.z);
                                  top.glass = (y0, y1): the rows the side windows may fill, from right behind the
                                  windscreen pillar to right before the rear pillar.
                                Keep the side windows at least 1 plate below the rail (their top at top.z - 4 or
                                lower) and leave the strip above them in the body colour: it is the cant rail of
                                the frame. z= raises the roof above what the screens need. A roof that comes out
                                too short needs screens that stand more upright or further apart: each pillar leans
                                as its glass does.
  lid(facing, x, z, w, h, color=None, name="boot", plate=None, handle=None, crown=False)
                                A lid that really opens, set into an upright end wall: boot lid, tailgate, hatch.
                                facing = "back" or "front"; x = its left cell, z = its lower edge; w = 4 to 16 studs,
                                h = 5 to 24 plates; it is 1 stud thick, hangs on two hinges along its bottom edge
                                and drops outward (the export shows it open). The wall must be upright and flat
                                over the lid - draw that part of the tail upright. plate="white" adds a number
                                plate (w >= 6, h >= 8), handle="chrome silver" a bar handle (h of 6, 8 or 9: any
                                height that leaves a plate layer above the brick courses). Its sill takes
                                the first 3 plates of the row behind it; nothing else is needed behind a lid.
                                crown=True makes it the rounded boot of a saloon or hatchback instead of a flat
                                panel: above its hinges the lid is 2 studs thick, so it stands 1 stud proud of
                                the wall, and its top edge rolls back into the wall with curved slopes (h >= 8;
                                the handle then needs h = 9, 10, 12 or 13). Put the top of the lid at the top of the
                                tail wall so that the curve meets the deck or the glass above it.
                                The build swings every lid open and reports how far it gets and what stops it. A
                                bumper standing right under a lid stops it early (a crowned lid at about 45
                                degrees) - that is fine; a lid that opens less than 45 degrees is not.
  inset(part, facing, x=None, y=None, z=..., color=None)
                                Sets one exact part into the wall as a piece of it, its feature pointing out
                                (x for front/back walls, y for left/right, z = underside). The part must be 1 stud
                                deep and whole plates tall with studs on top. A door handle: inset("48336", "left",
                                y=20, z=BELT - 2, color="chrome silver") - a 1 x 2 plate whose bar stands out of
                                the door. Louvres: inset("2877", "front", x=5, z=9) - a 1 x 2 brick with grille.
  stud(name, facing, x=None, y=None, z=..., w=1, rows=1, color=None, mirror=True)
                                sets a brick with studs on its side into the surface, studs pointing "front", "back",
                                "left" or "right": the anchor for a headlight, badge, mirror, grille or bumper bar.
                                For front/back give x (left cell) and z (underside); for left/right give y and z; the
                                brick is put flush with the surface there. w=1, 2 or 4 studs in a row (3 plates
                                tall), or w=2, rows=2 for 2 x 2 side studs (5 plates tall). After the build:
                                body.studs[name].side(facing).add(part, 0, 0, 0, color) puts a part on those studs
                                (cell 0, 0 = lowest-left stud seen from outside). With mirror_x the mirrored anchor
                                is body.studs[name + "_m"] and faces the opposite way for left/right.
  wall = shell thickness in studs (1 suits vehicles and buildings), skin = thickness of floors/roofs in plates.
  hollow=False fills the inside (small or heavy masses). mirror_x=7 also applies every shape mirrored across x = 7:
  draw full-width outlines normally, and give one-sided things (a left window, left wheel wells, a left lamp) once.
  finish="smooth" (default) tiles flat tops; "studs" leaves studs on them. studs=[(x0, y0, x1, y1), ...] are plan
  rectangles whose top keeps its studs because you will build on it. edge = 0..4: how far in the rim of a flat top
  is rounded with curved slopes (default 2; 0 = sharp; 3 or 4 gives bonnets, decks and roofs a soft crown and suits
  any rounded subject). With edge=2 or 3 the corners where two rounded rims meet are closed with a quarter-dome
  piece, so a roof or bonnet drawn as a plain rectangle comes out with round corners.
  inside="dark bluish grey" (any colour): the floor of the hollow body and every ledge inside it are built in that
  colour instead of the body colour - the carpet that shows through the glass of a vehicle.

  How lines become bricks - draw with this in mind:
  - Where an outline is inclined, the matching slope piece is used: about 1 plate of rise per stud -> curved slope;
    2 -> 33 degree slope; 3 -> 45 degree; 6 -> 65 degree; 9 -> 75 degree; steeper -> a plain wall. Draw bonnets,
    screens, roof edges and tails at their true angles, in straight runs and clean angles rather than wobbly lines.
  - Heights snap to whole plates and widths to whole studs. A rise of less than 1 plate over a long run turns into
    one visible step, so keep nearly level surfaces exactly level; and a side that leans in less than 1 stud per 9
    plates is better drawn upright (a lean of 1 stud per 6 to 9 plates comes out as tall slope bricks in tiers).
  - Corners in the plan are stepped stud by stud: rounded(points, r=2 to 3) on the plan gives a soft nose and tail.
  - A drop of 2 plates or more at the edge of a flat top is rounded automatically (edge=).
  Thickness: leave at least 3 plates of body above a wheel well or cut, and make every feature at least 1 stud
  deep and 2 plates tall and let it overlap the body by a stud (a bumper bar, a sill, a spoiler); thinner bits
  cannot be tied in and are reported as loose pieces.

  The result has: body.parts, body.studs, body.bounds ((x0, y0, z0), (x1, y1, z1)), body.top(x, y) -> z of the surface
  over that cell, body.surface("front"|"back"|"left"|"right", a, z) -> where the outside surface is on that side (a =
  x for front/back, y for left/right), print(body.report()) -> size and part count, print(body.profile("side")) ->
  the silhouette as text (also "front" and "top"), print(body.rows(z)) -> the cells at height z.
  body.cabin(height=10) -> (x0, y0, x1, y1, floor): the largest free plan rectangle inside the body with a level
  floor and at least that much headroom in plates - interior parts placed at z = floor inside it stand on studs and
  touch nothing (None: no such space). body.room(x0, y0, x1, y1) -> (floor, ceiling) for one plan rectangle.
  Hand-placed parts on a shell: the floor inside the shell keeps its studs (seats, a dashboard, a wheel mount stand
  on it); flat outside tops are tiled unless listed in studs=; everything else goes on stud() anchors.
  Interior of a cabin: interior(body, ...) below fits dashboard, steering wheel, seats and gear lever into the free
  space by itself. If you place interior parts by hand: the floor is at z = underside + skin; the walls are 1 stud
  thick but tied with a second stud of plates at sill height, and the body is solid for 3 rows behind the foot row
  of a screen - so take the positions from body.cabin() (dashboard in its first row, the front of a seat at least
  4 studs behind the dashboard).

%s

Worked example - a pickup truck (a different subject on purpose: copy the method, not the shape):

    W, L = 14, 36                   # studs; 1 stud = 150 mm; ground z = 0
    SIZE = "4.6"                    # tyre 11.6 plates tall
    MZ = 4                          # wheel z = round(radius - 1.75): tyre bottom at 0, sills 4 plates above the road
    FLOOR = MZ                      # underside of the body (the wheel mounts are let into the floor)
    BELT = 18                       # top of bonnet and bed sides (BELT >= arch top 12 + 3)
    ws = screen("front", x=2, y=10, z=BELT, width=10, rake=38, pillars="red") # windscreen first: the cab follows it;
                                                                              # 2 studs narrower than the cab: pillars
    top = roof(ws, None, x=(1, W - 1), y=(None, 24), color="red")             # roof flush on the pillars and on the
    ROOF = top.z                                                              # upright rear wall of the cab (y = 24)
    body = [(1.0, FLOOR), (0.2, 6), (0, 9), (0.3, 13.5), (1.2, 15.5), (3, 16.5), (10, BELT),   # leaning nose, rounded
            (L, BELT), (L, 6), (L - 0.8, FLOOR)]                              # bonnet lip, rising bonnet; bed; tail
    plan = rounded([(0, 0), (W, 0), (W, L), (0, L)], r=1.5)                   # plan with rounded corners
    cab = [ws.line[0], ws.line[1], (top.y0, ROOF), (24, ROOF), (24, BELT - 1)]      # front edge = line of the glass
    shapes = [
        solid(side=body, top=plan, color="red"),                              # lower body
        solid(side=cab, x=(1, W - 1), color="red"),                           # cab: its own solid, 1 stud narrower
        top,                                                                  # the roof, after the cab
        ws,                                                                   # the glass element itself
        cut(box(4, 25, 9, W - 8, L - 26, 12, None)),                          # open load bed, between the wheel wells
        lid("back", x=3, z=9, w=8, h=9, handle="chrome silver"),              # tailgate that really drops open
        well(3, 5, MZ, "left", SIZE), well(3, 27, MZ, "left", SIZE),          # left wheel wells with arch bricks
        paint(box(0, top.glass[0], BELT + 1, 2, 4, 9, None), "trans clear"),  # left door window: a 1 x 4 x 3 panel
        paint(box(3, 23, BELT + 1, 8, 2, 9, None), "trans clear"),            # rear cab window: two panels
        stud("bump", "front", x=1, z=5, w=4), stud("bump_c", "front", x=5, z=5, w=4, mirror=False),   # side studs
        stud("rbump", "back", x=1, z=5, w=4), stud("rbump_c", "back", x=5, z=5, w=4, mirror=False),   # for bumpers
        stud("lamp", "front", x=1, z=9, w=2, rows=2),                         # 2 x 2 side studs for a headlight
        stud("grille", "front", x=5, z=9, w=2, rows=2),                       # with its mirror image: 4 x 2 studs
        stud("tail", "back", x=1, z=10), stud("tail2", "back", x=1, z=13),    # tail lamp and indicator
        stud("mirror", "left", y=12, z=BELT - 3),
        inset("48336", "left", y=21, z=BELT - 2, color="chrome silver"),      # door handle
    ]
    body = shell(shapes, mirror_x=W / 2, edge=3, inside="dark bluish grey",   # dark cabin floor
                 studs=[(3, 20, 4, 21)])                                      # one roof stud kept for the antenna
    print(body.report()); print(body.profile("side"))
    st = body.studs
    lamp([st["lamp"], st["lamp_m"]], "front")                                 # round 2 x 2 headlights
    grille([st["grille"], st["grille_m"]], "front")                           # chrome slats
    bumper([st["bump"], st["bump_c"], st["bump_m"]], "front")                 # thin silver blades on the side studs
    bumper([st["rbump"], st["rbump_c"], st["rbump_m"]], "back")
    lamp([st["tail"], st["tail_m"]], "back", lens="trans red", ring="red")
    lamp([st["tail2"], st["tail2_m"]], "back", lens="trans orange", ring="red")
    door_mirror(st["mirror"], "left", "red"); door_mirror(st["mirror_m"], "right", "red")
    antenna(3, 20, body.top(3, 20), lean=25)
    inside = interior(body, color="tan", trim="black", drive="left",          # dashboard, wheel, seats, gear lever
                      bench=False)                                            # (a short cab: no rear bench)
    print(inside["box"])                                                      # -> (2, 14, 12, 23, 6): the free cabin
    with symmetric(x=W / 2):
        for y in (5, 27):
            w = wheel(3, y, MZ, "left", size=SIZE)
    print(w)
  -> 532 parts, buildable: smooth red body with a rounded nose and crowned bonnet, a flat roof with a rounded rim
     lying flush on the pillars and the cab walls, a real raked windscreen between straight pillars on solid
     feet, clear panel windows showing seats and steering wheel on a dark floor, chrome grille, thin
     silver bumper blades, handles, round lamps, door mirrors, an antenna, a tailgate that opens, and four wheels
     under arch bricks."""

MAX_CELLS = 96
MAX_LEVELS = 300

PLATES = {(1, 1): "3024", (2, 1): "3023", (3, 1): "3623", (4, 1): "3710", (6, 1): "3666", (8, 1): "3460",
          (10, 1): "4477", (12, 1): "60479", (2, 2): "3022", (3, 2): "3021", (4, 2): "3020", (6, 2): "3795",
          (8, 2): "3034", (10, 2): "3832", (12, 2): "2445", (14, 2): "91988", (16, 2): "4282", (4, 4): "3031",
          (6, 4): "3032", (8, 4): "3035", (10, 4): "3030", (12, 4): "3029", (6, 6): "3958", (8, 6): "3036",
          (10, 6): "3033", (12, 6): "3028", (14, 6): "3456", (16, 6): "3027", (8, 8): "41539", (16, 8): "92438"}
BRICKS = {(1, 1): "3005", (2, 1): "3004", (3, 1): "3622", (4, 1): "3010", (6, 1): "3009", (8, 1): "3008",
          (10, 1): "6111", (12, 1): "6112", (2, 2): "3003", (3, 2): "3002", (4, 2): "3001", (6, 2): "2456",
          (8, 2): "3007"}
TILES = {(1, 1): "3070b", (2, 1): "3069b", (3, 1): "63864", (4, 1): "2431", (6, 1): "6636", (8, 1): "4162",
         (2, 2): "3068b", (3, 2): "26603", (4, 2): "87079", (6, 2): "69729", (6, 6): "10202"}
TABLES = {"plate": PLATES, "brick": BRICKS, "tile": TILES}
HEIGHT = {"plate": 1, "brick": 3, "tile": 1}

# cap families: L = cells along the slope, D = plates tall, stud = keeps one studded cell behind the slope,
# widths = part id by width along the edge
CAPS = {
    "cheese": {"L": 1, "D": 2, "stud": False, "widths": {1: "54200", 2: "85984"}},
    "curve2": {"L": 2, "D": 2, "stud": False, "widths": {1: "11477", 2: "15068", 4: "88930"}},
    "curve3": {"L": 3, "D": 3, "stud": False, "widths": {1: "50950"}},
    "curve4": {"L": 4, "D": 3, "stud": False, "widths": {1: "61678", 2: "93606"}},
    "s45": {"L": 2, "D": 3, "stud": True, "widths": {1: "3040b", 2: "3039", 3: "3038", 4: "3037"}},
    "s65": {"L": 2, "D": 6, "stud": True, "widths": {1: "60481", 2: "3678b"}},
    "s75": {"L": 2, "D": 9, "stud": True, "widths": {1: "4460b", 2: "3684"}},
}
DIRS = {"front": (0, -1), "back": (0, 1), "left": (-1, 0), "right": (1, 0)}
# Curved slopes are shells: their thin edge sits on the base, and toward the tall end the underside steps up
# (measured from the part geometry). Plates of body fill the space under the tall end and carry it.
# Offsets in plates per cell, counted from the LOW end.
UNDER = {"curve2": (0, 1), "curve3": (0, 0, 1), "curve4": (0, 0, 1, 2)}
FLAT_BOTTOM = {"88930"}
# Where two rims of one family meet at the corner of a flat top, one quarter-dome piece fills the corner block: its
# surface is the rim's own curve turned through 90 degrees, so no rim stands proud of the other ("ears"). family ->
# (part, cells along each side). The part's high corner cell has its underside one plate up, like the tall end of
# the rim slopes; the outermost corner cell is outside the round edge and stays empty.
CORNERS = {"curve2": ("5852", 2), "curve3": ("76797", 3)}
CORNER_TILE = "25269"          # tile 1 x 1 quarter round: rounds off what stands under the cut-away corner of a dome
# at rot=0 the round edge of both parts faces front-right; (side sign, end sign) of the corner -> rot
CORNER_ROT = {(1, -1): 0, (1, 1): 90, (-1, 1): 180, (-1, -1): 270}


# ------------------------------------------------------------------ shape constructors
def solid(side=None, top=None, front=None, color=None, x=None, y=None, z=None, edge=None):
    return {"t": "solid", "side": side, "top": top, "front": front, "x": x, "y": y, "z": z, "color": color,
            "edge": edge}


def cylx(cy, cz, r, x0, x1, color=None):
    return {"t": "cylx", "c": (cy, cz), "r": r, "a": (x0, x1), "color": color}


def cyly(cx, cz, r, y0, y1, color=None):
    return {"t": "cyly", "c": (cx, cz), "r": r, "a": (y0, y1), "color": color}


ANCHORS = {(1, 1): ("87087", 3), (2, 1): ("11211", 3), (4, 1): ("30414", 3), (2, 2): ("22885", 5)}


def stud(name, facing, x=None, y=None, z=0, w=1, rows=1, color=None, mirror=True):
    """A brick with studs on its side, set into the surface: an anchor for hand-placed details."""
    if facing not in DIRS:
        raise BuildError(f"stud(): facing must be one of {list(DIRS)}")
    if (int(w), int(rows)) not in ANCHORS:
        raise BuildError("stud(): sizes are w=1, w=2 or w=4 with rows=1 (3 plates tall), or w=2 with rows=2 "
                         "(5 plates tall, 2 x 2 side studs)")
    return {"t": "stud", "name": str(name), "facing": facing, "x": x, "y": y, "z": z, "w": int(w), "rows": int(rows),
            "color": color, "anchor": True, "mirror": bool(mirror)}


_INSET_N = [0]


def inset(part, facing, x=None, y=None, z=0, color=None, name=None, mirror=True):
    """An exact part set into the surface as one of the wall's own pieces (door handle plate, grille brick...)."""
    if facing not in DIRS:
        raise BuildError(f"inset(): facing must be one of {list(DIRS)}")
    if name is None:
        _INSET_N[0] += 1
        name = f"inset{_INSET_N[0]}"
    return {"t": "stud", "name": str(name), "facing": facing, "x": x, "y": y, "z": z, "w": None, "rows": 1,
            "color": color, "anchor": True, "mirror": bool(mirror), "part": str(part)}


def cut(shape, walls=True):
    if not isinstance(shape, dict) or "t" not in shape:
        raise BuildError("cut(): give it a shape, e.g. cut(box(2, 0, 3, 4, 1, 6, None))")
    return dict(shape, color=None, paint=False, open=not walls)


def paint(shape, color):
    if not isinstance(shape, dict) or "t" not in shape:
        raise BuildError("paint(): give it a shape and a colour, e.g. paint(box(...), 'white')")
    if color is None:
        raise BuildError("paint(): colour missing")
    return dict(shape, color=color, paint=True)


class Roof(list):
    """What roof() returns: its solids (a list that goes into the shapes) plus where the roof is."""
    z = y0 = y1 = glass = None


def roof(front=None, back=None, x=None, y=None, z=None, color=None, rail=None, edge=2):
    """The roof of a cabin, laid flush on its frame: a rail of one plate in the body colour that runs right round
    the top of the cabin and over the tops of the screens, and on it the roof panel, 2 plates thick, with its own
    rounded rim. front / back are the screens it joins (their header strips meet the rail); where the cabin ends in
    an upright wall give that end with y=(y0, y1) (None = take that end from the screen)."""
    def is_screen(s_):
        return isinstance(s_, dict) and s_.get("t") == "screen"
    for s_ in (front, back):
        if s_ is not None and not is_screen(s_):
            raise BuildError("roof(): front and back are the screens it joins - roof(ws, rs, x=(1, W - 1), "
                             "color=...), or None with y=(y0, y1) for an end without a raked screen")
    if x is None or len(x) != 2:
        raise BuildError("roof(): give x=(x0, x1), the width of the cabin it lies on")
    if color is None:
        raise BuildError("roof(): colour missing")
    scr = [s_ for s_ in (front, back) if s_ is not None]
    if z is None:
        if not scr:
            raise BuildError("roof(): give z, the height of the top of the roof")
        z = max(int(s_["roof_z"]) for s_ in scr)
    z = int(z)

    ya = y[0] if y is not None else None
    yb = y[1] if y is not None else None
    if ya is None and front is not None:
        ya = _fit.roof_end(front, z - 3)                       # the row in which the pillar reaches the roof
    if yb is None and back is not None:
        yb = _fit.roof_end(back, z - 3)
    if ya is None or yb is None:
        raise BuildError("roof(): where there is no screen give that end of the roof with y=(y0, y1) (None for an "
                         "end that a screen gives)")
    ya, yb = int(ya), int(yb)
    if yb - ya < 2:
        raise BuildError(f"roof(): the roof would be only {yb - ya} studs long (from y={ya} to y={yb}) - stand the "
                         f"screens more upright or further apart")
    edge = min(2, max(0, int(edge)))                           # the panel is 2 plates thick: no deeper rim fits
    out = Roof()
    if rail is not None:
        out.append(solid(x=tuple(x), y=(ya, yb), z=(z - 3, z - 2), color=rail))
        out.append(solid(x=tuple(x), y=(ya, yb), z=(z - 2, z), color=color, edge=edge))
    else:
        out.append(solid(x=tuple(x), y=(ya, yb), z=(z - 3, z), color=color, edge=edge))
    out.z, out.y0, out.y1 = z, ya, yb
    out.glass = (ya + (1 if front is not None else 0), yb - (1 if back is not None else 0))
    return out


def arc(cx, cy, rx, ry, a0, a1, n=8):
    n = max(1, int(n))
    out = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        out.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return out


def rounded(points, r=1.0, n=3):
    """Round every corner of a closed outline with radius about r (in the outline's own units of the first axis)."""
    pts = [tuple(map(float, p)) for p in points]
    m = len(pts)
    if m < 3:
        return pts
    out = []
    for i in range(m):
        p0, p1, p2 = np.array(pts[i - 1]), np.array(pts[i]), np.array(pts[(i + 1) % m])
        a, b = p0 - p1, p2 - p1
        la, lb = float(np.hypot(*a)), float(np.hypot(*b))
        if la < 1e-9 or lb < 1e-9:
            out.append(tuple(p1))
            continue
        t = min(r, la / 2, lb / 2)
        s, e = p1 + a / la * t, p1 + b / lb * t
        for k in range(n + 1):
            u = k / n
            q = (1 - u) ** 2 * s + 2 * (1 - u) * u * p1 + u ** 2 * e
            out.append((float(q[0]), float(q[1])))
    return out


# ------------------------------------------------------------------ rasterising
def _poly(pts, what):
    try:
        arr = np.array([[float(p[0]), float(p[1])] for p in pts], dtype=float)
    except Exception:
        raise BuildError(f"solid(): {what} must be a list of (a, b) number pairs")
    if len(arr) < 3:
        raise BuildError(f"solid(): {what} needs at least 3 points")
    if not np.isfinite(arr).all():
        raise BuildError(f"solid(): {what} contains a value that is not a number")
    return arr


def _poly_mask(arr, us, vs):
    """Even-odd point-in-polygon for the grid us x vs -> bool (len(us), len(vs))."""
    U, V = us[:, None], vs[None, :]
    inside = np.zeros((len(us), len(vs)), dtype=bool)
    n = len(arr)
    for a in range(n):
        x1, y1 = arr[a]
        x2, y2 = arr[(a + 1) % n]
        if y1 == y2:
            continue
        cond = (y1 > V) != (y2 > V)
        xi = (x2 - x1) * (V - y1) / (y2 - y1) + x1
        inside ^= cond & (U < xi)
    return inside


def _rng(v, what):
    if v is None:
        return None
    try:
        a, b = float(v[0]), float(v[1])
    except Exception:
        raise BuildError(f"solid(): {what} must be a pair (low, high)")
    return (min(a, b), max(a, b))


def _mask(s, xs, ys, zs):
    """Boolean grid (len(xs), len(ys), len(zs)) of one shape; xs, ys in studs, zs in plates (sample points)."""
    t = s["t"]
    shape = (len(xs), len(ys), len(zs))
    if t == "solid":
        m = np.ones(shape, dtype=bool)
        if s.get("side") is not None:
            m &= _poly_mask(_poly(s["side"], "side"), ys, zs)[None, :, :]
        if s.get("top") is not None:
            m &= _poly_mask(_poly(s["top"], "top"), xs, ys)[:, :, None]
        if s.get("front") is not None:
            m &= _poly_mask(_poly(s["front"], "front"), xs, zs)[:, None, :]
        for key, ax, sl in (("x", xs, (slice(None), None, None)), ("y", ys, (None, slice(None), None)),
                            ("z", zs, (None, None, slice(None)))):
            r = _rng(s.get(key), key)
            if r:
                m &= ((ax >= r[0]) & (ax <= r[1]))[sl]
        return m
    if t == "cylx":
        cy, cz = float(s["c"][0]), float(s["c"][1])
        r = max(float(s["r"]), 0.05)
        x0, x1 = sorted((float(s["a"][0]), float(s["a"][1])))
        disc = (ys[:, None] - cy) ** 2 + ((zs[None, :] - cz) * 0.4) ** 2 <= r * r
        return disc[None, :, :] & ((xs >= x0) & (xs <= x1))[:, None, None]
    if t == "cyly":
        cx, cz = float(s["c"][0]), float(s["c"][1])
        r = max(float(s["r"]), 0.05)
        y0, y1 = sorted((float(s["a"][0]), float(s["a"][1])))
        disc = (xs[:, None] - cx) ** 2 + ((zs[None, :] - cz) * 0.4) ** 2 <= r * r
        return disc[:, None, :] & ((ys >= y0) & (ys <= y1))[None, :, None]
    if t == "tyre":
        # every sample cell that comes within r of the axle line (cells are boxes, not points)
        cy, cz = float(s["c"][0]), float(s["c"][1])
        r = float(s["r"])
        x0, x1 = sorted((float(s["a"][0]), float(s["a"][1])))
        hy = abs(float(ys[1] - ys[0])) / 2 if len(ys) > 1 else 0.5
        hz = abs(float(zs[1] - zs[0])) / 2 if len(zs) > 1 else 0.5
        dy = np.maximum(np.abs(ys - cy) - hy, 0.0)[:, None]
        dz = (np.maximum(np.abs(zs - cz) - hz, 0.0) * 0.4)[None, :]
        disc = dy ** 2 + dz ** 2 < r * r
        return disc[None, :, :] & ((xs >= x0) & (xs <= x1))[:, None, None]
    X, Y, Z = xs[:, None, None], ys[None, :, None], zs[None, None, :]
    if t == "limb":
        X, Y, Z = np.broadcast_arrays(X, Y, Z)
    return np.broadcast_to(_sc._inside(s, X, Y, Z), shape)


def _extent(s):
    t = s["t"]
    if t == "solid":
        lo, hi = [None] * 3, [None] * 3

        def see(ax, a, b):
            lo[ax] = a if lo[ax] is None else max(lo[ax], a)
            hi[ax] = b if hi[ax] is None else min(hi[ax], b)
        if s.get("side") is not None:
            p = _poly(s["side"], "side")
            see(1, p[:, 0].min(), p[:, 0].max())
            see(2, p[:, 1].min(), p[:, 1].max())
        if s.get("top") is not None:
            p = _poly(s["top"], "top")
            see(0, p[:, 0].min(), p[:, 0].max())
            see(1, p[:, 1].min(), p[:, 1].max())
        if s.get("front") is not None:
            p = _poly(s["front"], "front")
            see(0, p[:, 0].min(), p[:, 0].max())
            see(2, p[:, 1].min(), p[:, 1].max())
        for ax, key in enumerate(("x", "y", "z")):
            r = _rng(s.get(key), key)
            if r:
                see(ax, r[0], r[1])
        for ax, key in enumerate(("x", "y", "z")):
            if lo[ax] is None:
                need = {"x": "top= or front= or x=(x0, x1)", "y": "side= or top= or y=(y0, y1)",
                        "z": "side= or front= or z=(z0, z1)"}[key]
                raise BuildError(f"solid(): nothing limits the {key} direction; add {need}")
        return tuple(lo), tuple(hi)
    if t == "cylx":
        cy, cz = s["c"]
        r = s["r"]
        x0, x1 = sorted(s["a"])
        return (x0, cy - r, cz - r * 2.5), (x1, cy + r, cz + r * 2.5)
    if t == "cyly":
        cx, cz = s["c"]
        r = s["r"]
        y0, y1 = sorted(s["a"])
        return (cx - r, y0, cz - r * 2.5), (cx + r, y1, cz + r * 2.5)
    if t == "tyre":
        cy, cz = s["c"]
        r = s["r"] + 1.0
        x0, x1 = sorted(s["a"])
        return (x0, cy - r, cz - r * 2.5), (x1, cy + r, cz + r * 2.5)
    return _sc._extent(s)


def _mirror(s, mx):
    t = s["t"]
    if t == "solid":
        m = dict(s)
        if s.get("top") is not None:
            m["top"] = [(2 * mx - p[0], p[1]) for p in s["top"]]
        if s.get("front") is not None:
            m["front"] = [(2 * mx - p[0], p[1]) for p in s["front"]]
        if s.get("x") is not None:
            m["x"] = (2 * mx - s["x"][1], 2 * mx - s["x"][0])
        return m
    if t in ("cylx", "tyre"):
        return dict(s, a=(2 * mx - s["a"][1], 2 * mx - s["a"][0]))
    if t == "cyly":
        return dict(s, c=(2 * mx - s["c"][0], s["c"][1]))
    return _sc._mirror_shape(s, mx)


def _is_trans(code: int) -> bool:
    try:
        from .ldraw import colours
        c = colours().get(int(code))
        return bool(c and getattr(c, "finish", "") == "transparent") or bool(c and getattr(c, "alpha", 255) < 255)
    except Exception:
        return int(code) in (33, 34, 35, 36, 37, 40, 41, 42, 43, 44, 45, 46, 47, 52, 54, 57)


# ------------------------------------------------------------------ tiling
def _integral(A):
    I = np.zeros((A.shape[0] + 1, A.shape[1] + 1), dtype=np.int64)
    I[1:, 1:] = np.cumsum(np.cumsum(A.astype(np.int64), axis=0), axis=1)
    return I


def _win(I, w, d):
    """Sum of every w x d window of the array whose integral image is I -> (nx - w + 1, ny - d + 1)."""
    return I[w:, d:] - I[:-w, d:] - I[w:, :-d] + I[:-w, :-d]


def _tile_layer(mask, table, below, prefer_x):
    """Cover the True cells of a 2-D mask with rectangles from the size table, biggest first. A piece that crosses
    a seam of the layer below scores higher than one lying on a single piece, which staggers the seams.
    below: 2-D int array of the piece id under each cell (-1 none). Returns [(x, y, w, d)]."""
    rem = mask.copy()
    out = []
    if not rem.any():
        return out
    nx, ny = rem.shape
    has = below >= 0
    sx = np.zeros((nx, ny), dtype=bool)                      # seam between x and x + 1
    sx[:-1, :] = (below[:-1, :] != below[1:, :]) & has[:-1, :] & has[1:, :]
    sy = np.zeros((nx, ny), dtype=bool)
    sy[:, :-1] = (below[:, :-1] != below[:, 1:]) & has[:, :-1] & has[:, 1:]
    Isx, Isy, Ih = _integral(sx), _integral(sy), _integral(has)
    sizes = sorted({(w, d) for (L, S) in table for (w, d) in ((L, S), (S, L)) if w <= nx and d <= ny},
                   key=lambda t: (-(t[0] * t[1]), t))
    while True:
        I = _integral(rem)
        total = int(I[-1, -1])
        if total == 0:
            break
        best = None
        alive = []
        for (w, d) in sizes:
            area = w * d
            if area > total:
                continue
            full = _win(I, w, d) == area
            if not full.any():
                continue                                     # never fits again: rem only shrinks
            alive.append((w, d))
            if best is not None and area * 1.25 < best[0]:
                continue
            sup = _win(Ih, w, d) > 0
            seams = np.zeros(full.shape, dtype=np.int64)
            if w > 1:
                seams += _win(Isx, w - 1, d)[:full.shape[0], :]
            if d > 1:
                seams += _win(Isy, w, d - 1)[:, :full.shape[1]]
            factor = np.where(seams > 0, 1.15, np.where(sup, 0.6, 1.0))
            score = area * factor
            if w != d and (w > d) == prefer_x:
                score = score * 1.03
            # flush against the edge of what is left: fewer stranded single cells
            pad = np.pad(rem, 1, constant_values=False)
            Ip = _integral(pad)
            fx, fy = full.shape
            left = _win(Ip, 1, d)[0:fx, 1:1 + fy] == 0
            right = _win(Ip, 1, d)[w + 1:w + 1 + fx, 1:1 + fy] == 0
            front = _win(Ip, w, 1)[1:1 + fx, 0:fy] == 0
            back = _win(Ip, w, 1)[1:1 + fx, d + 1:d + 1 + fy] == 0
            score = score + 0.08 * (left.astype(float) + right + front + back)
            score = np.where(full, score, -1.0)
            idx = int(np.argmax(score))
            val = float(score.flat[idx])
            if best is None or val > best[0] + 1e-9:
                x, y = np.unravel_index(idx, score.shape)
                best = (val, int(x), int(y), w, d)
        sizes = alive
        _, x, y, w, d = best
        rem[x:x + w, y:y + d] = False
        out.append((x, y, w, d))
    return out


def _merge_singles(rects, table, parity):
    """Give lone 1 x 1 pieces a partner: two neighbouring singles become a 1 x 2; a single beside the end of a
    straight run takes that end cell (the run is re-cut), which side it takes alternating with the layer so that
    stepped corners weave together. Never increases the number of pieces."""
    lengths = sorted({L for (L, S) in table if S == 1})
    if 2 not in lengths:
        return rects
    rects = list(rects)
    for _ in range(400):
        owner = {}
        for i, (x, y, w, d) in enumerate(rects):
            for c in _rect_cells(x, y, w, d):
                owner[c] = i
        changed = False
        order = ((1, 0), (-1, 0), (0, 1), (0, -1)) if parity % 2 == 0 else ((0, 1), (0, -1), (1, 0), (-1, 0))
        for i, (x, y, w, d) in enumerate(rects):
            if w != 1 or d != 1:
                continue
            c = (x, y)
            for dx, dy in order:
                e = (x + dx, y + dy)
                j = owner.get(e)
                if j is None or j == i:
                    continue
                ex, ey, ew, ed = rects[j]
                if ew == 1 and ed == 1:                       # two singles
                    rects[i] = (min(x, ex), min(y, ey), abs(dx) + 1, abs(dy) + 1)
                    rects[j] = None
                    changed = True
                    break
                if ew != 1 and ed != 1:
                    continue
                along_x = ew > 1
                if along_x == (dx != 0):
                    continue                                 # collinear: the tiler already did its best
                # the whole straight run through piece j
                run = [j]
                cells_run = set(_rect_cells(ex, ey, ew, ed))
                for sgn in (-1, 1):
                    cur = (ex + (ew if sgn > 0 else -1), ey) if along_x else (ex, ey + (ed if sgn > 0 else -1))
                    while True:
                        q = owner.get(cur)
                        if q is None or q in run or rects[q] is None:
                            break
                        qx, qy, qw, qd = rects[q]
                        if (qd != 1 or qy != ey) if along_x else (qw != 1 or qx != ex):
                            break
                        run.append(q)
                        cells_run |= set(_rect_cells(qx, qy, qw, qd))
                        cur = (qx + (qw if sgn > 0 else -1), qy) if along_x else (qx, qy + (qd if sgn > 0 else -1))
                line = sorted(v[0] if along_x else v[1] for v in cells_run)
                pos = e[0] if along_x else e[1]
                segs = [[v for v in line if v < pos], [v for v in line if v > pos]]
                fresh = []
                ok = True
                for seg in segs:
                    if not seg:
                        continue
                    cut = _split_len(len(seg), lengths)
                    if cut is None:
                        ok = False
                        break
                    if parity % 2:
                        cut = cut[::-1]
                    at = seg[0]
                    for L in cut:
                        fresh.append((at, ey, L, 1) if along_x else (ex, at, 1, L))
                        at += L
                if not ok or len(fresh) + 1 > len(run) + 1:
                    continue
                for q in run:
                    rects[q] = None
                rects[i] = (min(x, e[0]), min(y, e[1]), abs(dx) + 1, abs(dy) + 1)
                rects.extend(fresh)
                changed = True
                break
            if changed:
                break
        rects = [r for r in rects if r is not None]
        if not changed:
            break
    return rects


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        p = self.p
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def _components(specs, anchored_ids):
    """Stud connectivity between specs. Returns (root per spec, main root)."""
    n = len(specs)
    uf = _UF(n + 1)
    top = {}
    for idx, s in enumerate(specs):
        zt = s["z"] + s["h"]
        for c in s["tops"]:
            top[(c[0], c[1], zt)] = idx
    for idx, s in enumerate(specs):
        for c in (s.get("bottoms") or [(c[0], c[1], s["z"]) for c in s["cells"]]):
            j = top.get((c[0], c[1], c[2]))
            if j is not None:
                uf.union(idx, j)
    for idx in anchored_ids:
        uf.union(idx, n)
    roots = [uf.find(i) for i in range(n)]
    if anchored_ids:
        main = uf.find(n)
    else:
        count = {}
        for i, r in enumerate(roots):
            count[r] = count.get(r, 0) + len(specs[i]["cells"])
        main = max(count, key=count.get) if count else None
    return roots, main


def _rect_cells(x, y, w, d):
    return [(x + i, y + j) for i in range(w) for j in range(d)]


def _split_len(n, lengths):
    """Cut a run of n cells into allowed lengths, fewest pieces first."""
    lengths = sorted(lengths, reverse=True)
    best = {0: []}
    for i in range(1, n + 1):
        cand = None
        for L in lengths:
            if L <= i and (i - L) in best:
                c = best[i - L] + [L]
                if cand is None or len(c) < len(cand):
                    cand = c
        if cand is not None:
            best[i] = cand
    return best.get(n)


def _fuse(specs):
    """Three plates of the same outline and colour stacked on each other are one brick."""
    stacks = {}
    for i, t in enumerate(specs):
        if t["kind"] == "plate":
            stacks.setdefault((t["rect"], t["col"]), {})[t["z"]] = i
    gone = set()
    out = []
    for (rect, col), by_z in stacks.items():
        if (max(rect[2], rect[3]), min(rect[2], rect[3])) not in BRICKS:
            continue
        zs = sorted(by_z)
        k = 0
        while k + 2 < len(zs):
            if zs[k + 1] == zs[k] + 1 and zs[k + 2] == zs[k] + 2:
                first = specs[by_z[zs[k]]]
                out.append(dict(first, kind="brick", h=3))
                gone.update(by_z[zs[k + q]] for q in range(3))
                k += 3
            else:
                k += 1
    return [t for i, t in enumerate(specs) if i not in gone] + out


def _retile(cells, table):
    """Greedy rectangles over a small set of cells -> [(x, y, w, d)]."""
    if not cells:
        return []
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    x0, y0 = min(xs), min(ys)
    mask = np.zeros((max(xs) - x0 + 1, max(ys) - y0 + 1), dtype=bool)
    for c in cells:
        mask[c[0] - x0, c[1] - y0] = True
    below = np.full(mask.shape, -1, dtype=int)
    return [(x + x0, y + y0, w, d) for (x, y, w, d) in _tile_layer(mask, table, below, prefer_x=mask.shape[0] >= mask.shape[1])]


def _interlock(specs, anchored_ids, max_tries=1500, budget=10.0):
    """Re-cut neighbouring pieces of one layer so that loose groups get a piece reaching into the main body. Greedy:
    a change is kept only if it lowers the number of loose pieces."""
    import time
    t0 = time.time()
    tries = 0
    anchored = {id(specs[i]) for i in anchored_ids}

    def anch(sp):
        return [i for i, t in enumerate(sp) if id(t) in anchored]
    while tries < max_tries and time.time() - t0 < budget:
        roots, main = _components(specs, anch(specs))
        nloose = sum(1 for r in roots if r != main)
        if not nloose:
            break
        cellmap = {}
        for i, t in enumerate(specs):
            if t["kind"] != "cap":
                for c in t["cells"]:
                    cellmap[(c[0], c[1], t["z"], t["kind"])] = i
        cands = []
        for i, t in enumerate(specs):
            if roots[i] == main or t["kind"] == "cap":
                continue
            for c in t["cells"]:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nbc = (c[0] + dx, c[1] + dy)
                    j = cellmap.get((nbc[0], nbc[1], t["z"], t["kind"]))
                    if j is None or roots[j] == roots[i]:
                        continue
                    q = specs[j]
                    if q["col"] != t["col"]:
                        continue
                    rank = (0 if roots[j] == main else 1, len(t["cells"]) + len(q["cells"]))
                    cands.append((rank, i, c, j, nbc))
        cands.sort(key=lambda v: v[0])
        improved = False
        # first choice: grow a loose rectangle by one row into its neighbours, so that the same piece also sits on
        # (or under) something the neighbours were holding
        for i, t in enumerate(specs):
            if improved:
                break
            if roots[i] == main or t["kind"] == "cap" or "rect" not in t:
                continue
            x, y, w, d = t["rect"]
            table = TABLES[t["kind"]]
            for (sx, sy, sw, sd, nx_, ny_, nw, nd) in ((x + w, y, 1, d, x, y, w + 1, d), (x - 1, y, 1, d, x - 1, y, w + 1, d),
                                                     (x, y + d, w, 1, x, y, w, d + 1), (x, y - 1, w, 1, x, y - 1, w, d + 1)):
                if (max(nw, nd), min(nw, nd)) not in table:
                    continue
                strip = _rect_cells(sx, sy, sw, sd)
                owners = {cellmap.get((c[0], c[1], t["z"], t["kind"])) for c in strip}
                if None in owners or any(specs[j]["col"] != t["col"] or roots[j] == roots[i] for j in owners):
                    continue
                tries += 1
                grown = _rect_cells(nx_, ny_, nw, nd)
                fresh = [dict(t, cells=grown, rect=(nx_, ny_, nw, nd), tops=[] if t["kind"] == "tile" else grown)]
                for j in owners:
                    rest = set(specs[j]["cells"]) - set(strip)
                    for (rx, ry, rw, rd) in _retile(rest, table):
                        cl = _rect_cells(rx, ry, rw, rd)
                        fresh.append(dict(specs[j], cells=cl, rect=(rx, ry, rw, rd),
                                          tops=[] if specs[j]["kind"] == "tile" else cl))
                gone = set(owners) | {i}
                trial = [q for k, q in enumerate(specs) if k not in gone] + fresh
                if any(id(specs[k]) in anchored for k in gone):
                    anchored |= {id(f) for f in fresh}
                r2, m2 = _components(trial, anch(trial))
                if sum(1 for r in r2 if r != m2) < nloose:
                    specs = trial
                    improved = True
                    break
        if improved:
            continue
        seen = set()
        for rank, i, c, j, nbc in cands[:80]:
            if (i, j, c[0] == nbc[0]) in seen:
                continue
            seen.add((i, j, c[0] == nbc[0]))
            tries += 1
            P, Q = specs[i], specs[j]
            table = TABLES[P["kind"]]
            x, y = min(c[0], nbc[0]), min(c[1], nbc[1])
            w, d = abs(c[0] - nbc[0]) + 1, abs(c[1] - nbc[1]) + 1
            # grow the bridging piece along the seam while both rows continue
            pc, qc = set(P["cells"]), set(Q["cells"])
            if w == 2:
                while (x, y + d) in pc | qc and (x + 1, y + d) in pc | qc and (max(d + 1, 2), 2) in table:
                    d += 1
                while (x, y - 1) in pc | qc and (x + 1, y - 1) in pc | qc and (max(d + 1, 2), 2) in table:
                    y -= 1
                    d += 1
            else:
                while (x + w, y) in pc | qc and (x + w, y + 1) in pc | qc and (max(w + 1, 2), 2) in table:
                    w += 1
                while (x - 1, y) in pc | qc and (x - 1, y + 1) in pc | qc and (max(w + 1, 2), 2) in table:
                    x -= 1
                    w += 1
            if (max(w, d), min(w, d)) not in table:
                continue
            bridge = set(_rect_cells(x, y, w, d))
            fresh = [dict(P, cells=sorted(bridge), rect=(x, y, w, d),
                          tops=[] if P["kind"] == "tile" else sorted(bridge))]
            for src in (P, Q):
                rest = set(src["cells"]) - bridge
                for (rx, ry, rw, rd) in _retile(rest, table):
                    cl = _rect_cells(rx, ry, rw, rd)
                    fresh.append(dict(src, cells=cl, rect=(rx, ry, rw, rd), tops=[] if src["kind"] == "tile" else cl))
            trial = [t for k, t in enumerate(specs) if k not in (i, j)] + fresh
            if id(P) in anchored or id(Q) in anchored:
                anchored |= {id(f) for f in fresh}
            r2, m2 = _components(trial, anch(trial))
            n2 = sum(1 for r in r2 if r != m2)
            if n2 < nloose:
                specs = trial
                improved = True
                break
            if tries >= max_tries:
                break
        if not improved:
            break
    return specs, anch(specs)


def shell_doc() -> str:
    from .wheels import doc as wheel_doc
    from .kit import DOC as kit_doc
    return SHELL_DOC % (wheel_doc() + "\n" + kit_doc)


# ------------------------------------------------------------------ the result object
class Shell:
    def __init__(self, parts, filled, colour, origin, info):
        self.parts = parts
        self._f = filled                 # bool (nx, ny, nz): outer solid including caps
        self._c = colour
        self._o = origin
        self.info = info
        f = np.argwhere(filled)
        if len(f):
            lo, hi = f.min(axis=0), f.max(axis=0) + 1
            self.bounds = (tuple(int(v) for v in lo + origin), tuple(int(v) for v in hi + origin))
        else:
            self.bounds = ((0, 0, 0), (0, 0, 0))

    def __repr__(self):
        (x0, y0, z0), (x1, y1, z1) = self.bounds
        return f"<Shell {len(self.parts)} parts, x {x0}..{x1}, y {y0}..{y1}, z {z0}..{z1}>"

    def _colm(self, x, y):
        i, j = int(math.floor(x)) - self._o[0], int(math.floor(y)) - self._o[1]
        if 0 <= i < self._f.shape[0] and 0 <= j < self._f.shape[1]:
            return self._f[i, j, :]
        return None

    def top(self, x, y):
        c = self._colm(x, y)
        if c is None or not c.any():
            return None
        return int(np.nonzero(c)[0].max()) + 1 + self._o[2]

    def bottom(self, x, y):
        c = self._colm(x, y)
        if c is None or not c.any():
            return None
        return int(np.nonzero(c)[0].min()) + self._o[2]

    def surface(self, direction, a, z):
        if direction not in DIRS:
            raise BuildError(f"surface(): direction must be one of {list(DIRS)}")
        k = int(math.floor(z)) - self._o[2]
        if not (0 <= k < self._f.shape[2]):
            return None
        if direction in ("front", "back"):
            i = int(math.floor(a)) - self._o[0]
            if not (0 <= i < self._f.shape[0]):
                return None
            line = np.nonzero(self._f[i, :, k])[0]
            if not len(line):
                return None
            return int(line.min()) + self._o[1] if direction == "front" else int(line.max()) + 1 + self._o[1]
        j = int(math.floor(a)) - self._o[1]
        if not (0 <= j < self._f.shape[1]):
            return None
        line = np.nonzero(self._f[:, j, k])[0]
        if not len(line):
            return None
        return int(line.min()) + self._o[0] if direction == "left" else int(line.max()) + 1 + self._o[0]

    def _occupancy(self):
        """Grid of the cells the body's own parts fill (studs not counted)."""
        if getattr(self, "_occ", None) is None:
            nx, ny, nz = self._f.shape
            occ = np.zeros((nx, ny, nz + 2), dtype=bool)
            ox, oy, oz = self._o
            for p in self.parts:
                x0, y0, z0, x1, y1, z1 = p.bounds
                has_studs = bool(p.info.get("top_studs"))
                i0, i1 = int(math.floor(x0 + 0.26)) - ox, int(math.ceil(x1 - 0.26)) - ox
                j0, j1 = int(math.floor(y0 + 0.26)) - oy, int(math.ceil(y1 - 0.26)) - oy
                k0 = int(math.floor(z0 + 0.3)) - oz
                k1 = int(math.ceil(z1 - (0.55 if has_studs else 0.3))) - oz
                occ[max(i0, 0):max(i1, 0), max(j0, 0):max(j1, 0), max(k0, 0):max(k1, 0)] = True
            self._occ = occ
        return self._occ

    def room(self, x0, y0, x1, y1):
        """Free space inside the body over the plan rectangle x0..x1, y0..y1: (floor, ceiling) in plates - parts
        standing at z = floor have body right under every cell, and nothing of the body is in the way below
        z = ceiling. None if some cell of the rectangle has no free space with a floor under it."""
        occ = self._occupancy()
        ox, oy, oz = self._o
        nx, ny, nzz = occ.shape
        floors, ceils = [], []
        for i in range(int(math.floor(x0)) - ox, int(math.ceil(x1)) - ox):
            for j in range(int(math.floor(y0)) - oy, int(math.ceil(y1)) - oy):
                if not (0 <= i < nx and 0 <= j < ny):
                    return None
                col = occ[i, j]
                best = None
                k = 0
                while k < nzz:
                    if col[k] or k == 0 or not col[k - 1]:
                        k += 1
                        continue
                    e = k
                    while e < nzz and not col[e]:
                        e += 1
                    if e < nzz and (best is None or e - k > best[1] - best[0]):   # a roof above: inside the body
                        best = (k, e)
                    k = e
                if best is None:
                    return None
                floors.append(best[0])
                ceils.append(best[1])
        if not floors or max(floors) >= min(ceils):
            return None
        return (max(floors) + oz, min(ceils) + oz)

    def free(self, x0, y0, z0, x1, y1, z1):
        """True if none of the body's own parts is inside the box (studs and plates; fractions widen it to whole
        cells). Space outside the body's grid counts as taken."""
        occ = self._occupancy()
        ox, oy, oz = self._o
        i0, i1 = int(math.floor(x0 + 1e-6)) - ox, int(math.ceil(x1 - 1e-6)) - ox
        j0, j1 = int(math.floor(y0 + 1e-6)) - oy, int(math.ceil(y1 - 1e-6)) - oy
        k0, k1 = int(math.floor(z0 + 1e-6)) - oz, int(math.ceil(z1 - 1e-6)) - oz
        nx, ny, nzz = occ.shape
        if i0 < 0 or j0 < 0 or k0 < 0 or i1 > nx or j1 > ny or k1 > nzz or i0 >= i1 or j0 >= j1 or k0 >= k1:
            return False
        return not occ[i0:i1, j0:j1, k0:k1].any()

    def stands(self, x0, y0, x1, y1, z):
        """Share (0..1) of the cells of the plan rectangle that have a part of the body right under z - studs for
        a part placed at z to stand on."""
        occ = self._occupancy()
        ox, oy, oz = self._o
        i0, i1 = int(math.floor(x0 + 1e-6)) - ox, int(math.ceil(x1 - 1e-6)) - ox
        j0, j1 = int(math.floor(y0 + 1e-6)) - oy, int(math.ceil(y1 - 1e-6)) - oy
        k = int(round(z)) - oz - 1
        nx, ny, nzz = occ.shape
        if i0 < 0 or j0 < 0 or k < 0 or i1 > nx or j1 > ny or k >= nzz or i0 >= i1 or j0 >= j1:
            return 0.0
        return float(occ[i0:i1, j0:j1, k].mean())

    def cabin(self, height=10):
        """The largest free plan rectangle inside the body with a level floor and at least `height` plates of
        headroom: (x0, y0, x1, y1, floor). Interior parts placed at z = floor anywhere inside it stand on studs
        and touch nothing of the body. None if there is no such space."""
        occ = self._occupancy()
        ox, oy, oz = self._o
        nx, ny, nzz = occ.shape
        span = {}
        for i in range(nx):
            for j in range(ny):
                col = occ[i, j]
                best = None
                k = 1
                while k < nzz:
                    if col[k] or not col[k - 1]:
                        k += 1
                        continue
                    e = k
                    while e < nzz and not col[e]:
                        e += 1
                    if e < nzz and e - k >= height and (best is None or e - k > best[1] - best[0]):
                        best = (k, e)
                    k = e
                if best is not None:
                    span[(i, j)] = best
        if not span:
            return None
        levels = {}
        for (k, e) in span.values():
            levels[k] = levels.get(k, 0) + 1
        fl = max(levels, key=lambda k: (levels[k], -k))
        ok = np.zeros((nx, ny), dtype=bool)
        for (i, j), (k, e) in span.items():
            ok[i, j] = k == fl
        # largest rectangle of free columns (histogram method)
        best, heights = None, [0] * ny
        for i in range(nx):
            for j in range(ny):
                heights[j] = heights[j] + 1 if ok[i, j] else 0
            stack = []
            for j in range(ny + 1):
                h = heights[j] if j < ny else 0
                start = j
                while stack and stack[-1][1] >= h:
                    j0, h0 = stack.pop()
                    area = h0 * (j - j0)
                    if h0 and (best is None or area > best[0]):
                        best = (area, i - h0 + 1, j0, i + 1, j)
                    start = j0
                stack.append((start, h))
        if best is None:
            return None
        _, i0, j0, i1, j1 = best
        return (i0 + ox, j0 + oy, i1 + ox, j1 + oy, fl + oz)

    def rows(self, z):
        k = int(math.floor(z)) - self._o[2]
        if not (0 <= k < self._f.shape[2]):
            return "(empty)"
        g = self._f[:, :, k]
        out = [f"z={int(math.floor(z))}: x from {self._o[0]}, y from {self._o[1]} (top row = back)"]
        for j in range(g.shape[1] - 1, -1, -1):
            out.append("".join("#" if g[i, j] else "." for i in range(g.shape[0])))
        return "\n".join(out)

    def profile(self, view="side"):
        """The silhouette as text: 'side' (front of the model at the left, one row per 2 plates), 'front', 'top'."""
        f = self._f
        if view == "side":
            g = f.any(axis=0)                                  # (ny, nz)
            rows = []
            for k in range(g.shape[1] - 1, -1, -2):
                a = g[:, k] | (g[:, k - 1] if k - 1 >= 0 else False)
                rows.append(f"{k + self._o[2]:>3} " + "".join("#" if v else "." for v in a))
            head = f"side view: y from {self._o[1]} (front, left) to {self._o[1] + g.shape[0]}; z at the left"
            return "\n".join([head] + rows)
        if view == "front":
            g = f.any(axis=1)                                  # (nx, nz)
            rows = []
            for k in range(g.shape[1] - 1, -1, -2):
                a = g[:, k] | (g[:, k - 1] if k - 1 >= 0 else False)
                rows.append(f"{k + self._o[2]:>3} " + "".join("#" if v else "." for v in a))
            head = f"front view: x from {self._o[0]} to {self._o[0] + g.shape[0]}; z at the left"
            return "\n".join([head] + rows)
        if view == "top":
            g = f.any(axis=2)                                  # (nx, ny)
            rows = [f"{j + self._o[1]:>3} " + "".join("#" if g[i, j] else "." for i in range(g.shape[0]))
                    for j in range(g.shape[1] - 1, -1, -1)]
            head = f"top view: x from {self._o[0]}; y at the left (front at the bottom)"
            return "\n".join([head] + rows)
        raise BuildError("profile(): view must be 'side', 'front' or 'top'")

    def report(self):
        (x0, y0, z0), (x1, y1, z1) = self.bounds
        i = self.info
        return (f"shell: {len(self.parts)} parts ({i['bricks']} bricks, {i['plates']} plates, {i['tiles']} tiles, "
                f"{i['caps']} slopes); x {x0}..{x1} ({x1 - x0} studs), y {y0}..{y1} ({y1 - y0} studs), z {z0}..{z1} "
                f"({z1 - z0} plates = {(z1 - z0) / 3:.1f} bricks)" + (f"; {i['loose']} loose pieces" if i["loose"]
                                                                       else ""))


# ------------------------------------------------------------------ the builder
FINE_BUDGET = 6_000_000
DEBUG = None


def _family(m):
    """Slope family for a surface that falls m plates per stud."""
    if m < 0.5:
        return None
    if m < 1.4:
        return "curve2"
    if m < 2.5:
        return "cheese"
    if m < 4.5:
        return "s45"
    if m < 7.5:
        return "s65"
    if m < 16:
        return "s75"
    return None


def shell(frame, shapes, wall=1, skin=2, mirror_x=None, finish="smooth", studs=None, edge=2, hollow=True,
          inside=None):
    b = frame.b
    if isinstance(shapes, dict):
        shapes = [shapes]

    def flat(items):
        for it in items:
            if isinstance(it, (list, tuple)):
                yield from flat(it)
            elif it is not None:
                yield it
    shapes = list(flat(shapes))
    for s in shapes:
        if not isinstance(s, dict) or "t" not in s:
            raise BuildError("shell(): shapes must be made with solid(), box(), ball(), cyl(), cone(), limb(), cylx(), "
                             "cyly(), cut() or paint()")
    if finish not in ("smooth", "studs", "raw"):
        raise BuildError("shell(): finish must be 'smooth', 'studs' or 'raw'")
    wall = max(1, int(wall))
    skin = max(1, int(skin))
    edge = min(4, max(0, int(edge)))
    edge_default = edge
    anchors = [dict(s) for s in shapes if s.get("anchor")]
    for a in anchors:
        if a.get("part"):
            pin_ = b.info(a["part"])
            if abs(min(pin_["w"], pin_["d"]) - 1) > 1e-6 or abs(pin_["h"] - round(pin_["h"])) > 1e-6:
                raise BuildError(f"inset({a['part']!r}): only parts 1 stud deep and a whole number of plates tall can "
                                 f"be set into a wall; this one is {pin_['w']:g} x {pin_['d']:g} studs, {pin_['h']:g} "
                                 f"plates. Put other details on a stud() anchor.")
            n_ = int(round(max(pin_["w"], pin_["d"])))
            if len(pin_["top_studs"]) < n_:
                raise BuildError(f"inset({a['part']!r}): it has no studs on top, so nothing can sit on it - put it on "
                                 f"a stud() anchor instead")
            a["w"] = n_
            a["pid"] = pin_["id"]
            a["tall"] = int(round(pin_["h"]))
            a["long_x"] = pin_["w"] >= pin_["d"]
            a["has_facing"] = bool(pin_.get("facing"))
    fits = [s for s in shapes if s.get("fitting")]
    shapes = [s for s in shapes if not s.get("anchor") and not s.get("fitting")]
    if mirror_x is not None:
        mx = float(mirror_x)
        allf = []
        for f_ in fits:
            allf.append(f_)
            if f_["t"] == "arch":
                allf.append(_fit.Fitting(f_, side="right" if f_["side"] == "left" else "left",
                                         x=int(round(2 * mx - f_["x"] - 1))))
        fits = allf
        allsh = []
        for s in shapes:
            allsh.append(s)
            m = _mirror(s, mx)
            if m != s:
                allsh.append(m)
        shapes = allsh
        alla = []
        for a in anchors:
            alla.append(a)
            if not a.get("mirror", True):
                continue
            m = dict(a, name=a["name"] + "_m")
            if a["facing"] in ("left", "right"):
                m["facing"] = "right" if a["facing"] == "left" else "left"
                if a["x"] is not None:
                    m["x"] = 2 * mx - a["x"] - 1
            else:
                if a["x"] is None:
                    raise BuildError(f"stud({a['name']!r}): give x (the left column of the brick)")
                m["x"] = 2 * mx - a["x"] - a["w"]
                if abs(m["x"] - a["x"]) < 1e-6:
                    continue                                  # sits on the mirror plane: not doubled
            alla.append(m)
        anchors = alla
    names = [a["name"] for a in anchors]
    if len(set(names)) != len(names):
        raise BuildError("shell(): two stud() anchors have the same name")
    adds = [s for s in shapes if not s.get("paint") and s.get("color") is not None]
    if not adds:
        raise BuildError("shell(): give at least one shape with a colour")
    main_col = adds[0]["color"]
    los, his = zip(*[_extent(s) for s in adds + [s for s in shapes if s.get("pad")]])
    lo = np.floor(np.min(np.array(los, dtype=float), axis=0) + 1e-6).astype(int)
    hi = np.ceil(np.max(np.array(his, dtype=float), axis=0) - 1e-6).astype(int)
    n = hi - lo
    if (n <= 0).any():
        raise BuildError("shell(): the shapes have no size")
    if n[0] > MAX_CELLS or n[1] > MAX_CELLS or n[2] > MAX_LEVELS:
        raise BuildError(f"shell(): the shape is {n[0]} x {n[1]} studs and {n[2]} plates tall - too large (max "
                         f"{MAX_CELLS} studs, {MAX_LEVELS} plates)")
    nx, ny, nz = (int(v) for v in n)
    lo = [int(v) for v in lo]

    def axes(sub, subz):
        return (lo[0] + (np.arange(nx * sub) + 0.5) / sub, lo[1] + (np.arange(ny * sub) + 0.5) / sub,
                lo[2] + (np.arange(nz * subz) + 0.5) / subz)

    xs, ys, zs = axes(1, 1)
    base = np.full((nx, ny, nz), -1, dtype=int)
    void = np.zeros((nx, ny, nz), dtype=bool)              # cut away without walls: counts as inside
    edge_at = np.full((nx, ny, nz), -1, dtype=np.int8)     # rim rounding asked for by the solid a cell belongs to
    paints = []
    padmask = np.zeros((nx, ny, nz), dtype=bool)           # always kept: local floor under a wheel mount
    last_col = b.colour(main_col)
    for s in shapes:
        m = _mask(s, xs, ys, zs)
        if s.get("paint"):
            paints.append((m, b.colour(s["color"])))
        elif s.get("pad"):
            base[m & (base < 0)] = last_col
            void[m] = False
            padmask |= m
        elif s.get("color") is None:
            if s.get("open"):
                void |= m & (base >= 0)
            base[m] = -1
        else:
            base[m] = b.colour(s["color"])
            last_col = b.colour(s["color"])
            void[m] = False
            edge_at[m] = -1 if s.get("edge") is None else min(4, max(0, int(s["edge"])))
    if not (base >= 0).any():
        raise BuildError("shell(): the shapes contain no cell centres - make them larger (x, y in studs, z in plates)")

    # ---- fittings, part 1: the opening and the footing of every real glass / arch element
    fitvoid = np.zeros((nx, ny, nz), dtype=bool)
    scrvoid = np.zeros((nx, ny, nz), dtype=bool)
    lidvoid = np.zeros((nx, ny, nz), dtype=bool)
    screens, arches, lids = [], [], []
    pillar_top = {}                                        # (i, j) -> grid height of the stud on top of a screen pillar
    rail_round = []                                        # quarter-round tiles that end a roof rail on a pillar top
    main_code = b.colour(main_col)
    for f_ in fits:
        if f_["t"] == "screen":
            v, air, sol = _fit.screen_cells(f_, lo, (nx, ny, nz))
            if not (v & (base >= 0)).any() and not f_["upright"]:
                b.notes.append(f"screen({f_['facing']!r}): there is no body at x={f_['x']}, y={f_['y']}, z={f_['z']} "
                               f"to set it into - nothing built. Give the row of cells the foot of the glass stands "
                               f"in and the height of the body right in front of it.")
                continue
            front = f_["facing"] == "front"
            jw = f_["y"] - lo[1] - (1 if front else -1)
            kk = f_["z"] - lo[2] - 1
            pool = []
            if 0 <= jw < ny and 0 <= kk < nz:
                i0_, i1_ = max(f_["x"] - lo[0], 0), min(f_["x"] + f_["width"] - lo[0], nx)
                pool = [int(c) for c in base[i0_:i1_, jw, kk] if c >= 0 and not _is_trans(int(c))]
            ledge_col = max(set(pool), key=pool.count) if pool else main_code
            base[sol & (base < 0)] = ledge_col
            void[sol] = False
            padmask |= sol
            cutm = (v | air) & ~sol
            void |= v & ~sol & (base >= 0)
            base[cutm] = -1
            fitvoid |= cutm
            scrvoid |= cutm
            screens.append(f_)
            if f_.get("pillars") and not f_["upright"]:
                why_ = _fit.plan_pillars(f_, base, lo, skin, edge_at, edge_default)
                if why_:
                    b.notes.append(f"screen({f_['facing']!r}, pillars=...): {why_} - no pillars built; the body "
                                   f"beside the glass is left as drawn.")
                for (ic_, j_, ka_, kb_) in f_.get("pillar_clear", []):
                    base[ic_, j_, ka_:kb_] = -1
                    void[ic_, j_, ka_:kb_] = True
                    fitvoid[ic_, j_, ka_:kb_] = True
                for (ic_, j_, ka_, kb_) in f_.get("pillar_keep", []):
                    padmask[ic_, j_, max(ka_, 0):kb_] = True
                for (ic_, j_, k_) in f_.get("pillar_top", []):
                    pillar_top[(int(ic_), int(j_))] = int(k_)
        elif f_["t"] == "arch" and f_.get("style") == "ring":
            # a round wing: a 1 x 4 brick with side studs in the wall over the wheel carries two quarter rings
            j0_, k0_ = f_["y0"] - lo[1], f_["z"] - lo[2]
            ya_ = f_["y0"] + 2
            if j0_ < 0 or j0_ + 4 > ny or k0_ < 1 or k0_ + 3 > nz:
                b.notes.append(f"well(): no body over the wheel at y={ya_} for a round wing (it needs 4 studs of "
                               f"body side, 3 plates tall, right over the tyre) - left out")
                continue
            order = range(nx) if f_["side"] == "left" else range(nx - 1, -1, -1)
            col_i = next((i for i in order if (base[i, j0_:j0_ + 4, k0_:k0_ + 3] >= 0).all()), None)
            if col_i is None or abs(col_i + lo[0] - f_["x"]) > 2:
                b.notes.append(f"well(): the body side over the wheel at y={ya_} is not where the tyre is (tyre outer "
                               f"face near x={f_['x']}) or is not full over the tyre - round wing left out")
                continue
            back_ = [(j - lo[1], k - lo[2]) for (j, k) in _fit.wing_cells(f_)]
            have_ = [(j, k) for (j, k) in back_ if 0 <= j < ny and 0 <= k < nz and base[col_i, j, k] >= 0]
            out_i = col_i - 1 if f_["side"] == "left" else col_i + 1
            proud_ = [(j, k) for (j, k) in have_ if 0 <= out_i < nx and base[out_i, j, k] >= 0]
            if len(have_) < 0.85 * len(back_) or len(proud_) > 2:
                why_ = (f"only {len(have_)} of {len(back_)} cells of body side lie behind the ring" if not
                        len(proud_) > 2 else "the body stands proud of that side inside the ring's place")
                b.notes.append(f"well(): round wing at y={ya_} left out - {why_}. It is a half ring "
                               f"{2 * f_['rad']} studs long and {int(round(f_['rad'] * 2.5))} plates tall around the "
                               f"wheel: keep the body side flat, upright and full there (axle at least "
                               f"{f_['rad'] + 1} studs from the end of the body, side at least "
                               f"{int(math.ceil(f_['centre'][1] + f_['rad'] * 2.5))} plates high).")
                continue
            if f_.get("color") is not None:
                acol = b.colour(f_["color"])
            else:
                pool = [int(base[col_i, j, k]) for (j, k) in have_ if not _is_trans(int(base[col_i, j, k]))]
                acol = max(set(pool), key=pool.count) if pool else main_code
            arches.append(dict(f_, i=col_i, j0=j0_, k0=k0_, col=acol, fcol=None))
        elif f_["t"] == "arch":
            L_, h_ = f_["len"], f_["h"]
            j0_, k0_ = f_["y0"] - lo[1], f_["z"] - lo[2]
            if j0_ < 0 or j0_ + L_ > ny or k0_ < 1 or k0_ + h_ >= nz:
                b.notes.append("well(): no room in the body for the arch brick over the wheel at y="
                               f"{f_['y0'] + L_ // 2} (it needs body in front of, behind and above the wheel) - "
                               "left out")
                continue
            ja = j0_ + L_ // 2
            order = range(nx) if f_["side"] == "left" else range(nx - 1, -1, -1)
            col_i = None
            for kq in (k0_ + h_, k0_ + h_ + 1):
                if kq >= nz:
                    continue
                for i in order:
                    if base[i, ja, kq] >= 0 and base[i, ja - 1, kq] >= 0:
                        col_i = i
                        break
                if col_i is not None:
                    break
            if col_i is None or abs(col_i + lo[0] - f_["x"]) > 2:
                b.notes.append(f"well(): the body side over the wheel at y={f_['y0'] + L_ // 2} is not where the tyre "
                               f"is (tyre outer face near x={f_['x']}) - arch brick left out. Put the wheel so that "
                               f"its tyre sits just inside the body side.")
                continue
            legs = [(col_i, j0_), (col_i, j0_ + L_ - 1)]
            if f_.get("flare"):
                # the flared strip hangs from the body over it (the tyre leaves no room for legs beside it)
                if any(base[col_i, j, k0_ + h_] < 0 for j in range(j0_, j0_ + L_)):
                    b.notes.append(f"well(): the body side over the wheel at y={f_['y0'] + L_ // 2} is not 6 studs "
                                   f"long at z={k0_ + h_ + lo[2]} - arch strip left out (it hangs from the body "
                                   f"above it: keep the side flat and full there)")
                    continue
            elif any(base[i, j, k0_ - 1] < 0 for (i, j) in legs):
                b.notes.append(f"well(): the body side does not reach down beside the wheel at y={f_['y0'] + L_ // 2} "
                               f"- arch brick left out (draw the sill at least 1 stud beyond the arch on both sides)")
                continue
            if f_.get("color") is not None:
                acol = b.colour(f_["color"])
            else:
                above = [int(base[col_i, j, k0_ + h_]) for j in range(j0_, j0_ + L_) if base[col_i, j, k0_ + h_] >= 0]
                acol = max(set(above), key=above.count) if above else main_code
            base[col_i, j0_ + 1:j0_ + L_ - 1, :k0_] = -1          # nothing under the opening
            void[col_i, j0_ + 1:j0_ + L_ - 1, :k0_] = True
            base[col_i, j0_:j0_ + L_, k0_:k0_ + h_] = acol         # the arch brick itself
            void[col_i, j0_:j0_ + L_, k0_:k0_ + h_] = False
            fcol = None
            if f_.get("flare"):
                # a flared strip: a stair with the opening under it and small plates of the body colour over it
                fcol = b.colour(f_["flare"])
                for q, (open_, top_) in enumerate(_fit.FLARE_STEPS):
                    base[col_i, j0_ + q, k0_:k0_ + open_] = -1
                    void[col_i, j0_ + q, k0_:k0_ + open_] = True
                    base[col_i, j0_ + q, k0_ + open_:k0_ + top_] = fcol
            arches.append(dict(f_, i=col_i, j0=j0_, k0=k0_, col=acol, fcol=fcol))
        elif f_["t"] == "lid":
            back_ = f_["facing"] == "back"
            i0_, i1_ = f_["x"] - lo[0], f_["x"] + f_["w"] - lo[0]
            k0_, k1_ = f_["z"] - lo[2], f_["z"] + f_["h"] - lo[2]
            what = f"lid({f_['facing']!r}, x={f_['x']}, z={f_['z']})"
            if i0_ < 0 or i1_ > nx or k0_ < 1 or k1_ > nz:
                b.notes.append(f"{what}: it lies outside the body (x {lo[0]}..{lo[0] + nx}, z {lo[2] + 1}.."
                               f"{lo[2] + nz}) - left out")
                continue
            rows_ = []
            for i in range(i0_, i1_):
                for k in range(k0_, k1_):
                    line = np.nonzero(base[i, :, k] >= 0)[0]
                    if len(line):
                        rows_.append(int(line.max() if back_ else line.min()))
            if not rows_:
                b.notes.append(f"{what}: there is no body there - left out")
                continue
            jw = max(set(rows_), key=rows_.count)                  # the wall plane most of the opening lies in
            flat_ = sum(1 for r in rows_ if r == jw) / float(f_["w"] * f_["h"])
            if flat_ < 0.7 or (max(rows_) if back_ else -min(rows_)) > (jw if back_ else -jw) + 1:
                b.notes.append(f"{what}: the body is not a flat upright wall there (only {flat_:.0%} of the opening "
                               f"lies in one plane) - left out. Draw that end of the body upright over the height of "
                               f"the lid, or move the lid.")
                continue
            jin = jw - 1 if back_ else jw + 1
            pool = [int(c) for c in base[i0_:i1_, jw, k0_:k1_].ravel() if c >= 0 and not _is_trans(int(c))]
            lcol = b.colour(f_["color"]) if f_.get("color") is not None else (
                max(set(pool), key=pool.count) if pool else main_code)
            sill = base[i0_:i1_, jw, k0_ - 1]
            sill[sill < 0] = lcol                                  # the sill the hinges stand on
            void[i0_:i1_, jw, k0_ - 1] = False
            padmask[i0_:i1_, jw, k0_ - 1] = True
            ja, jb = (jw, ny) if back_ else (0, jw + 1)            # nothing of the body in or beyond the opening
            jc = jin
            base[i0_:i1_, ja:jb, k0_:k1_] = -1
            void[i0_:i1_, jw, k0_:k1_] = True
            fitvoid[i0_:i1_, ja:jb, k0_:k1_] = True
            lidvoid[i0_:i1_, ja:jb, k0_:k1_] = True
            row_, studs_ = False, False
            if 0 <= jc < ny and i1_ - i0_ > 4:
                # Only the sill between the hinges needs the row behind the wall. The lid turns about the middle of
                # the wall and never reaches further in than the wall's inner face, and emptying that row over the
                # whole lid would leave what lies on it (a deck, a parcel shelf) with nothing under it.
                s0_, s1_ = i0_ + 2, i1_ - 2
                kt_ = min(k0_ + 3, nz)
                studs_ = bool(kt_ < nz and (base[s0_:s1_, jc, kt_] >= 0).any())
                base[s0_:s1_, jc, k0_:kt_] = -1
                void[s0_:s1_, jc, k0_:kt_] = True
                fitvoid[s0_:s1_, jc, k0_:kt_] = True
                row_ = True
            lids.append(_fit.Fitting(f_, y=int(jw + lo[1]), col=lcol, sill_row=row_, sill_studs=studs_))
    if screens or lids:
        # a lip one plate thick left hanging over a glass element or over the opening of a lid (nothing under it,
        # nothing on it) can take no tile and would show a row of studs along the top of the glass or the lid: the
        # roof starts behind it instead, and the lid's own top edge closes the opening
        solid_ = base >= 0
        above = np.zeros_like(solid_)
        above[:, :, :-1] = solid_[:, :, 1:]
        below = np.zeros_like(solid_)
        below[:, :, 1:] = (scrvoid | lidvoid)[:, :, :-1]
        lip = solid_ & ~above & below & ~padmask
        if lip.any():
            base[lip] = -1
            fitvoid |= lip
    F = base >= 0
    if not F.any():
        raise BuildError("shell(): nothing is left of the body after the openings")

    # ---- the real surface at sub-cell resolution: which way and how steeply each top cell falls
    gx = np.zeros((nx, ny))
    gy = np.zeros((nx, ny))
    hcen = None
    cells = nx * ny * nz
    sub, subz = (3, 5) if cells * 45 <= FINE_BUDGET else ((2, 3) if cells * 12 <= FINE_BUDGET else (1, 1))
    if sub > 1 and finish != "raw":
        xf, yf, zf = axes(sub, subz)
        fine = np.zeros((nx * sub, ny * sub, nz * subz), dtype=bool)
        for s in shapes:
            if s.get("paint"):
                continue
            fine[_mask(s, xf, yf, zf)] = (s.get("color") is not None) or bool(s.get("pad"))
        if fitvoid.any():
            fine[np.repeat(np.repeat(np.repeat(fitvoid, sub, axis=0), sub, axis=1), subz, axis=2)] = False
        anyf = fine.any(axis=2)
        hf = np.where(anyf, (nz * subz - np.argmax(fine[:, :, ::-1], axis=2)) / subz, np.nan)
        blk = hf.reshape(nx, sub, ny, sub)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            hcen = np.nanmean(blk, axis=(1, 3))          # surface height of every cell, grid levels
        with np.errstate(all="ignore"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                gy = np.nanmean(blk[:, :, :, sub - 1] - blk[:, :, :, 0], axis=1) * sub / (sub - 1)
                gx = np.nanmean(blk[:, sub - 1, :, :] - blk[:, 0, :, :], axis=2) * sub / (sub - 1)
                if sub >= 3:
                    # a step or a kink inside the cell is not a slope: both halves must fall alike
                    mid = sub // 2
                    for axis_name in ("y", "x"):
                        if axis_name == "y":
                            d1 = np.nanmean(blk[:, :, :, mid] - blk[:, :, :, 0], axis=1)
                            d2 = np.nanmean(blk[:, :, :, sub - 1] - blk[:, :, :, mid], axis=1)
                        else:
                            d1 = np.nanmean(blk[:, mid, :, :] - blk[:, 0, :, :], axis=2)
                            d2 = np.nanmean(blk[:, sub - 1, :, :] - blk[:, mid, :, :], axis=2)
                        small = np.minimum(np.abs(d1), np.abs(d2))
                        big = np.maximum(np.abs(d1), np.abs(d2))
                        uneven = (d1 * d2 < 0) | ((big > 0.9) & (small < 0.3 * big))
                        if axis_name == "y":
                            gy = np.where(uneven, 0.0, gy)
                        else:
                            gx = np.where(uneven, 0.0, gx)
        gx = np.nan_to_num(gx)
        gy = np.nan_to_num(gy)
        del fine

    def nb(A, dx, dy, dz, fill=False):                       # value of A at the neighbour c + (dx, dy, dz)
        out = np.full(A.shape, fill, dtype=A.dtype)
        src = (slice(max(dx, 0), nx + min(dx, 0)), slice(max(dy, 0), ny + min(dy, 0)),
               slice(max(dz, 0), nz + min(dz, 0)))
        dst = (slice(max(-dx, 0), nx + min(-dx, 0)), slice(max(-dy, 0), ny + min(-dy, 0)),
               slice(max(-dz, 0), nz + min(-dz, 0)))
        out[dst] = A[src]
        return out

    exposed = F & ~(nb(F, 1, 0, 0) & nb(F, -1, 0, 0) & nb(F, 0, 1, 0) & nb(F, 0, -1, 0) & nb(F, 0, 0, 1)
                    & nb(F, 0, 0, -1))
    C = base.copy()
    C_plain = base.copy()                                    # the colours without any glass paint
    for m, code in paints:
        C[m & F & (exposed | _is_trans(code))] = code
        if not _is_trans(code):
            C_plain[m & F & exposed] = code

    keepstud = np.zeros((nx, ny), dtype=bool)
    for r in (studs or []):
        try:
            x0, y0, x1, y1 = (float(v) for v in r)
        except Exception:
            raise BuildError("shell(): studs must be a list of (x0, y0, x1, y1) plan rectangles")
        i0, i1 = int(math.floor(min(x0, x1))) - lo[0], int(math.ceil(max(x0, x1))) - lo[0]
        j0, j1 = int(math.floor(min(y0, y1))) - lo[1], int(math.ceil(max(y0, y1))) - lo[1]
        keepstud[max(i0, 0):max(i1, 0), max(j0, 0):max(j1, 0)] = True

    # ---- slopes ("caps") on the top surface, placed on the real surface line
    capcell = np.zeros(F.shape, dtype=bool)
    anchor_tile = np.zeros(F.shape, dtype=bool)
    reserved = np.zeros(F.shape, dtype=bool)
    forced = padmask & F
    studtop = np.zeros(F.shape, dtype=bool)
    anchor_specs = []
    for a in anchors:
        pid, tall = (a["pid"], a["tall"]) if a.get("part") else ANCHORS[(a["w"], a["rows"])]
        k0 = int(round(float(a["z"]))) - lo[2]
        if k0 < 1 or k0 + tall > nz:
            raise BuildError(f"stud({a['name']!r}): z={a['z']} is outside the body (it spans z {lo[2]}..{lo[2] + nz}); "
                             f"the brick needs {tall} plates of height and one layer below it")
        fd = a["facing"]
        along_x = fd in ("front", "back")
        fixed = a["x"] if along_x else a["y"]
        if fixed is None:
            raise BuildError(f"stud({a['name']!r}): give {'x' if along_x else 'y'} (the first cell of the brick along "
                             f"the surface)")
        f0 = int(round(float(fixed))) - (lo[0] if along_x else lo[1])
        span = range(f0, f0 + a["w"])
        nlim = nx if along_x else ny
        if f0 < 0 or f0 + a["w"] > nlim:
            raise BuildError(f"stud({a['name']!r}): it lies outside the body")
        depth = a["y"] if along_x else a["x"]
        if depth is None:
            found = []
            for q in span:
                for kk in range(k0, k0 + tall):
                    line = np.nonzero(F[q, :, kk] if along_x else F[:, q, kk])[0]
                    if len(line):
                        found.append(int(line.min()) if fd in ("front", "left") else int(line.max()))
            if not found:
                raise BuildError(f"stud({a['name']!r}): there is no body at that place to set it into")
            dcell = min(found) if fd in ("front", "left") else max(found)
        else:
            dcell = int(round(float(depth))) - (lo[1] if along_x else lo[0])
            if not (0 <= dcell < (ny if along_x else nx)):
                raise BuildError(f"stud({a['name']!r}): it lies outside the body")
        cells = [(q, dcell) if along_x else (dcell, q) for q in span]
        if any(capcell[i, j, kk] for (i, j) in cells for kk in range(k0, k0 + tall)):
            raise BuildError(f"stud({a['name']!r}): it overlaps another stud() anchor" +
                             (" - its own mirror image; move it off the centre line, centre it exactly, or pass "
                              "mirror=False" if a["name"].endswith("_m") else ""))
        col = b.colour(a["color"]) if a["color"] is not None else None
        if col is None:
            cand = [int(C[i, j, kk]) for (i, j) in cells for kk in range(k0, k0 + tall) if F[i, j, kk]]
            near = [int(C[i, j, kk]) for (i, j) in cells for kk in (k0 - 1, k0 + tall) if 0 <= kk < nz and F[i, j, kk]]
            pool = [c for c in (cand or near) if not _is_trans(c)] or cand or near
            if not pool:
                raise BuildError(f"stud({a['name']!r}): give it a color")
            col = max(set(pool), key=pool.count)
        for (i, j) in cells:
            for kk in range(k0, k0 + tall):
                capcell[i, j, kk] = True
                F[i, j, kk] = True
                C[i, j, kk] = col
                void[i, j, kk] = False
            studtop[i, j, k0 + tall - 1] = True
            if F[i, j, k0 - 1]:
                reserved[i, j, k0 - 1] = True
                forced[i, j, k0 - 1] = True
            if k0 + tall < nz and F[i, j, k0 + tall]:
                forced[i, j, k0 + tall] = True
        wc = [(i + lo[0], j + lo[1]) for (i, j) in cells]
        spec_ = {"kind": "cap", "pid": pid, "facing": fd, "pos": (min(c[0] for c in wc), min(c[1] for c in wc)),
                 "cells": wc, "tops": list(wc), "z": int(k0 + lo[2]), "h": tall, "col": col, "name": a["name"]}
        if a.get("part"):
            spec_["inset"] = True
            if not a["has_facing"]:
                spec_["rot"] = (0 if a["long_x"] else 90) if along_x else (90 if a["long_x"] else 0)
        anchor_specs.append(spec_)
    # ---- fittings, part 2: arch bricks and glass panels are fixed pieces of the wall, like the stud() anchors
    thin = np.zeros(F.shape, dtype=bool)                   # pieces with nothing behind them (no second wall)
    for a in arches:
        i, j0_, k0_, L_, h_ = a["i"], a["j0"], a["k0"], a["len"], a["h"]
        if capcell[i, j0_:j0_ + L_, k0_:k0_ + h_].any():
            continue                                         # listed twice (left and right with mirror_x)
        if a.get("style") == "ring":
            # the stud brick of a round wing: a fixed piece of the wall, like a stud() anchor
            bcol = int(C[i, j0_ + 1, k0_]) if F[i, j0_ + 1, k0_] else a["col"]
            capcell[i, j0_:j0_ + L_, k0_:k0_ + h_] = True
            F[i, j0_:j0_ + L_, k0_:k0_ + h_] = True
            C[i, j0_:j0_ + L_, k0_:k0_ + h_] = bcol
            void[i, j0_:j0_ + L_, k0_:k0_ + h_] = False
            studtop[i, j0_:j0_ + L_, k0_ + h_ - 1] = True
            for j in range(j0_, j0_ + L_):
                if F[i, j, k0_ - 1]:
                    reserved[i, j, k0_ - 1] = True
                    forced[i, j, k0_ - 1] = True
            if k0_ + h_ < nz:
                forced[i, j0_:j0_ + L_, k0_ + h_] |= F[i, j0_:j0_ + L_, k0_ + h_]
            wc = [(i + lo[0], j + lo[1]) for j in range(j0_, j0_ + L_)]
            a["anchor"] = f"_wing_{a['side']}_{a['y0']}"
            anchor_specs.append({"kind": "cap", "pid": a["part"], "facing": a["side"], "pos": wc[0], "cells": wc,
                                 "tops": list(wc), "z": int(k0_ + lo[2]), "h": h_, "col": bcol, "name": a["anchor"]})
            continue
        capcell[i, j0_:j0_ + L_, k0_:k0_ + h_] = True
        thin[i, j0_:j0_ + L_, k0_:k0_ + h_] = True
        F[i, j0_:j0_ + L_, k0_:k0_ + h_] = True
        C[i, j0_:j0_ + L_, k0_:k0_ + h_] = a["col"]
        studtop[i, j0_:j0_ + L_, k0_ + h_ - 1] = True
        for j in (j0_, j0_ + L_ - 1):
            if a.get("fcol") is None or F[i, j, k0_ - 1]:
                reserved[i, j, k0_ - 1] = True
                forced[i, j, k0_ - 1] = True
        if k0_ + h_ < nz:
            forced[i, j0_:j0_ + L_, k0_ + h_] |= F[i, j0_:j0_ + L_, k0_ + h_]
        wc = [(i + lo[0], j + lo[1]) for j in range(j0_, j0_ + L_)]
        rot_, pcol = 90, a["col"]
        if a.get("fcol") is not None:
            # the flared strip and the four small plates over its stair count as one fixed block of the wall
            for q, (open_, top_) in enumerate(_fit.FLARE_STEPS):
                capcell[i, j0_ + q, k0_:k0_ + open_] = False
                thin[i, j0_ + q, k0_:k0_ + open_] = False
                F[i, j0_ + q, k0_:k0_ + open_] = False
                C[i, j0_ + q, k0_ + open_:k0_ + top_] = a["fcol"]
            rot_, pcol = (180 if a["side"] == "left" else 0), a["fcol"]
            zz = int(k0_ + lo[2])
            a["fill"] = [("3024", wc[0], zz + 1, 0), ("3024", wc[5], zz + 1, 0),
                         ("3023", wc[0], zz + 2, 90), ("3023", wc[4], zz + 2, 90)]
        anchor_specs.append({"kind": "cap", "pid": a["part"], "rot": rot_, "pos": wc[0], "cells": wc, "tops": list(wc),
                             "bottoms": [(wc[0][0], wc[0][1], int(k0_ + lo[2])), (wc[-1][0], wc[-1][1], int(k0_ + lo[2]))],
                             "z": int(k0_ + lo[2]), "h": h_, "col": pcol})
    panels_made = 0
    glassfix = np.zeros(F.shape, dtype=bool)                 # cells that became real glass panels
    O0 = ~F & ~void
    transC = np.zeros(F.shape, dtype=bool)
    for code_ in set(int(v) for v in np.unique(C[F])):
        if _is_trans(code_):
            transC |= F & (C == code_)
    if transC.any():
        from scipy import ndimage as _ndi0
        for dname, (dx, dy) in DIRS.items():
            expo = transC & ~capcell & nb(O0, dx, dy, 0, fill=True)
            if not expo.any():
                continue
            for plane in range(nx if dx else ny):
                G = expo[plane, :, :] if dx else expo[:, plane, :]
                if G.sum() < 12:
                    continue
                Cp = C[plane, :, :] if dx else C[:, plane, :]
                Fp = F[plane, :, :] if dx else F[:, plane, :]
                lab, nlab = _ndi0.label(G)
                for q in range(1, nlab + 1):
                    comp = lab == q
                    if comp.sum() < 12:
                        continue
                    used = np.zeros(G.shape, dtype=bool)
                    got = []
                    na = G.shape[0]
                    aa, kk_ = np.nonzero(comp)
                    for k in range(int(kk_.min()), int(kk_.max()) + 1):
                        for a_ in range(int(aa.min()), int(aa.max()) + 1):
                            if not comp[a_, k] or used[a_, k]:
                                continue
                            col_ = int(Cp[a_, k])

                            def free(a2, k2):
                                return (0 <= a2 < na and 0 <= k2 < nz and comp[a2, k2] and not used[a2, k2]
                                        and int(Cp[a2, k2]) == col_)
                            run = 0
                            while free(a_, k + run):
                                run += 1

                            def cover(r):                        # most plates of height r that panels can fill
                                best = 0
                                for hh in _fit.PANEL_HEIGHTS:
                                    if hh <= r:
                                        best = max(best, hh + cover(r - hh))
                                return best
                            pick = None
                            for (L_, H_, pid_) in sorted(_fit.PANELS, key=lambda t: (-(t[1] + cover(run - t[1])
                                                                                       if t[1] <= run else -1),
                                                                                     -t[1], -t[0])):
                                if H_ > run or a_ + L_ > na:
                                    continue
                                if not all(free(a_ + t, k + u) for t in range(L_) for u in range(H_)):
                                    continue
                                if k < 1 or not all(Fp[a_ + t, k - 1] for t in range(L_)):
                                    continue                     # it must stand on the wall below
                                pick = (L_, H_, pid_)
                                break
                            if pick is None:
                                continue
                            L_, H_, pid_ = pick
                            used[a_:a_ + L_, k:k + H_] = True
                            got.append((a_, k, L_, H_, pid_, col_))
                    if not got:
                        if comp.sum() >= 12 and sum(1 for n_ in b.notes if "fits no glass panel" in n_) < 3:
                            a0_, a1_ = int(aa.min()), int(aa.max()) + 1
                            k0n, k1n = int(kk_.min()) + lo[2], int(kk_.max()) + 1 + lo[2]
                            ax_ = "y" if dx else "x"
                            off_ = lo[1] if dx else lo[0]
                            b.notes.append(
                                f"the clear area on the {dname} side at {ax_} {a0_ + off_}..{a1_ + off_}, z {k0n}..{k1n} "
                                f"fits no glass panel and was built from clear bricks. Panels are 2 or 4 studs long "
                                f"(or a sum of those) and 6 or 9 plates tall, in an upright wall with wall under them: "
                                f"resize the paint box to that"
                                + (" - or, for a windscreen or rear window, use screen()." if dy else "."))
                        continue
                    # what the panels could not cover becomes frame: glass is never built from clear bricks here
                    rest = comp & ~used
                    if rest.any():
                        ring = _ndi0.binary_dilation(comp) & ~comp & Fp
                        cols_ = [int(c) for c in Cp[ring] if not _is_trans(int(c))]
                        if cols_:
                            Cp[rest] = max(set(cols_), key=cols_.count)
                    for (a_, k, L_, H_, pid_, col_) in got:
                        cl = [(plane, a_ + t) if dx else (a_ + t, plane) for t in range(L_)]
                        for (i, j) in cl:
                            capcell[i, j, k:k + H_] = True
                            glassfix[i, j, k:k + H_] = True
                            thin[i, j, k:k + H_] = True
                            studtop[i, j, k + H_ - 1] = True
                            reserved[i, j, k - 1] = True
                            forced[i, j, k - 1] = True
                            if k + H_ < nz and F[i, j, k + H_]:
                                forced[i, j, k + H_] = True
                        wc = [(i + lo[0], j + lo[1]) for (i, j) in cl]
                        anchor_specs.append({"kind": "cap", "pid": pid_, "facing": dname,
                                             "pos": (min(c[0] for c in wc), min(c[1] for c in wc)), "cells": wc,
                                             "tops": list(wc), "z": int(k + lo[2]), "h": H_, "col": col_})
                        panels_made += 1
        if glassfix.any():
            # glass paint that reaches past its panels (into the wall behind, a leaning wall top, a roof edge) is
            # not glass: those cells keep the colour they would have without it - no clear bricks or clear slopes
            base_trans = np.zeros(F.shape, dtype=bool)
            for code_ in set(int(v) for v in np.unique(base[F])):
                if _is_trans(code_):
                    base_trans |= F & (base == code_)
            painted = transC & ~base_trans
            lab3, _n3 = _ndi0.label(painted, structure=np.ones((3, 3, 3), dtype=bool))
            hit = np.unique(lab3[glassfix & painted])
            hit = hit[hit > 0]
            if len(hit):
                spill = painted & np.isin(lab3, hit) & ~glassfix
                C[spill] = C_plain[spill]
    T = np.where(F.any(axis=2), nz - 1 - np.argmax(F[:, :, ::-1], axis=2), -1)
    T0 = T.copy()
    hc = np.where(np.isnan(hcen), T + 1.0, hcen) if hcen is not None else T + 1.0
    placed = []
    LIP = 0.5

    def can_place(cap):
        zb, D = cap["zb"], cap["D"]
        zt = zb + D - 1
        if zb < 1 or zt >= nz:
            return False
        for (a, c) in cap["cells"]:
            stud = (a, c) == cap.get("stud")
            for kk in range(zb, zt + 1):
                if capcell[a, c, kk] or reserved[a, c, kk]:
                    return False
                if not F[a, c, kk] and (stud or kk <= T[a, c]):
                    return False
            if not stud and zt + 1 < nz and F[a, c, zt + 1]:
                return False
        # the piece is carried where its underside is at the base: under its low end for curved slopes
        return any(F[a, c, zb - 1] and (not capcell[a, c, zb - 1] or studtop[a, c, zb - 1])
                   for (a, c) in (cap.get("low") or cap["cells"]))

    def place(cap):
        zb, D = cap["zb"], cap["D"]
        zt = zb + D - 1
        i0, j0 = cap["main"]
        col = int(C[i0, j0, min(zt, int(T0[i0, j0]))])
        # a paint that covers most of the piece wins (a window drawn slightly inside a sloped screen still gets
        # its glass); the last such paint counts, as for plain cells
        cells_all = [(a, c, kk) for (a, c) in cap["cells"] for kk in range(zb, zt + 1)]
        for m, code in paints:
            hit = sum(1 for q in cells_all if m[q])
            if 2 * hit >= len(cells_all) and hit:
                col = int(code)
        cap["col"] = col
        for (a, c) in cap["cells"]:
            for kk in range(zb, zt + 1):
                capcell[a, c, kk] = True
                if not F[a, c, kk]:
                    F[a, c, kk] = True
                    C[a, c, kk] = col
            if F[a, c, zb - 1] and not capcell[a, c, zb - 1]:
                reserved[a, c, zb - 1] = True
                forced[a, c, zb - 1] = True
            T[a, c] = max(int(T[a, c]), zt)
        if cap.get("stud"):
            studtop[cap["stud"][0], cap["stud"][1], zt] = True
        placed.append(cap)

    def generate():
        out = []
        for dname, (dx, dy) in DIRS.items():
            if dx == 0:
                nl, npos = nx, ny
                cell = (lambda l, p: (l, p)) if dy > 0 else (lambda l, p: (l, ny - 1 - p))
            else:
                nl, npos = ny, nx
                cell = (lambda l, p: (p, l)) if dx > 0 else (lambda l, p: (nx - 1 - p, l))

            def top(l, p):
                if p < 0 or p >= npos:
                    return -1
                a, c = cell(l, p)
                return int(T[a, c])

            def usable(l, p):
                if p < 0 or p >= npos:
                    return False
                a, c = cell(l, p)
                k = int(T[a, c])
                if k >= 0 and k + 1 < nz and void[a, c, k + 1]:
                    return False                             # under glass or inside an opening: not an outside top
                return k >= 0 and not keepstud[a, c] and not capcell[a, c, k] and not nocap[a, c]
            for l in range(nl):
                p = 0
                while p < npos:
                    if not usable(l, p):
                        p += 1
                        continue
                    i, j = cell(l, p)
                    k = int(T[i, j])
                    tn = top(l, p + 1)
                    d = 99 if tn < 0 else k - tn
                    g = (gy[i, j] * -dy) if dx == 0 else (gx[i, j] * -dx)   # > 0: falls toward this direction
                    gm = max(abs(gx[i, j]), abs(gy[i, j]))
                    mine = g > 0 and g >= gm - 1e-9
                    fam = _family(gm) if mine else None
                    h0 = float(hc[i, j])                         # surface height at the cell, grid levels

                    def mk(fam_, cells_, zb, D, kind, stud=None, step=1, low=None):
                        return {"fam": fam_, "dir": dname, "lane": l, "p": p, "cells": cells_, "zb": int(zb), "D": D,
                                "kind": kind, "main": (i, j), "stud": stud, "step": step, "low": low}

                    def single(name):
                        """One sloped cell (plus the studded cell behind it for slope bricks)."""
                        D = CAPS[name]["D"]
                        lo_zb, hi_zb = k - D + 1, k + 1
                        stud = None
                        if CAPS[name]["stud"]:
                            tu = top(l, p - 1)
                            if tu <= k:
                                return None
                            # smooth finish: the stud behind the slope must end up under the next layer
                            hi_zb = min(hi_zb, tu - D + (0 if finish == "smooth" else 1))
                            stud = cell(l, p - 1)
                        lo_zb = max(lo_zb, tn, 1)                # the low edge must not sit below the next cell
                        if lo_zb > hi_zb:
                            return None
                        zb = min(max(int(round(h0 - (D + LIP) / 2)), lo_zb), hi_zb)
                        cells_ = [(i, j)] + ([stud] if stud else [])
                        return mk(name, cells_, zb, D, "slope", stud=stud)

                    def pair():
                        if not usable(l, p + 1):
                            return None
                        t1, t2 = top(l, p + 1), top(l, p + 2)
                        if t1 > k or t1 < k - 1:
                            return None
                        c1 = cell(l, p + 1)
                        h1 = float(hc[c1[0], c1[1]])
                        lo_zb, hi_zb = max(k - 1, t2, 1), t1 + 1
                        if lo_zb > hi_zb:
                            return None
                        zb = min(max(int(round((h0 + h1) / 2 - (2 + LIP) / 2)), lo_zb), hi_zb)
                        return mk("curve2", [(i, j), c1], zb, 2, "slope", step=2, low=[c1])

                    def rim():
                        edge = edge_default if edge_at[i, j, k] < 0 else int(edge_at[i, j, k])
                        if d < 2 or edge < 1:
                            return None
                        r = 1
                        while r < edge and usable(l, p - r) and top(l, p - r) == k:
                            r += 1
                        run = [cell(l, p - t) for t in range(r)]
                        if r == 1 and top(l, p - 1) < k:
                            return None                          # a one-stud ridge: leave it flat
                        if r >= 4 and d >= 3:
                            return mk("curve4", run[:4], k - 2, 3, "rim", low=run[:2])
                        if r >= 3 and d >= 3:
                            return mk("curve3", run[:3], k - 2, 3, "rim", low=run[:2])
                        if r >= 2:
                            return mk("curve2", run[:2], k - 1, 2, "rim", low=run[:1])
                        return mk("cheese", [(i, j)], k - 1, 2, "rim")
                    tries = []
                    if fam in ("s75", "s65", "s45", "cheese"):
                        order = ["s75", "s65", "s45", "cheese"]
                        tries = [lambda n_=n_: single(n_) for n_ in order[order.index(fam):]] + [pair]
                    elif fam == "curve2":
                        tries = [pair, lambda: single("cheese") if d >= 2 else None]
                    else:
                        tries = [rim]
                    cap = None
                    for fn in tries:
                        cap = fn()
                        if cap is not None and can_place(cap):
                            break
                        cap = None
                    if cap is not None:
                        out.append(cap)
                        p += cap["step"]
                    else:
                        p += 1
        return out

    def corners(cands):
        """Quarter-dome pieces for the corners where a front or back rim meets a side rim of the same family."""
        by_edge = {}
        for c in cands:
            if c["kind"] == "rim" and c["fam"] in CORNERS:
                by_edge[(c["dir"], c["cells"][0])] = c
        out = []
        for (dname, (xo, yo)), c in sorted(by_edge.items(), key=lambda t: (t[0][0], t[0][1])):
            if dname not in ("front", "back"):
                continue
            n = CORNERS[c["fam"]][1]
            sy = DIRS[dname][1]
            for sname in ("left", "right"):
                sx = DIRS[sname][0]
                ok = True
                for t in range(n):
                    for key in ((dname, (xo - sx * t, yo)), (sname, (xo, yo - sy * t))):
                        q = by_edge.get(key)
                        if q is None or q["fam"] != c["fam"] or q["zb"] != c["zb"]:
                            ok = False
                if not ok:
                    continue
                apex = (xo - sx * (n - 1), yo - sy * (n - 1))
                cells_ = [(xo - sx * u, yo - sy * v) for u in range(n) for v in range(n) if (u, v) != (0, 0)]
                out.append({"fam": c["fam"], "dir": dname, "lane": c["lane"], "p": c["p"], "cells": cells_,
                            "zb": c["zb"], "D": c["D"], "kind": "corner", "main": apex, "stud": None, "step": 1,
                            "low": [q for q in cells_ if q != apex], "far": (xo, yo), "apex": apex, "sx": sx,
                            "sy": sy})
        return out

    nocap = np.zeros((nx, ny), dtype=bool)
    if finish != "raw":
        for _ in range(2):
            cands = generate()
            if not cands:
                break
            for cap in corners(cands):
                fa, fc = cap["far"]
                zb_, zt_ = cap["zb"], cap["zb"] + cap["D"] - 1
                if capcell[fa, fc, zb_:zt_ + 1].any() or reserved[fa, fc, zb_:zt_ + 1].any() or not can_place(cap):
                    continue
                place(cap)
                # the outermost cell lies outside the round edge: nothing of the body stays there at these levels
                F[fa, fc, zb_:zt_ + 1] = False
                # nor does the thin remainder of an overhanging panel under it (a roof that reaches past the
                # cabin): with nothing below, it would show as a square tab under the round corner
                k2_ = zb_ - 1
                while k2_ >= 0 and F[fa, fc, k2_]:
                    k2_ -= 1
                if k2_ >= 0 and 0 < zb_ - 1 - k2_ <= 2:
                    # ... unless it is the corner of a roof rail lying on the top of a screen pillar: there the rail
                    # ends in a quarter-round tile of its own colour on the stud of the pillar, under the round corner
                    if zb_ - 1 - k2_ == 1 and pillar_top.get((int(fa), int(fc))) == k2_ + 1 \
                            and catalog.colour_available(CORNER_TILE, int(C[fa, fc, k2_ + 1])) is not False:
                        rail_round.append((int(fa + lo[0]), int(fc + lo[1]), int(k2_ + 1 + lo[2]),
                                           int(C[fa, fc, k2_ + 1]), CORNER_ROT[(cap["sx"], cap["sy"])]))
                    F[fa, fc, k2_ + 1:zb_] = False
                left_ = np.nonzero(F[fa, fc, :])[0]
                T[fa, fc] = int(left_.max()) if len(left_) else -1
                nocap[fa, fc] = True
                if DEBUG is not None:
                    DEBUG.setdefault("corners", []).append((fa, fc, zb_, cap["D"], cap["fam"]))
            for cap in cands:
                i0, j0 = cap["main"]
                cap["colkey"] = int(C[i0, j0, int(T0[i0, j0])])
            keyf = ("fam", "dir", "zb", "colkey", "p")
            cands.sort(key=lambda c: tuple(c[q] for q in keyf) + (c["lane"],))
            size = {}
            start = 0
            for idx in range(1, len(cands) + 1):
                a_ = cands[idx - 1]
                nxt = cands[idx] if idx < len(cands) else None
                same = nxt is not None and all(a_[q] == nxt[q] for q in keyf) and nxt["lane"] == a_["lane"] + 1
                if not same:
                    for q in range(start, idx):
                        size[id(cands[q])] = idx - start
                    start = idx
            cands.sort(key=lambda c: (-size[id(c)], c["kind"] == "rim", -c["zb"], c["dir"], c["p"], c["lane"]))
            for cap in cands:
                if can_place(cap):
                    place(cap)

    # ---- the slope pieces themselves (fixed from here on)
    specs = []
    by_key = {}
    corner_far = []
    for c in placed:
        if c["kind"] == "corner":
            pid_c = CORNERS[c["fam"]][0]
            zb = c["zb"]
            corner_far.append((c["far"], zb, CORNER_ROT[(c["sx"], c["sy"])], c["col"]))
            bottoms = []
            for (a, cc) in c["cells"]:
                o = 1 if (a, cc) == c["apex"] else 0
                for kk in range(zb, zb + o):                    # the body plate under the raised high corner
                    capcell[a, cc, kk] = False
                    forced[a, cc, kk] = True
                bottoms.append((a + lo[0], cc + lo[1], int(zb + o + lo[2])))
            specs.append({"kind": "cap", "pid": pid_c, "rot": CORNER_ROT[(c["sx"], c["sy"])],
                          "pos": (min(c["apex"][0], c["far"][0]) + lo[0], min(c["apex"][1], c["far"][1]) + lo[1]),
                          "cells": [(a + lo[0], cc + lo[1]) for a, cc in c["cells"]], "tops": [],
                          "z": int(zb + lo[2]), "h": c["D"], "col": c["col"], "bottoms": bottoms})
            continue
        by_key.setdefault((c["fam"], c["dir"], c["zb"], c["col"], c["p"]), []).append(c)
    for (fam, dname, zb, col, _p), items in sorted(by_key.items(), key=lambda t: t[0]):
        items.sort(key=lambda c: c["lane"])
        runs = []
        for c in items:
            if runs and c["lane"] == runs[-1][-1]["lane"] + 1:
                runs[-1].append(c)
            else:
                runs.append([c])
        widths = CAPS[fam]["widths"]
        D = CAPS[fam]["D"]
        ddx, ddy = DIRS[dname]
        for run in runs:
            at = 0
            for w in _split_len(len(run), list(widths)):
                group = run[at:at + w]
                at += w
                cl = sorted({cell for c in group for cell in c["cells"]})
                x0 = min(a for a, _ in cl) + lo[0]
                y0 = min(c for _, c in cl) + lo[1]
                tops_ = [(c["stud"][0] + lo[0], c["stud"][1] + lo[1]) for c in group if c.get("stud")]
                spec = {"kind": "cap", "pid": widths[w], "facing": dname, "pos": (x0, y0),
                        "cells": [(a + lo[0], c + lo[1]) for a, c in cl], "tops": tops_,
                        "z": int(zb + lo[2]), "h": D, "col": col}
                under = UNDER.get(fam) if widths[w] not in FLAT_BOTTOM else None
                if under:
                    far = max(a * ddx + c * ddy for a, c in cl)        # the low end lies furthest downhill
                    bottoms = []
                    for (a, c) in cl:
                        o = under[min(far - (a * ddx + c * ddy), len(under) - 1)]
                        for kk in range(zb, zb + o):                    # body plates under the raised underside
                            capcell[a, c, kk] = False
                            forced[a, c, kk] = True
                        bottoms.append((a + lo[0], c + lo[1], int(zb + o + lo[2])))
                    spec["bottoms"] = bottoms
                specs.append(spec)
    specs.extend(anchor_specs)
    cap_specs = specs

    # the top of a side-stud brick that nothing covers gets a tile (a lamp or grille on a nose that leans back)
    for a in anchor_specs:
        kt = a["z"] + a["h"] - lo[2]
        if kt >= nz or a.get("inset"):
            continue
        for (ax_, ay_) in a["cells"]:
            i_, j_ = ax_ - lo[0], ay_ - lo[1]
            if not F[i_, j_, kt] and not void[i_, j_, kt]:
                F[i_, j_, kt] = True
                C[i_, j_, kt] = a["col"]
                anchor_tile[i_, j_, kt] = True

    S = F & ~capcell
    tilecell = np.zeros(F.shape, dtype=bool)
    if finish == "smooth":
        tilecell = (S & ~nb(F, 0, 0, 1) & ~nb(void, 0, 0, 1) & (nb(S, 0, 0, -1) | nb(studtop, 0, 0, -1))
                    & ~keepstud[:, :, None])
        forced |= nb(tilecell, 0, 0, 1)                       # the cell under a tile
    tilecell |= anchor_tile & S
    forced |= anchor_tile
    # what stands under the cut-away outer corner of a roof dome (a pillar top) ends in a quarter-round tile of the
    # roof colour, so the corner reads as a round roof and not as a square post beside it
    round_tiles = {}
    for (fa, fc), zb_, rot_, col_ in corner_far:
        k_ = zb_ - 1
        if k_ >= 0 and tilecell[fa, fc, k_] and not anchor_tile[fa, fc, k_] \
                and catalog.colour_available(CORNER_TILE, int(col_)):
            C[fa, fc, k_] = col_
            round_tiles[(int(fa + lo[0]), int(fc + lo[1]), int(k_ + lo[2]))] = rot_

    # ---- hollowing
    if hollow:
        O = ~F & ~void                                      # the real outside (slopes are part of the body)
        # one layer under every slope, plus the cells around it, so that what stands next to a slope has footing
        apron = np.zeros(F.shape, dtype=bool)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                apron |= nb(forced, dx, dy, 0)
        forced = forced | (apron & S)
        Opad = np.pad(O | (capcell & ~thin), wall, constant_values=True)   # walls also stand behind every slope
        near = np.zeros(F.shape, dtype=bool)
        for dx in range(-wall, wall + 1):
            for dy in range(-wall, wall + 1):
                if dx == 0 and dy == 0:
                    continue
                near |= Opad[wall + dx:wall + dx + nx, wall + dy:wall + dy + ny, wall:wall + nz]
        skin_cells = np.zeros(F.shape, dtype=bool)
        for t in range(1, skin + 1):
            skin_cells |= nb(O, 0, 0, t, fill=True) | nb(O, 0, 0, -t, fill=True)
        skin_cells &= S
        spread = np.zeros(F.shape, dtype=bool)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx or dy:
                    spread |= nb(skin_cells, dx, dy, 0)
        keep = S & (near | skin_cells | spread | forced)
    else:
        keep = S.copy()
    if inside is not None and hollow:
        # the floor of the hollow and every ledge inside it: the kept cells with free inside space right above them
        hollowed = S & ~keep
        C[keep & nb(hollowed, 0, 0, 1) & ~tilecell] = b.colour(inside)

    # cells that must be plates: the two ends of every vertical run and the cells beside them, so that floors,
    # roofs, lintels and stepped walls are tied sideways by wide plates; everything else may be bricks
    up_ = nb(keep, 0, 0, 1)
    dn_ = nb(keep, 0, 0, -1)
    ends = keep & (~up_ | ~dn_)
    tie = ends | (keep & (nb(ends, 1, 0, 0) | nb(ends, -1, 0, 0) | nb(ends, 0, 1, 0) | nb(ends, 0, -1, 0)))
    brickable = keep & ~tie & ~tilecell
    cols_ = np.argwhere(brickable.any(axis=2))
    # vertical runs of brickable cells of one colour, and the wall region each belongs to
    from scipy import ndimage as _ndi
    region, nreg = _ndi.label(brickable)
    runs_ = []                                               # (i, j, k0, n, region id)
    for (i, j) in cols_:
        bk = brickable[i, j]
        cc = C[i, j]
        k = 0
        while k < nz:
            if not bk[k]:
                k += 1
                continue
            e = k
            while e < nz and bk[e] and cc[e] == cc[k]:
                e += 1
            if e - k >= 3:
                runs_.append((int(i), int(j), k, e - k, int(region[i, j, k])))
            k = e

    def region_phases(mode, phase):
        """Brick-course offset of every region: 'vote' = the offset that yields most bricks in that region."""
        out = {}
        if mode == "vote":
            score = {}
            for (i, j, k0, n_, rg) in runs_:
                sc = score.setdefault(rg, [0, 0, 0])
                for ph in range(3):
                    sc[ph] += (n_ - ((ph - k0) % 3)) // 3
            for rg, sc in score.items():
                out[rg] = max(range(3), key=lambda ph: (sc[ph], ph == phase))
        return out

    def structure(phase, mode):
        start = np.zeros(F.shape, dtype=bool)                # a brick begins here
        inbrick = np.zeros(F.shape, dtype=bool)
        rp = region_phases(mode, phase)
        for (i, j, k0, n_, rg) in runs_:
            ph = rp.get(rg, phase)
            o = (ph - k0) % 3
            if mode == "max" and o > n_ % 3:
                o = 0
            t = k0 + o
            while t + 3 <= k0 + n_:
                start[i, j, t] = True
                inbrick[i, j, t:t + 3] = True
                t += 3
        sp = list(cap_specs)
        below_id = {}                                        # z -> 2-D array of spec ids whose studs end at z
        for idx, t in enumerate(sp):
            zt = t["z"] + t["h"]
            arr = below_id.setdefault(zt, np.full((nx, ny), -1, dtype=int))
            for (a_, c_) in t["tops"]:
                arr[a_ - lo[0], c_ - lo[1]] = idx
        for k in range(nz):
            z = int(k + lo[2])
            layer = keep[:, :, k]
            if not layer.any():
                continue
            bel = below_id.get(z)
            if bel is None:
                bel = np.full((nx, ny), -1, dtype=int)
            is_tile = tilecell[:, :, k]
            for kind, mask in (("brick", start[:, :, k]), ("plate", layer & ~inbrick[:, :, k] & ~is_tile),
                               ("tile", layer & ~inbrick[:, :, k] & is_tile)):
                if not mask.any():
                    continue
                hgt = HEIGHT[kind]
                turn = (z // 3) if kind == "brick" else z
                for col in sorted(set(int(v) for v in np.unique(C[:, :, k][mask]))):
                    m2 = mask & (C[:, :, k] == col)
                    rects = _tile_layer(m2, TABLES[kind], bel, prefer_x=(turn % 2 == 0))
                    rects = _merge_singles(rects, TABLES[kind], turn)
                    for (x, y, w, d) in rects:
                        cl = _rect_cells(x + lo[0], y + lo[1], w, d)
                        idx = len(sp)
                        sp.append({"kind": kind, "rect": (x + lo[0], y + lo[1], w, d), "cells": cl,
                                   "tops": [] if kind == "tile" else cl, "z": z, "h": hgt, "col": col})
                        if kind != "tile":
                            arr = below_id.setdefault(z + hgt, np.full((nx, ny), -1, dtype=int))
                            arr[x:x + w, y:y + d] = idx
        return _fuse(sp)

    # the grid is relative, so offsets are in grid levels; z is world for the tiling order only
    trials = [(ph, "lattice") for ph in (0, 1, 2)] + [(ph, "vote") for ph in (0, 1, 2)]
    if DEBUG is not None and DEBUG.get("force"):
        trials = [DEBUG["force"]]
    built = {t: structure(*t) for t in trials}
    best_trial = min(built, key=lambda t: len(built[t]))
    specs = built[best_trial]
    if DEBUG is not None:
        DEBUG.update(F=F, keep=keep, tie=tie, ends=ends, brickable=brickable, tilecell=tilecell, capcell=capcell,
                     C=C, lo=lo, gx=gx, gy=gy, T=T, void=void, forced=forced, regions=nreg,
                     trials={t: len(v) for t, v in built.items()}, chosen=best_trial)

    anchored = []
    if frame.root:
        for idx, s in enumerate(specs):
            if any(b.topcells.get((c[0], c[1], round(float(s["z"]), 3))) is not None for c in s["cells"]):
                anchored.append(idx)
    specs, anchored = _interlock(specs, anchored)
    roots, main = _components(specs, anchored)
    loose = [i for i, r in enumerate(roots) if r != main]
    if loose:
        # crumbs: a couple of plates inside the body that nothing holds (footing left beside a slope or an opening)
        groups_ = {}
        for i in loose:
            groups_.setdefault(roots[i], []).append(i)
        drop = set()
        for g in groups_.values():
            if len(g) <= 3 and sum(len(specs[i]["cells"]) * specs[i]["h"] for i in g) <= 12 \
                    and all(specs[i]["kind"] != "cap" for i in g):
                drop.update(g)
        if drop:
            specs = [t for i, t in enumerate(specs) if i not in drop]
            roots, main = _components(specs, [])
            if anchored:
                roots, main = _components(specs, [i for i, t in enumerate(specs) if any(
                    b.topcells.get((c[0], c[1], round(float(t["z"]), 3))) is not None for c in t["cells"])])
            loose = [i for i, r in enumerate(roots) if r != main]
    counts = {"bricks": sum(1 for t in specs if t["kind"] == "brick"),
              "plates": sum(1 for t in specs if t["kind"] == "plate"),
              "tiles": sum(1 for t in specs if t["kind"] == "tile"),
              "caps": sum(1 for t in specs if t["kind"] == "cap")}

    made = []
    named = {}
    for s in sorted(specs, key=lambda t: (t["z"], min(c[1] for c in t["cells"]), min(c[0] for c in t["cells"]))):
        if s["kind"] == "cap":
            if "rot" in s:
                made.append(frame.add(s["pid"], s["pos"][0], s["pos"][1], s["z"], s["col"], rot=s["rot"]))
            else:
                made.append(frame.add(s["pid"], s["pos"][0], s["pos"][1], s["z"], s["col"], facing=s["facing"]))
            if s.get("name"):
                named[s["name"]] = made[-1]
        else:
            x, y, w, d = s["rect"]
            if s["kind"] == "tile" and w == 1 and d == 1 and (int(x), int(y), int(s["z"])) in round_tiles:
                made.append(frame.add(CORNER_TILE, x, y, s["z"], s["col"],
                                      rot=round_tiles[(int(x), int(y), int(s["z"]))]))
                continue
            pid = TABLES[s["kind"]][(max(w, d), min(w, d))]
            info = b.info(pid)
            rot = 0 if (abs(info["w"] - w) < 1e-6 and abs(info["d"] - d) < 1e-6) else 90
            made.append(frame.add(pid, x, y, s["z"], s["col"], rot=rot))
    for (x_, y_, z_, col_, rot_) in rail_round:
        made.append(frame.add(CORNER_TILE, x_, y_, z_, col_, rot=rot_))
    if loose:
        groups = len({roots[i] for i in loose})
        zs_ = sorted({specs[i]["z"] for i in loose})
        where = []
        for i in loose[:5]:
            cl = specs[i]["cells"]
            where.append(f"x {min(c[0] for c in cl)}..{max(c[0] for c in cl) + 1}, y {min(c[1] for c in cl)}.."
                         f"{max(c[1] for c in cl) + 1}, z {specs[i]['z']}")
        b.notes.append(f"shell(): {len(loose)} pieces in {groups} group(s) have no stud connection to the main body "
                       f"(at {'; '.join(where)}{'; ...' if len(loose) > 5 else ''}). The body is too thin there: a "
                       f"skin only 1 plate thick over a wheel well or opening, or shapes that only touch side by "
                       f"side. Leave at least 3 plates of body over a wheel well or cut, and let shapes overlap by at "
                       f"least 1 stud and 2 plates.")
    for sc_ in screens:
        if sc_.get("header") is True:
            # the strip along the top of the glass takes the colour of the roof right behind it
            step_ = 1 if sc_["facing"] == "front" else -1
            jr = int(math.floor(sc_["back_y"])) - lo[1] if step_ > 0 else int(math.ceil(sc_["back_y"])) - 1 - lo[1]
            i0_, i1_ = max(sc_["x"] - lo[0], 0), min(sc_["x"] + sc_["width"] - lo[0], nx)
            pool = []
            for jj in (jr, jr + step_, jr + 2 * step_):
                if not 0 <= jj < ny:
                    continue
                for ii in range(i0_, i1_):
                    ks = np.nonzero(F[ii, jj, :])[0]
                    if len(ks) and not _is_trans(int(C[ii, jj, ks[-1]])):
                        pool.append(int(C[ii, jj, ks[-1]]))
                if pool:
                    break
            sc_["header"] = max(set(pool), key=pool.count) if pool else main_code
        made.extend(_fit.build_screen(frame, sc_))
    for a in arches:
        for (pid_, cell_, z_, rot_) in a.pop("fill", []):
            made.append(frame.add(pid_, cell_[0], cell_[1], z_, a["col"], rot=rot_))
        if a.get("anchor") and a["anchor"] in named:
            made.extend(_fit.build_wing(frame, a, named.pop(a["anchor"])))
    lid_parts = {}
    for ld_ in lids:
        got_ = _fit.build_lid(frame, ld_)
        made.extend(got_["parts"])
        lid_parts[ld_["name"]] = got_
        if got_.get("plate") is not None:
            named[ld_["name"] + "_plate"] = got_["plate"]
    info = dict(counts, loose=len(loose), panels=panels_made, arches=len(arches), screens=len(screens),
                lids=len(lids))
    out = Shell(made, F, C, (lo[0], lo[1], lo[2]), info)
    out.studs = named
    out.screens = screens
    out.lids = lid_parts
    return out
