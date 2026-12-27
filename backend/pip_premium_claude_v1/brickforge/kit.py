"""Detail assemblies for display vehicles: seats, a dashboard with a steering wheel, door mirrors, headlights, an
antenna. Each one is a short, proven recipe (every part stud- or axle-connected, checked for collisions) that the
author places with one call, instead of improvising it from loose tiles.

The recipes are generic techniques seen across many official display cars (reclined seat backs from tall slope bricks,
the small Technic steering wheel on an axle, a clear dish on a round plate for a headlight, a headlight brick as a
mirror housing); none copies an assembly of a particular set."""
from __future__ import annotations

import numpy as np

from . import STUD, PLATE
from .api import BuildError, Part

DOC = """Detail kit (each call places a small proven assembly; every part is connected - use these instead of
improvising the same thing from loose tiles):
lamp(anchor, facing, lens="trans clear", ring="chrome silver", size=None) -> parts
  Round lamps on the side studs of an anchor or a list of anchors. On a 2 x 2 anchor - stud(name, "front", x=..,
  z=.., w=2, rows=2) - one round 2 x 2 headlight (a clear dish on a chrome plate). On any other anchor a 1 x 1 lamp
  on every stud: spot lamp, indicator (lens="trans orange"), tail lamp (lens="trans red", ring="red").
  size=3: one large lamp on each 1 x 1 or 2 x 2 anchor - a bright dome 3 studs across with a flat clear lens,
  standing 3 plates proud: the headlight of a big display car (body 12 studs wide or more). Its rim lies against the
  wall, so the wall is flat for 1 stud all round the anchor (no other anchor, tile or lamp there).
  A lens is see-through - "trans clear" for headlights and spot lamps - so that the bright reflector shows
  through it; an opaque white or yellow disc reads as a blank button, not as a lamp.
grille(anchor, facing, color="chrome silver", bars="horizontal") -> parts
  Slatted 1 x 2 grille tiles over all side studs of one or several anchors (a list of neighbouring anchors makes one
  grille). Two 2 x 2 anchors side by side give a grille 4 studs wide and 2 studs (5 plates) tall; three give 6 wide.
  bars="vertical" stands the tiles up (needs 2 x 2 anchors).
bumper(anchor, facing, color="metallic silver", proud=1, spacer="black") -> parts
  A thin bright bar on a row of anchors: smooth tiles standing upright on all their side studs, 1 stud tall (from
  0.5 to 3 plates above the anchors' underside) and 0.4 studs thick, standing proud of the body on `proud` plates
  of the spacer colour. The way to make a bumper blade, a sill or waist trim strip: put anchors side by side across
  the nose at bumper height - stud("bump", "front", x=1, z=7, w=4) plus its mirror image and a middle one with
  mirror=False - and call bumper([st["bump"], st["bump_c"], st["bump_m"]], "front"). Every tile length exists in
  "metallic silver"; a drawn solid in a silver colour does not (it comes out as a thick slab of mixed greys).
door_mirror(anchor, side, color, glass="chrome silver") -> parts
  A door mirror on a 1 x 1 anchor in the door, stud(name, "left", y=.., z=..): stalk, housing, mirror glass facing
  the rear; it stands 2 studs out. side = "left" or "right" (the mirrored anchor is name + "_m").
antenna(x, y, z, color="black", lean=0) -> parts
  A whip antenna on the stud at cell (x, y); z = top of the part that stud belongs to (body.top(x, y)); keep that
  stud with shell(..., studs=[(x, y, x + 1, y + 1)]). lean=0: the tall 4.4 stud whip, upright. lean=20..50: a short
  whip on a ball base, leaning back that many degrees.
seat(x, y, z, color, w=4, back=3, headrest=True, facing="front") -> parts
  A seat standing on floor studs: cushion, reclined back, headrest. (x, y, z) = its minimum corner; w studs across
  (2 to 12; 4 = one seat, 8 to 12 = a bench), 4 studs front to back, 18 plates tall (back=2: 15, for low cars;
  headrest=False: 4 less - and studs on top).
dashboard(x, y, z, w, h, color="black", wheel_x=None, wheel="black") -> parts
  A dashboard wall 1 stud deep, w wide, h plates tall (a multiple of 3), standing on floor studs at z, tiled on top,
  with the steering wheel on a real axle at column wheel_x. The car's own right-hand side is at small x (its front
  faces the viewer), so right-hand drive is wheel_x near x and left-hand drive near x + w - 2. The wheel faces the
  driver and reaches 3.6 studs behind y; its rim is 3.2 studs across and reaches from 5.25 plates below the top of
  the wall to 2.75 above it. Make the top of the wall level with the foot of the windscreen or a little lower.
interior(body, color="tan", trim="black", drive="left", bench=True, lever=True) -> dict
  The whole interior in one call, measured into the free space of the cabin - every piece is checked against the
  body before it is placed, so nothing collides: a dashboard (colour trim) under the windscreen with the steering
  wheel on the drive side ("left" or "right"-hand drive), two front seats behind it, a rear bench where the cabin
  is long enough, and a gear lever. Use this for any car, van or truck cab; place seat() and dashboard() yourself
  only for unusual layouts. A note says what did not fit and why. color is the upholstery: through clear glass
  black or dark grey seats on a dark floor read as an empty hole, so unless the request names the upholstery
  choose one that contrasts with the body and the floor (tan, dark tan, medium nougat, light bluish grey, red,
  white)."""

SLOPE2 = {3: ("3684", 9), 2: ("3678b", 6)}        # 2 wide tall slope, by bricks tall
SLOPE1 = {3: ("4460b", 9), 2: ("60481", 6)}
TILE2 = {2: "3068b", 3: "26603", 4: "87079", 6: "69729"}
PLATE1 = {2: "3023", 3: "3623", 4: "3710", 6: "3666", 8: "3460", 10: "4477", 12: "60479"}
BRICK1 = {1: "3005", 2: "3004", 3: "3622", 4: "3010", 6: "3009", 8: "3008", 10: "6111", 12: "6112"}
TILE1 = {1: "3070b", 2: "3069b", 3: "63864", 4: "2431", 6: "6636", 8: "4162"}


def _split(n, sizes):
    """n as a sum of allowed piece lengths, fewest pieces first."""
    from .shell import _split_len
    return _split_len(int(n), list(sizes)) or []


def _whole(name, **vals):
    for k, v in vals.items():
        if v is None or abs(v - round(v)) > 1e-6:
            raise BuildError(f"{name}(): {k} must be a whole number (it stands on the stud grid), got {v!r}")
    return [int(round(v)) for v in vals.values()]


def _basis(yv, zv):
    """Rotation whose columns are the images of the part's own x, y (down) and z axes."""
    yv, zv = np.array(yv, dtype=float), np.array(zv, dtype=float)
    return np.stack([np.cross(yv, zv), yv, zv], axis=1)


def _put(frame, pid, colour, R, origin):
    """Place a part with rotation R so that its own origin lands on `origin` (frame LDraw coordinates)."""
    b = frame.b
    info = b.info(pid)
    L = np.eye(4)
    L[:3, :3] = R
    L[:3, 3] = np.array(origin, dtype=float)
    h = b.place(info, b.colour(colour), frame.M @ L, frame, 0.5, 0.5, 0, 0, info["w"], info["d"])
    bb = h.bounds
    h.x, h.y, h.z = bb[0], bb[1], bb[2]
    return h


def _local(frame, world_pts):
    """World LDraw points -> the frame's LDraw coordinates."""
    Mi = np.linalg.inv(frame.M)
    P = np.asarray(world_pts, dtype=float)
    return P @ Mi[:3, :3].T + Mi[:3, 3]


OUT = {"left": (-1.0, 0.0, 0.0), "right": (1.0, 0.0, 0.0), "front": (0.0, 0.0, -1.0), "back": (0.0, 0.0, 1.0)}


def _side_studs(frame, anchor, direction, name):
    if not isinstance(anchor, Part):
        raise BuildError(f"{name}(): give the anchor part, e.g. body.studs['lamp'] (made with stud() in the shapes)")
    base, ax = anchor._studs_world()
    Mi = np.linalg.inv(frame.M)
    d = np.array(OUT[direction])
    sel = [k for k in range(len(base)) if float((Mi[:3, :3] @ ax[k]) @ d) > 0.7]
    if not sel:
        raise BuildError(f"{name}(): that anchor has no studs facing {direction}")
    return _local(frame, base[sel])


def seat(frame, x, y, z, color, w=4, back=3, headrest=True, facing="front"):
    x, y, z, w = _whole("seat", x=x, y=y, z=z, w=w)
    if not 2 <= w <= 12:
        raise BuildError("seat(): w is 2 to 12 studs")
    if back not in SLOPE2:
        raise BuildError("seat(): back is 3 or 2 (bricks tall)")
    if facing not in ("front", "back"):
        raise BuildError("seat(): facing is 'front' or 'back'")
    front = facing == "front"
    yc = y if front else y + 2                                     # cushion rows
    yb = y + 2 if front else y                                     # the two rows under the back
    yt = y + 3 if front else y                                     # the row of studs on top of the back
    made = []
    made += frame.block(x, y, z, w, 4, 3, color)                   # base, one brick tall
    made += frame.block(x, y, z + 3, w, 4, 1, color, kind="plate")  # ties the base
    at = x
    for n in _split(w, TILE2):
        made.append(frame.add(TILE2[n], at, yc, z + 4, color))     # cushion: two rows, smooth
        at += n
    at = x
    tall = SLOPE2[back][1]
    for n in [2] * (w // 2) + [1] * (w % 2):
        pid = (SLOPE2 if n == 2 else SLOPE1)[back][0]
        made.append(frame.add(pid, at, yb, z + 4, color, facing=facing))   # reclined back
        at += n
    top = z + 4 + tall
    at = x
    for n in _split(w, PLATE1):
        made.append(frame.add(PLATE1[n], at, yt, top, color))      # ties the back pieces along their top
        at += n
    if headrest:
        for x0 in ([x + w // 2 - 1] if w <= 5 else [x + 1, x + w - 3]):
            made.append(frame.add("3004", x0, yt, top + 1, color))
            made.append(frame.add("3069b", x0, yt, top + 4, color))
    return made


def dashboard(frame, x, y, z, w, h, color="black", wheel_x=None, wheel="black"):
    x, y, z, w, h = _whole("dashboard", x=x, y=y, z=z, w=w, h=h)
    if h < 3 or h % 3:
        raise BuildError("dashboard(): h is a multiple of 3 plates (whole brick courses)")
    if w < 2:
        raise BuildError("dashboard(): w is at least 2 studs")
    made = []
    courses = h // 3
    for c in range(courses - 1):
        made += frame.block(x, y, z + 3 * c, w, 1, 3, color)
    zt = z + 3 * (courses - 1)                                      # the top course carries the steering column
    if wheel_x is None:
        made += frame.block(x, y, zt, w, 1, 3, color)
    else:
        wx = int(round(wheel_x))
        if not (x <= wx and wx + 2 <= x + w):
            raise BuildError(f"dashboard(): wheel_x must leave the 2-stud column brick inside the dashboard "
                             f"(x {x}..{x + w - 2})")
        if wx - x:
            made += frame.block(x, y, zt, wx - x, 1, 3, color)
        made.append(frame.add("32064a", wx, y, zt, color))
        if x + w - (wx + 2):
            made += frame.block(wx + 2, y, zt, x + w - (wx + 2), 1, 3, color)
        cx = STUD * (wx + 1.0)
        cy = -PLATE * zt - 14.0
        z0 = STUD * y
        made.append(_put(frame, "4519", "light bluish grey", _basis((0, 1, 0), (-1, 0, 0)), (cx, cy, z0 + 30.0)))
        # the wheel's rim faces the driver (+y): its own top (-y) points back
        made.append(_put(frame, "2819", wheel, _basis((0, 0, -1), (0, 1, 0)), (cx, cy, z0 + 68.0)))
    at = x
    for n in _split(w, TILE1):
        made.append(frame.add(TILE1[n], at, y, z + h, color))
        at += n
    return made


def _anchors(anchor, name):
    items = list(anchor) if isinstance(anchor, (list, tuple)) else [anchor]
    if not items or not all(isinstance(a, Part) for a in items):
        raise BuildError(f"{name}(): give the anchor part(s), e.g. body.studs['lamp'] (made with stud() in the shapes)")
    return items


def lamp(frame, anchor, facing, lens="trans clear", ring="chrome silver", size=None):
    """Round lamps on side studs: one 2 x 2 lamp on a 2 x 2 anchor, otherwise a 1 x 1 lamp on every stud; size=3
    makes one large lamp (a bright dome 3 studs across with a clear lens) on each 1 x 1 or 2 x 2 anchor."""
    if facing not in OUT:
        raise BuildError("lamp(): facing is 'front', 'back', 'left' or 'right'")
    if size not in (None, 1, 2, 3):
        raise BuildError("lamp(): size is 3 (a large lamp, 3 studs across) or left out (2 x 2 on a 2 x 2 anchor, "
                         "1 x 1 on every other stud)")
    o = np.array(OUT[facing])
    up = np.array((0.0, -1.0, 0.0))
    R = _basis(-o, up)                                              # the part's top (-y) points out of the face
    made = []
    for a in _anchors(anchor, "lamp"):
        pts = _side_studs(frame, a, facing, "lamp")
        span = pts.max(axis=0) - pts.min(axis=0)
        square = len(pts) == 4 and abs(span[1] - 20.0) < 1.0 and abs(max(span[0], span[2]) - 20.0) < 1.0
        if size == 3:
            if not (square or len(pts) == 1):
                raise BuildError("lamp(size=3): the large lamp sits on a 1 x 1 anchor - stud(name, facing, x=.., "
                                 "z=..) - or on a 2 x 2 one (w=2, rows=2); this anchor has "
                                 f"{len(pts)} studs on that face")
            c = pts.mean(axis=0)
            # a spacer plate lifts the dome so that its rim, which hangs one plate below its socket, meets the wall
            made.append(_put(frame, "18674" if square else "6141", ring, R, c + 8.0 * o))
            made.append(_put(frame, "43898", ring, R, c + 16.0 * o))   # the dome: reflector and bright rim
            made.append(_put(frame, "14769", lens, R, c + 24.0 * o))   # a flat 2 x 2 lens on the dome's stud
        elif square and size in (None, 2):
            o1 = pts.mean(axis=0) + 8.0 * o
            made += [_put(frame, "18674", ring, R, o1), _put(frame, "4740", lens, R, o1 + 8.0 * o)]
        else:
            for q in pts:
                o1 = q + 8.0 * o
                made += [_put(frame, "6141", ring, R, o1), _put(frame, "98138", lens, R, o1 + 8.0 * o)]
    return made


def headlight(frame, anchor, facing, lens="trans clear", ring="chrome silver", size=None):
    return lamp(frame, anchor, facing, lens=lens, ring=ring, size=size)


def grille(frame, anchor, facing, color="chrome silver", bars="horizontal"):
    """Grille tiles (1 x 2, slatted) over the side studs of one or more anchors."""
    if facing not in OUT:
        raise BuildError("grille(): facing is 'front', 'back', 'left' or 'right'")
    if bars not in ("horizontal", "vertical"):
        raise BuildError("grille(): bars is 'horizontal' or 'vertical'")
    o = np.array(OUT[facing])
    up = np.array((0.0, -1.0, 0.0))
    u = np.cross(up, o)                                             # along the face
    pts = np.concatenate([_side_studs(frame, a, facing, "grille") for a in _anchors(anchor, "grille")])
    key = {}
    for q in pts:
        key[(int(round(float(q @ u) / 10.0)), int(round(float(q @ up) / 10.0)))] = q
    step = (2, 0) if bars == "horizontal" else (0, 2)               # the slats run along the tile: lay it flat
    used = set()                                                    # for horizontal bars, stand it up for vertical
    made = []
    long_axis = u if bars == "horizontal" else up
    R2 = _basis(-o, np.cross(long_axis, -o))
    R1 = _basis(-o, up)
    for k in sorted(key):
        if k in used:
            continue
        k2 = (k[0] + step[0], k[1] + step[1])
        if k2 in key and k2 not in used:
            used |= {k, k2}
            mid = (key[k] + key[k2]) / 2.0
            made.append(_put(frame, "2412b", color, R2, mid + 8.0 * o))
    for k in sorted(key):
        if k not in used:
            used.add(k)
            made.append(_put(frame, "3070b", color, R1, key[k] + 8.0 * o))
    return made


def bumper(frame, anchor, facing, color="metallic silver", proud=1, spacer="black"):
    """A thin bright bar: smooth tiles standing upright on a row of side studs (bumper blade, trim strip, sill)."""
    if facing not in OUT:
        raise BuildError("bumper(): facing is 'front', 'back', 'left' or 'right'")
    if proud not in (0, 1, 2):
        raise BuildError("bumper(): proud is 0, 1 or 2 (plates between the body and the bar)")
    o = np.array(OUT[facing])
    up = np.array((0.0, -1.0, 0.0))
    u = np.cross(up, o)                                             # along the face
    pts = np.concatenate([_side_studs(frame, a, facing, "bumper") for a in _anchors(anchor, "bumper")])
    rows = {}
    for q in pts:
        rows.setdefault(int(round(float(q @ up) / 2.0)), []).append(q)
    R = _basis(-o, np.cross(u, -o))                                 # the long axis of the piece runs along the face
    made = []
    for key in sorted(rows):
        row = sorted(rows[key], key=lambda q: float(q @ u))
        runs = [[row[0]]]
        for q in row[1:]:
            if abs(float((q - runs[-1][-1]) @ u) - STUD) < 0.5 and abs(float((q - runs[-1][-1]) @ o)) < 0.5:
                runs[-1].append(q)
            else:
                runs.append([q])
        for run in runs:
            at = 0
            for n in _split(len(run), TILE1):
                mid = np.mean(run[at:at + n], axis=0)
                at += n
                for lvl in range(proud):
                    made.append(_put(frame, PLATE1.get(n, "3024"), spacer, R, mid + 8.0 * (lvl + 1) * o))
                made.append(_put(frame, TILE1[n], color, R, mid + 8.0 * (proud + 1) * o))
    return made


def door_mirror(frame, anchor, side, color, glass="chrome silver"):
    if side not in ("left", "right"):
        raise BuildError("door_mirror(): side is 'left' or 'right'")
    pts = _side_studs(frame, anchor, side, "door_mirror")
    s = pts[0]
    o = np.array(OUT[side])
    back = np.array((0.0, 0.0, 1.0))
    R1 = _basis(-o, back)                                           # studs point out from the door
    o1 = s + 8.0 * o
    made = [_put(frame, "6141", color, R1, o1)]                     # stalk
    R2 = _basis(-o, -back)                                          # side-stud brick: its side stud faces the rear
    o2 = o1 + 24.0 * o
    made.append(_put(frame, "87087", color, R2, o2))                # housing
    sb = o2 + R2 @ np.array((0.0, 10.0, -10.0))
    R3 = _basis(-back, np.array((0.0, -1.0, 0.0)) if side == "left" else np.array((0.0, 1.0, 0.0)))
    made.append(_put(frame, "3070b", glass, R3, sb + 8.0 * back))   # mirror glass
    made.append(_put(frame, "3070b", color, R1, o2 + 8.0 * o))      # end cap
    return made


def antenna(frame, x, y, z, color="black", lean=0):
    x, y, z = _whole("antenna", x=x, y=y, z=z)
    if not lean:
        return [frame.add("3957a", x, y, z, color)]
    if not 10 <= lean <= 60:
        raise BuildError("antenna(): lean is 0 (upright whip) or 10 to 60 degrees")
    base = frame.add("4592", x, y, z, color)
    p = _local(frame, [base.placement.M[:3, 3]])[0]
    import math
    c, s = math.cos(math.radians(lean)), math.sin(math.radians(lean))
    R = np.array([[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]])      # the whip's top leans toward +y (back)
    return [base, _put(frame, "4593", color, R, p)]


def interior(frame, body, color="tan", trim="black", drive="left", bench=True, lever=True, wheel="black"):
    """A complete car interior fitted into the free space of a shell body: dashboard with steering wheel, two
    front seats, a rear bench where there is room, and a gear lever. Every piece is checked against the body's own
    parts before it is placed, so nothing collides; what does not fit is left out and reported in a note."""
    b = frame.b
    if drive not in ("left", "right"):
        raise BuildError("interior(): drive is 'left' or 'right' (left-hand or right-hand drive)")
    if not hasattr(body, "cabin"):
        raise BuildError("interior(): the first argument is the body returned by shell()")
    out = {"dashboard": [], "seats": [], "bench": [], "lever": [], "box": None}

    def wheel_at(x0, x1, yd, fl, h):
        """Column x for the steering wheel on a dashboard of height h in row yd, or None: the rim (3.2 studs
        across, from 5.25 plates below the top of the wall to 2.75 above it) and its axle need clear space."""
        if drive == "right":                                        # the car's own right-hand side is at small x
            order = [x for x in (x0 + 1, x0 + 2, x0, x0 + 3) if x0 <= x and x + 2 <= x1]
        else:
            order = [x for x in (x1 - 3, x1 - 4, x1 - 2, x1 - 5) if x0 <= x and x + 2 <= x1]
        for wx in order:
            if body.free(wx - 0.6, yd + 1, fl + max(h - 6, 0), wx + 2.6, yd + 4, fl + h + 3):
                return wx
        return None

    def dash_at(x0, x1, y_from, y_to, fl):
        """(row, height, wheel column) of the dashboard: the row nearest the windscreen where a wall of at
        least 2 bricks stands on the floor with the steering wheel clear behind it."""
        fallback = None
        for yd in range(y_from, y_to + 1):
            if body.stands(x0, yd, x1, yd + 1, fl) < 0.99:
                continue
            for h in (9, 6):
                if not body.free(x0, yd, fl, x1, yd + 1, fl + h + 1):
                    continue
                wx = wheel_at(x0, x1, yd, fl, h)
                if wx is not None:
                    return yd, h, wx
                if fallback is None:
                    fallback = (yd, h, None)
        return fallback

    plan = None
    for back, need in ((3, 18), (2, 15)):                           # seat height with tall and with low backs
        P = body.cabin(height=need)
        if P is None or P[2] - P[0] < 4 or P[3] - P[1] < 4:
            continue
        x0, y0, x1, y1, fl = P
        d = dash_at(x0, x1, y0 - 4, y1 - 4, fl)
        if d is None:
            continue
        sy0 = max(y0, d[0] + (4 if d[2] is not None else 2))
        if sy0 + 4 > y1:
            continue
        plan = (P, d, sy0, back, need)
        break
    if plan is None:
        P = body.cabin(height=10)
        d = dash_at(P[0], P[2], P[1], P[3] - 1, P[4]) if P is not None and P[2] - P[0] >= 4 else None
        if d is None:
            b.notes.append("interior(): the body has no free cabin space with a floor (at least 4 x 5 studs and 10 "
                           "plates of headroom) - nothing placed. Make the cabin hollow and larger.")
            return out
        out["box"] = P
        out["dashboard"] = dashboard(frame, P[0], d[0], P[4], P[2] - P[0], d[1], color=trim, wheel_x=d[2],
                                     wheel=wheel)
        b.notes.append("interior(): no room for seats behind the dashboard (two seats need 4 x 4 studs each and 15 "
                       "plates of headroom, 18 with tall backs) - only the dashboard was placed. Raise the roof or "
                       "lengthen the cabin.")
        return out
    (x0, y0, x1, y1, fl), (yd, h, wx), sy0, back, need = plan
    out["box"] = (x0, min(y0, yd), x1, y1, fl)
    out["dashboard"] = dashboard(frame, x0, yd, fl, x1 - x0, h, color=trim, wheel_x=wx, wheel=wheel)
    if wx is None:
        b.notes.append("interior(): no clear space for the steering wheel behind the dashboard - it was left out.")
    avail = x1 - x0
    sw = min(4, avail // 2)
    xd = min(max((wx if wx is not None else x0 + 1) - 1, x0), x1 - sw)     # the driver sits behind the wheel
    xp = x0 + x1 - sw - xd                                         # the passenger seat mirrors it
    if abs(xp - xd) < sw:
        xd, xp = (x0, x1 - sw) if xd <= xp else (x1 - sw, x0)
    for xs in sorted({xd, xp}):
        out["seats"] += seat(frame, xs, sy0, fl, color, w=sw, back=back)
    if lever:
        gap = sorted({xd, xp})
        cx = (gap[0] + sw + gap[-1]) // 2 if len(gap) == 2 and gap[-1] - (gap[0] + sw) >= 1 else (x0 + x1) // 2
        yl = sy0 - 2
        under_wheel = wx is not None and wx - 1 <= cx <= wx + 2
        if yl > yd and not under_wheel and body.free(cx, yl, fl, cx + 1, yl + 2, fl + 7) \
                and body.stands(cx, yl, cx + 1, yl + 1, fl) > 0.99:
            out["lever"] = antenna(frame, cx, yl, fl, color="black", lean=20)
    if bench:
        placed = False
        for yb in (sy0 + 5, sy0 + 4):                               # a low bench, 12 plates tall with its studs
            for inset in range(0, max(1, (avail - 4) // 2 + 1)):
                bx0, bx1 = x0 + inset, x1 - inset
                wb = min(bx1 - bx0, 12)
                if wb < 4:
                    break
                bx0 = bx0 + (bx1 - bx0 - wb) // 2
                if body.free(bx0, yb, fl, bx0 + wb, yb + 4, fl + 12) and body.stands(bx0, yb, bx0 + wb, yb + 4, fl) > 0.99:
                    out["bench"] = seat(frame, bx0, yb, fl, color, w=wb, back=2, headrest=False)
                    placed = True
                    break
            if placed:
                break
        if not placed:
            b.notes.append("interior(): no rear bench - it needs 4 clear studs behind the front seats on the same "
                           f"floor (z={fl}) with 12 plates of headroom. For one, lengthen the cabin or keep the "
                           "floor level further back; bench=False drops this note.")
    return out
