"""Real glass and arch elements that the body builder sets into a shell.

A drawn body is a shell of bricks, plates and slopes. Three things read badly when they are made of those: glazing,
raked screens and wheel arches. Real sets use dedicated elements for them - one windscreen element leaning on two small
hinges, thin clear wall panels, an arch brick over each wheel. This module holds the geometry of those elements;
shell() does the voxel work (the opening, the ledge the hinges stand on) and calls the build functions at the end.

Techniques, not designs: the hinge-mounted screen, panel glazing and arch bricks are standard across official display
cars (surveyed from LDraw Official Model Repository files of several sets; see data/refs/sources.json)."""
from __future__ import annotations

import math

import numpy as np

from . import STUD, PLATE
from .api import BuildError
from .ldraw import library
from .validate import part_connectors, KID

# windscreen elements: id -> (width in studs, bricks tall)
SCREENS = {"6267": (12, 4), "65735": (10, 4), "24607": (10, 3), "64453": (6, 3), "4176": (6, 2), "2352": (4, 3),
           "3823": (4, 2)}
HINGE_BASE, HINGE_TOP = "3937", "3938"
PIN_UP = 14.0             # LDU from the underside of the hinge base to the hinge pin
PIN_DOWN = 10.0           # LDU from the stud plane of the hinge top down to the pin
LEDGE = 3                 # plates from the ledge the hinge stands on up to the sill
HEADER = {12: ("6636", "6636"), 10: ("6636", "2431"), 6: ("6636",), 4: ("2431",)}
HEADER_LEN = {"6636": 6, "2431": 4}
DASH = {12: (6, 6), 10: (6, 4), 6: (6,), 4: (4,)}             # shelf tiles behind the hinges, 2 deep
DASH_TILE = {6: "69729", 4: "87079"}

# clear wall panels with studs on top: (studs long, plates tall, id), tried in this order
PANELS = [(4, 9, "60581"), (2, 9, "87544"), (4, 6, "14718"), (2, 6, "87552")]
PANEL_HEIGHTS = (9, 6)

# arch bricks over a wheel, by wheel size: id, studs long, plates tall, plates from its base to the top of its opening
ARCHES = {"3.0": ("92950", 6, 3, 2), "3.8": ("92950", 6, 3, 2), "4.6": ("16577", 8, 6, 5), "5.4": ("16577", 8, 6, 5),
          "5.4w": ("16577", 8, 6, 5)}
# a thin flared arch strip (a wheel-arch trim standing half a stud proud of the body side), for any wheel size:
# 6 studs long, a stair of 1, 2, 3, 3, 2, 1 plates with the arch under it; its lip points to the part's +x
ARCH_FLARE = ("62361", 6, 3, 2)
FLARE_STEPS = [(0, 1), (1, 2), (2, 3), (2, 3), (1, 2), (0, 1)]      # per cell: plates of opening, top of the strip
# a round wing: two quarter-ring bricks with a curved top, on their sides on the side studs of one 1 x 4 brick set
# into the body wall over the wheel - the separate bulged wing of large display cars (seen on the quarter rings over
# the wheels of an official Beetle; here in the sizes that fit these tyres). wheel size -> ring part, its outer
# radius (studs), LDU the ring centre lies above the axle line, plates from the mount's underside up to the stud
# brick. The side studs of that brick (14 LDU above its underside) fix the heights: 8k + 14 = 14 + lift + 70.
RINGS = {"4.6": ("5651", 4, -6.0, 8), "5.4": ("5651", 4, 2.0, 9), "5.4w": ("5651", 4, 2.0, 9)}
RING_ANCHOR = "30414"                                      # brick 1 x 4 with 4 side studs
RING_THICK = 24.0                                          # LDU the ring stands proud of the body side


class Fitting(dict):
    """A shape for shell() that also answers questions about itself: ws.top_z, ws.line, ..."""

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k)


def _rx(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


RY180 = np.array([[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]])


def _element(pid):
    """Measured facts of a windscreen element in its own coordinates (LDU; y down, z back)."""
    lib = library()
    fn = lib.fname(pid)
    lo, hi = lib.bbox(fn)
    pc = part_connectors(fn)
    ast = pc["pos"][pc["kind"] == KID["astud"]]
    stu = pc["pos"][pc["kind"] == KID["stud"]]
    if not len(ast):
        raise BuildError(f"screen(): {pid} has no studs underneath to stand on")
    H = float(ast[:, 1].max())
    rows = {}
    for p in ast:
        rows.setdefault(round(float(p[2]), 1), []).append(float(p[0]))
    zf = min(rows, key=lambda r: (-len(rows[r]), r))          # the full row; the front one if two are full
    zs = float(np.median(stu[:, 2])) if len(stu) else float(hi[2]) - 10.0
    ztf = zs - 10.0                                            # front edge of the top rim
    return {"file": fn, "H": H, "z0": float(lo[2]), "z1": float(hi[2]), "zf": zf, "zs": zs, "ztf": ztf,
            "half": float(hi[0]), "own": math.degrees(math.atan2(ztf - float(lo[2]), H)),
            "top_studs": sorted({round(float(p[0]), 1) for p in stu})}


def screen(facing, x, y, z, width=12, tall=None, rake=40, color="trans clear", header=None, shelf="black",
           part=None, hinge="black", pillars=None, corner=None):
    """A real windscreen element set into the body: 'front' = windscreen, 'back' = rear window.

    pillars=colour frames it: a straight pillar of slope bricks on each side, a header strip of tiles in the same
    colour along its top edge (header=colour; off by default, the rail of roof() is the header) and the corner
    behind each pillar filled in the pillar colour (the default), glazed with small clear bricks (corner="glass")
    or left open (corner="open")."""
    if facing not in ("front", "back"):
        raise BuildError("screen(): facing is 'front' (a windscreen, leaning back) or 'back' (a rear window)")
    for name, v in (("x", x), ("y", y), ("z", z)):
        if v is None or abs(v - round(v)) > 1e-6:
            raise BuildError(f"screen(): {name} must be a whole number (the element stands on the stud grid), got {v!r}")
    x, y, z = int(round(x)), int(round(y)), int(round(z))
    if part is None:
        opts = [(pid, w, t) for pid, (w, t) in SCREENS.items() if w == int(width) and (tall is None or t == int(tall))]
        if not opts:
            have = sorted({(w, t) for (w, t) in SCREENS.values()})
            raise BuildError(f"screen(): no element {width} studs wide" + (f" and {tall} bricks tall" if tall else "") +
                             f"; sizes (studs wide, bricks tall): {have}")
        pid = max(opts, key=lambda o: o[2])[0]
    else:
        pid = str(part)
    e = _element(pid)
    W = int(round(2 * e["half"] / STUD))
    upright = rake is None or (float(rake) - e["own"]) < 3.0
    theta = 0.0 if upright else float(rake) - e["own"]
    if header is None:
        header = False
    if corner not in (None, False, "open", "glass", "body"):
        raise BuildError("screen(): corner is 'glass' (the corner behind each pillar is glazed), 'body' (filled in "
                         "the pillar colour) or 'open'")
    if corner is None:                                         # a solid foot behind every pillar: small clear bricks
        corner = "body"                                        # there ("glass") read as a busy stair, not as a window
    if corner in (False, "open"):
        corner = None
    if theta > 44.0:
        raise BuildError(f"screen(): rake {rake} is too flat for a hinged element (max {44 + e['own']:.0f} degrees "
                         f"from upright for this one)")
    sgn = 1.0 if facing == "front" else -1.0
    if upright:
        ay, az = e["H"], e["z0"]                               # the lower front edge stands on the sill line
        pin_y = float(y) if facing == "front" else float(y + 1)
        pin_z = float(z)
    else:
        ay, az = e["H"] + PIN_DOWN, e["zf"]
        pin_y = y + 0.5
        pin_z = (z - LEDGE) + PIN_UP / PLATE
    c, s_ = math.cos(math.radians(theta)), math.sin(math.radians(theta))

    def pt(yl, zl):
        """Element-local (y down, z back) -> build (y, z)."""
        dy, dz = yl - ay, zl - az
        wy = c * dy + s_ * dz
        wz = -s_ * dy + c * dz
        return (pin_y + sgn * wz / STUD, pin_z - wy / PLATE)

    foot = pt(e["H"], e["z0"])
    top = pt(0.0, e["ztf"])
    rear = pt(0.0, e["z1"])
    cover = 12.0 if header else 5.0                            # header tile, or just the studs
    poly = [pt(e["H"], e["z0"]), pt(e["H"], e["z1"]), pt(-cover, e["z1"]), pt(-cover, e["z0"])]
    high = max(p[1] for p in poly)
    rail_z = int(math.ceil(high - 1e-6))                       # the lowest level plate that clears glass and header
    out = Fitting(t="screen", fitting=True, facing=facing, x=x, y=y, z=z, part=pid, width=W, color=color,
                  header=header, shelf=shelf, hinge=hinge, pillars=pillars, theta=theta, upright=upright,
                  corner=corner, rail_z=rail_z,
                  pin=(pin_y, pin_z),
                  pivot=(ay, az), poly=poly, elem=e,
                  rake=round(theta + e["own"], 1), foot=(round(foot[0], 2), round(foot[1], 2)),
                  top=(round(top[0], 2), round(top[1], 2)), top_y=round(top[0], 2), top_z=round(top[1], 2),
                  back_y=round(rear[0], 2), high_z=round(high, 2),
                  roof_z=rail_z + (3 if (pillars and not upright) else 2),
                  line=[(round(foot[0], 2), round(foot[1], 2)), (round(top[0], 2), round(top[1], 2))])
    return out


def screen_cells(s, lo, shape):
    """Which cells of the body grid a screen clears and which it needs solid.

    Returns (void, air, solid) boolean grids: void = the element and its hinges (counts as inside the body), air =
    whatever stood in front of the glass above the sill (becomes outside), solid = the ledge the hinges stand on, the
    wall in front of it and the lower shelf behind it."""
    nx, ny, nz = shape
    void = np.zeros(shape, dtype=bool)
    air = np.zeros(shape, dtype=bool)
    solid = np.zeros(shape, dtype=bool)
    front = s["facing"] == "front"
    i0, i1 = max(s["x"] - lo[0], 0), min(s["x"] + s["width"] - lo[0], nx)
    if i0 >= i1:
        return void, air, solid
    jh = s["y"] - lo[1]
    ksill = s["z"] - lo[2]
    kbase = ksill if s["upright"] else ksill - LEDGE
    poly = s["poly"]
    ktop = int(math.ceil(max(p[1] for p in poly) - lo[2] + 0.25))
    step = 1 if front else -1

    def span(zc):
        """y extent of the element at height zc (build plates), or None."""
        ys = []
        n = len(poly)
        for q in range(n):
            (y0, z0), (y1, z1) = poly[q], poly[(q + 1) % n]
            if (z0 - zc) * (z1 - zc) <= 0 and abs(z1 - z0) > 1e-9:
                ys.append(y0 + (y1 - y0) * (zc - z0) / (z1 - z0))
        return (min(ys), max(ys)) if ys else None

    for k in range(max(kbase, 0), min(ktop, nz)):
        zc = k + lo[2]
        ext = [e for e in (span(zc + f) for f in (0.02, 0.5, 0.98)) if e]
        ymin = min(e[0] for e in ext) - 0.05 if ext else None
        ymax = max(e[1] for e in ext) + 0.05 if ext else None
        for j in range(ny):
            y0c, y1c = j + lo[1], j + lo[1] + 1.0              # the cell's extent along y
            behind = (j >= jh) if front else (j <= jh)         # at or behind the foot of the glass
            if (not s["upright"] and j == jh) or (ext and behind and ((y0c < ymax) if front else (y1c > ymin))):
                void[i0:i1, j, k] = True
            elif k >= ksill and 1 <= (jh - j) * step <= 4:
                air[i0:i1, j, k] = True                        # nothing may stand in front of the glass
    if s["upright"]:
        # the element stands on the body: two layers under its foot must be there
        d = int(round((s["elem"]["z1"] - s["elem"]["z0"]) / STUD))
        for j in ([jh + t for t in range(d)] if front else [jh - t for t in range(d)]):
            if 0 <= j < ny:
                solid[i0:i1, j, max(ksill - 2, 0):max(ksill, 0)] = True
        return void, air, solid
    wall = jh - step
    for j, (z0, z1) in ((wall, (kbase - 2, ksill)), (jh, (kbase - 2, kbase)), (jh + step, (kbase - 3, kbase - 1)),
                        (jh + 2 * step, (kbase - 3, kbase - 1))):
        if 0 <= j < ny:
            solid[i0:i1, j, max(z0, 0):max(z1, 0)] = True
    for j in (jh + step, jh + 2 * step):                       # the shelf behind the hinges lies one plate lower
        if 0 <= j < ny and 0 <= kbase - 1 < nz:
            void[i0:i1, j, kbase - 1] = True
    return void, air, solid


PILLAR = {3: "3040b", 6: "60481", 9: "4460b"}             # plates of rise per stud of lean -> slope brick 2 x 1


def pillar_run(s, under):
    """The pieces of a pillar that follows the glass of a raked screen from its sill up to the height `under` (the
    underside of the roof): (u0, rises, gap) - the row its foot stands in, counted along the lean, the rise in plates
    of each slope brick and the plates that make up the rest of the height - or None if no run of pieces fits."""
    step = 1 if s["facing"] == "front" else -1
    (fy, fz), (ty, tz) = s["line"]
    if abs(tz - fz) < 1e-6:
        return None
    zs = int(s["z"])

    def ul(zb):
        return step * (fy + (zb - fz) * (ty - fy) / (tz - fz))
    u0 = int(math.floor(ul(zs) + 0.35))
    seq, z = [], zs
    for n in range(8):
        D = min(PILLAR, key=lambda d: (abs((u0 + n + 1) - ul(z + d)), d))
        fit = [d for d in sorted(PILLAR, reverse=True) if d <= D and 0 <= under - (z + d) <= 2]
        if fit:
            return u0, seq + [fit[0]], int(under - (z + fit[0]))
        if under - z < 3:
            return None
        seq.append(D)
        z += D
    return None


def roof_end(s, under):
    """Where a roof whose underside is at `under` ends over a screen, so that pillar, glass and roof meet: the y of
    its edge (a whole stud). With pillars it is the row the top of the pillar stands in; without, where the line of
    the glass reaches the roof."""
    step = 1 if s["facing"] == "front" else -1
    run = pillar_run(s, under) if (s.get("pillars") and not s.get("upright")) else None
    if run is not None:
        return step * (run[0] + len(run[1]))
    (fy, fz), (ty, tz) = s["line"]
    y = ty if abs(tz - fz) < 1e-6 else ty + (under - tz) * (ty - fy) / (tz - fz)
    return int(math.floor(y + 0.5))


def plan_pillars(s, base, lo, skin, edge_at, edge_default):
    """Plans a straight pillar of slope bricks on each side of a raked screen, parallel to the glass, from the sill
    up to the underside of the roof. Fills s['pillar_parts'] (part, x, y, z, facing or None), s['pillar_clear'] and
    s['pillar_keep'] (grid column pieces the body builder empties / must keep). Returns None, or why it cannot."""
    nx, ny, nz = base.shape
    step = 1 if s["facing"] == "front" else -1
    (fy, fz), (ty, tz) = s["line"]
    if abs(tz - fz) < 1e-6:
        return "the glass has no height"
    zs = int(s["z"])

    def ul(zb):                                                # the glass line, measured along the lean
        return step * (fy + (zb - fz) * (ty - fy) / (tz - fz))

    def row(u):                                                # grid row of the cell that starts at u
        return (u if step > 0 else -u - 1) - lo[1]

    def top_of(ic, j):                                         # build z of the top of the column, or None
        if not 0 <= j < ny:
            return None
        ks = np.nonzero(base[ic, j, :] >= 0)[0]
        return int(ks[-1]) + 1 + lo[2] if len(ks) else None

    parts, clear, keep, tops_ = [], [], [], []
    for ic in (s["x"] - 1 - lo[0], s["x"] + s["width"] - lo[0]):
        if not 0 <= ic < nx:
            return "there is no body beside the glass (the cabin must be at least 1 stud wider than it on each side)"
        u0 = int(math.floor(ul(zs) + 0.35))
        tops = [top_of(ic, row(u0 + t)) for t in range(10)]
        if not any(t is not None for t in tops):
            return "there is no body beside the glass"
        R = max(t for t in tops if t is not None)
        seq, z, found = [], zs, None
        for n in range(8):
            D = min(PILLAR, key=lambda d: (abs((u0 + n + 1) - ul(z + d)), d))
            t_end = tops[n + 1]                                # the column over the stud of this piece
            if t_end is not None and t_end >= R - 1:
                kt = int(np.nonzero(base[ic, row(u0 + n + 1), :] >= 0)[0][-1])
                e_ = int(edge_at[ic, row(u0 + n + 1), kt])
                e_ = edge_default if e_ < 0 else e_
                under = t_end - max(skin, 3 if e_ <= 2 else 4)  # what stays above is the roof and its rounded rim
                fit = [d for d in sorted(PILLAR, reverse=True) if d <= D and 0 <= under - (z + d) <= 2]
                if fit:
                    found = (seq + [fit[0]], under - (z + fit[0]), under)
                    break
                if under - z < 3:
                    break
            seq.append(D)
            z += D
        if not found:
            return ("the roof does not come down to the top of a pillar there (lay the roof with roof(): it ends "
                    "where the pillar reaches it)")
        seq, gap, under = found
        j0, j1 = row(u0), row(u0 + 1)
        ks = zs - 1 - lo[2]
        if not (0 <= ks < nz and 0 <= j0 < ny and 0 <= j1 < ny and base[ic, j0, ks] >= 0 and base[ic, j1, ks] >= 0):
            return "there is no body under the foot of the pillar (the sill z must be the top of the body there)"
        x = ic + lo[0]
        ymin = lambda u: u if step > 0 else -(u + 1) - 1       # lowest y of a 1 x 2 piece whose low cell starts at u
        z = zs
        for _ in range(gap):
            parts.append(("3023", x, ymin(u0), z, None))
            z += 1
        for n, D in enumerate(seq):
            parts.append((PILLAR[D], x, ymin(u0 + n), z, s["facing"]))
            z += D
        last = u0 + len(seq)
        if 0 <= row(last) < ny:
            tops_.append((ic, row(last), under - lo[2]))       # the stud on top of the pillar, as a grid cell
        floor_rows = []
        for t in range(len(seq) + 1):
            j = row(u0 + t)
            if not 0 <= j < ny:
                continue
            clear.append((ic, j, zs - lo[2], under - lo[2]))
            if base[ic, j, ks] >= 0:
                keep.append((ic, j, ks - 1, ks + 1))
                if t >= 2:
                    floor_rows.append(u0 + t)
        if s.get("corner") and len(floor_rows) == len(seq) - 1:
            # the corner behind the pillar: a stair of small bricks from the sill up to the underside of each pillar
            # piece - clear ones glaze it like a quarter light, body ones make a solid pillar foot. Row u0 + t stands
            # under the rear half of piece t - 1, whose underside is gap + the rises of the pieces before it.
            heights = {u0 + t: gap + sum(seq[:t - 1]) for t in range(2, len(seq) + 1)}
            done = {u: 0 for u in heights}
            rows_ = sorted(heights)
            for a, u in enumerate(rows_):                      # pairs of neighbouring rows share 1 x 2 pieces
                nxt = rows_[a + 1] if a + 1 < len(rows_) and rows_[a + 1] == u + 1 else None
                while done[u] < heights[u]:
                    left = heights[u] - done[u]
                    n = 3 if left >= 3 else 1
                    zz = zs + done[u]
                    if nxt is not None and done[nxt] == done[u] and heights[nxt] - done[nxt] >= n:
                        parts.append(("3004" if n == 3 else "3023", x, ymin(u), zz, "fill2"))
                        done[nxt] += n
                    else:
                        parts.append(("3005" if n == 3 else "3024", x, u if step > 0 else -u - 1, zz, "fill1"))
                    done[u] += n
            floor_rows = []
        t = 0
        while t < len(floor_rows):                             # the sill inside an open corner gets tiles
            u = floor_rows[t]
            if t + 1 < len(floor_rows) and floor_rows[t + 1] == u + 1:
                parts.append(("3069b", x, ymin(u), zs, "tile2"))
                t += 2
            else:
                parts.append(("3070b", x, u if step > 0 else -u - 1, zs, "tile1"))
                t += 1
    s["pillar_parts"], s["pillar_clear"], s["pillar_keep"], s["pillar_top"] = parts, clear, keep, tops_
    return None


def build_screen(frame, s):
    """Places the hinges, the element, its header tiles and its pillars. Returns the parts."""
    b = frame.b
    e = s["elem"]
    front = s["facing"] == "front"
    x0, W = s["x"], s["width"]
    made = []
    for (pid, px, py, pz, how) in s.get("pillar_parts", []):
        col = s["pillars"]
        if how in ("fill1", "fill2"):
            col = s["color"] if s.get("corner") == "glass" else s["pillars"]
        if how in ("front", "back"):
            made.append(frame.add(pid, px, py, pz, col, facing=how))
        elif how in ("tile1", "fill1"):
            made.append(frame.add(pid, px, py, pz, col))
        else:
            made.append(frame.add(pid, px, py, pz, col, rot=90))
    if s["upright"]:
        d = int(round((e["z1"] - e["z0"]) / STUD))
        yy = s["y"] if front else s["y"] - d + 1
        made.append(frame.add(s["part"], x0, yy, s["z"], s["color"], rot=0 if front else 180))
        Rw = np.eye(3) if front else RY180
    else:
        Rw = (np.eye(3) if front else RY180) @ _rx(-s["theta"])
    pin_y, pin_z = s["pin"]
    ay, az = s["pivot"]

    def put(pid, colour, xc, a_local):
        info = b.info(pid)
        L = np.eye(4)
        L[:3, :3] = Rw
        L[:3, 3] = np.array([STUD * xc, -PLATE * pin_z, STUD * pin_y]) - Rw @ np.array(a_local, dtype=float)
        h = b.place(info, b.colour(colour), frame.M @ L, frame, 0.5, 0.5, 0, 0, info["w"], info["d"])
        bb = h.bounds
        h.x, h.y, h.z = bb[0], bb[1], bb[2]
        return h

    xc = x0 + W / 2.0
    if not s["upright"]:
        hx = [x0 + 1, x0 + W - 3] if W >= 6 else [x0 + (W - 2) // 2]
        for xh in hx:
            made.append(frame.add(HINGE_BASE, xh, s["y"], s["z"] - LEDGE, s["hinge"], rot=180 if front else 0))
            made.append(put(HINGE_TOP, s["hinge"], xh + 1.0, (0.0, PIN_DOWN, 0.0)))
        made.append(put(s["part"], s["color"], xc, (0.0, ay, az)))
        if s.get("shelf"):
            zz = s["z"] - LEDGE - 1
            yy = s["y"] + 1 if front else s["y"] - 2
            at = x0
            for n in DASH.get(W, ()):
                made.append(frame.add(DASH_TILE[n], at, yy, zz, s["shelf"]))
                at += n
    if s.get("header"):
        tiles = HEADER.get(W)
        studs = e["top_studs"]
        if tiles and len(studs) >= 2:
            at = -e["half"]
            for pid in tiles:
                n = HEADER_LEN[pid]
                cx = at + n * STUD / 2.0
                # the tile's origin is its top centre; its underside sits on the element's top plane (y = 0)
                made.append(put(pid, s["header"], xc, (-cx, ay + 8.0, az - e["zs"])))
                at += n * STUD
    s["parts"] = made
    return made


def arch(x, y, z, side, size, color=None, flare=None):
    """An arch brick in the body side over a wheel (made by well(); the body builder finds the exact column).
    flare=colour: a thin flared arch strip in that colour instead, with small plates of the body colour over it."""
    pid, n, h, rise = ARCH_FLARE if flare else ARCHES[str(size)]
    return Fitting(t="arch", fitting=True, part=pid, side=side, x=int(x), y0=int(y), len=n, z=int(z), h=h,
                   rise=rise, color=color, flare=flare)


def wing(x, y, z, side, size, color=None):
    """A round wing over a wheel (made by well(arch="round")): (x, y, z, side, size) as for the wheel's mount; x is
    the body side near the tyre. The body builder sets the stud brick into the wall and hangs the two rings."""
    pid, rad, lift, up = RINGS[str(size)]
    return Fitting(t="arch", fitting=True, style="ring", part=RING_ANCHOR, side=side, x=int(x), y0=int(y) - 1,
                   len=4, z=int(z) + up, h=3, rise=0, color=color, flare=None, ring=pid, rad=rad,
                   centre=(y + 1.0, z + (14.0 + lift) / PLATE))


def wing_cells(a):
    """Cells (y, z) of the body side that lie behind the ring of a round wing: (cells, the share that must exist)."""
    cy, cz = a["centre"]
    r1 = float(a["rad"])
    cells = []
    for j in range(int(math.floor(cy - r1)), int(math.ceil(cy + r1))):
        for k in range(int(math.floor(cz)), int(math.ceil(cz + r1 * STUD / PLATE))):
            dy, dz = (j + 0.5 - cy), (k + 0.5 - cz) * PLATE / STUD
            if dz > 0 and r1 - 1.0 <= math.hypot(dy, dz) <= r1:
                cells.append((j, k))
    return cells


def build_wing(frame, a, anchor):
    """The two quarter rings of a round wing on the side studs of its 1 x 4 brick. Each ring holds on two studs with
    the end pair of its anti-studs; the rest of its underside lies flat against the body side."""
    b = frame.b
    info = b.info(a["ring"])
    pc = part_connectors(info["file"])
    sel = [k for k in range(len(pc["kind"])) if pc["kind"][k] == KID["astud"]]
    P = np.array([pc["pos"][k] for k in sel], dtype=float)
    U = np.array(pc["axis"][sel[0]], dtype=float)
    U /= np.linalg.norm(U)                                  # into the part from its underside = the part's own up
    # the two ends of the arc: the pairs of anti-studs one stud apart; the end cell is the one further from the rest
    pairs = [(i, j) for i in range(len(P)) for j in range(len(P)) if i != j
             and abs(np.linalg.norm(P[i] - P[j]) - STUD) < 0.5]
    mid = P.mean(axis=0)
    ends = [(i, j) for (i, j) in pairs if np.linalg.norm(P[i] - mid) > np.linalg.norm(P[j] - mid)]
    Rw = frame.M[:3, :3]
    n = Rw @ np.array([-1.0 if a["side"] == "left" else 1.0, 0.0, 0.0])      # outward
    along = Rw @ np.array([0.0, 0.0, 1.0])                  # toward the back of the car
    upw = Rw @ np.array([0.0, -1.0, 0.0])
    base, ax = anchor._studs_world()
    side_studs = sorted((bp for bp, av in zip(base, ax) if float(av @ n) > 0.7), key=lambda q: float(q @ along))
    if len(side_studs) != 4:
        raise BuildError("round wing: its stud brick has no four side studs (internal error)")
    code = b.colour(a["col"]) if not isinstance(a["col"], (int, np.integer)) else int(a["col"])
    made = []
    for near, far in ((side_studs[1], side_studs[0]), (side_studs[2], side_studs[3])):
        d = (far - near) / np.linalg.norm(far - near)
        best = None
        for (e0, e1) in ends:
            dl = (P[e1] - P[e0]) / np.linalg.norm(P[e1] - P[e0])
            R = np.stack([n, d, np.cross(n, d)], axis=1) @ np.stack([U, dl, np.cross(U, dl)], axis=1).T
            T = near - R @ P[e0]
            low = min(float((R @ q + T - near) @ upw) for q in P)        # the arc must hang down from the studs
            if best is None or low < best[0]:
                best = (low, R, T)
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = best[1], best[2]
        h = b.place(info, code, M, frame, 0, 0, 0, 0, info["w"], info["d"])
        lo = h.bounds
        h.x, h.y, h.z = lo[0], lo[1], lo[2]
        made.append(h)
    return made


# ------------------------------------------------------------------ an opening lid in an upright wall
LID_BRICK = {1: "3005", 2: "3004", 3: "3622", 4: "3010", 6: "3009", 8: "3008", 10: "6111", 12: "6112"}
LID_PLATE = {1: "3024", 2: "3023", 3: "3623", 4: "3710", 6: "3666", 8: "3460", 10: "4477", 12: "60479"}
LID_TILE = {1: "3070b", 2: "3069b", 3: "63864", 4: "2431", 6: "6636", 8: "4162"}
LID_BRICK2 = {2: "3003", 3: "3002", 4: "3001", 6: "2456", 8: "3007"}      # 2 studs deep (a crowned lid)
LID_PLATE2 = {2: "3022", 3: "3021", 4: "3020", 6: "3795", 8: "3034"}
LID_CURVE = {1: "11477", 2: "15068", 4: "88930"}           # curved slope 2 deep, 2 plates tall at its thick end
LID_STUDS = "30414"                                        # brick 1 x 4 with 4 side studs: carries a number plate
LID_HANDLE = "48336"                                       # plate 1 x 2 whose bar stands out: the handle


def lid(facing, x, z, w, h, color=None, name="boot", plate=None, handle=None, crown=False):
    """A lid that really opens, set into an upright end wall of the body: boot lid, tailgate, hatch, drop-down door.
    It is `w` studs wide and `h` plates tall, 1 stud thick, hangs on two hinges along its bottom edge and drops
    outward. plate=colour adds a number plate, handle=colour a bar handle. crown=True builds it 2 studs thick above
    the hinges - it stands 1 stud proud of the wall - with its top edge rolled back into the wall by curved slopes:
    the rounded boot of a saloon or hatchback."""
    if facing not in ("front", "back"):
        raise BuildError("lid(): facing is 'back' or 'front' (the end wall it sits in)")
    for nm, v in (("x", x), ("z", z), ("w", w), ("h", h)):
        if abs(v - round(v)) > 1e-6:
            raise BuildError(f"lid(): {nm} must be a whole number, got {v!r}")
    w, h = int(round(w)), int(round(h))
    if not 4 <= w <= 16:
        raise BuildError("lid(): w is 4 to 16 studs")
    if not 5 <= h <= 24:
        raise BuildError("lid(): h is 5 to 24 plates (the hinge course is 3, the smooth top edge 1)")
    if crown and h < 8:
        raise BuildError("lid(crown=True): h is at least 8 plates (hinge course 3, one brick course 3, the curved "
                         "top edge 2)")
    return Fitting(t="lid", fitting=True, facing=facing, x=int(round(x)), z=int(round(z)), w=w, h=h, color=color,
                   name=str(name), plate=plate, handle=handle, crown=bool(crown))


def _runs(n, table, shift=False):
    """n studs as a row of piece lengths from `table`; shift=True moves the joints (for the next course)."""
    from .shell import _split_len
    best = _split_len(int(n), sorted(table)) or [1] * int(n)
    best = sorted(best, reverse=True)
    if shift and len(best) > 1:
        best = best[1:] + best[:1]
    return best


def _made_in(table, col):
    """The pieces of a length table that are produced in the colour (all of them if that is not known)."""
    from . import catalog
    try:
        code = int(col)
    except (TypeError, ValueError):
        return table
    ok = {ln: pid for ln, pid in table.items() if catalog.colour_available(pid, code) is not False}
    return ok or table


def _row2(frame, made, table, one, n, at, y2, zz, col, shift=False):
    """A run of n studs of 2-deep pieces (a 1-wide leftover is `one`, turned across)."""
    from .shell import _split_len
    table = _made_in(table, col)
    best = _split_len(int(n), sorted(table))
    if best is None and n > 1:
        for ones in range(1, int(n) + 1):                   # as few turned 1-wide pieces as it takes
            rest = _split_len(int(n) - ones, sorted(table)) if n - ones else []
            if rest is not None:
                best = rest + [1] * ones
                break
    if best is None:
        best = [1] * int(n)
    best = sorted(best, reverse=True)
    if shift and len(best) > 1:
        best = best[1:] + best[:1]
    for ln in best:
        if ln == 1:
            made.append(frame.add(one, at, y2, zz, col, rot=90))
        else:
            made.append(frame.add(table[ln], at, y2, zz, col))
        at += ln
    return at


def _crowned(frame, L, made, rot, out_face):
    """The part of a crowned lid above its hinge course: 2 studs deep (the wall row and a row standing proud of
    it), topped by curved slopes whose thick end lies over the wall row. Returns the number-plate brick or None."""
    x, y, z, w, h, col = L["x"], L["y"], L["z"], L["w"], L["h"], L["col"]
    back = L["facing"] == "back"
    yo = y + 1 if back else y - 1                           # the row that stands proud
    y2 = min(y, yo)
    rest = h - 5                                            # between the hinge course (3) and the curved top (2)
    bricks = rest // 3
    plates = rest - 3 * bricks
    zz = z + 3
    plate_part = None
    course = 0
    for c in range(bricks):
        if c == 0 and L.get("plate") and w >= 6:
            side = (w - 4) // 2
            at = _row2(frame, made, LID_BRICK2, "3004", side, x, y2, zz, col) if side else x
            made.append(frame.add("3010", at, y, zz, col))                      # behind the number-plate brick
            plate_part = frame.add(LID_STUDS, at, yo, zz, col, facing=out_face)
            made.append(plate_part)
            at += 4
            if w - 4 - side:
                _row2(frame, made, LID_BRICK2, "3004", w - 4 - side, at, y2, zz, col)
        else:
            _row2(frame, made, LID_BRICK2, "3004", w, x, y2, zz, col, shift=bool(course % 2))
        course += 1
        zz += 3
    for c in range(plates):
        if c == 0 and L.get("handle") and w >= 4:
            side = (w - 2) // 2
            at = x
            for ln in _runs(w, LID_PLATE, shift=bool(course % 2)):              # the wall row, plain
                made.append(frame.add(LID_PLATE[ln], at, y, zz, col))
                at += ln
            at = x
            for ln in _runs(side, LID_PLATE) if side else []:
                made.append(frame.add(LID_PLATE[ln], at, yo, zz, col))
                at += ln
            made.append(frame.add(LID_HANDLE, at, yo, zz, L["handle"], facing=out_face))
            at += 2
            for ln in _runs(w - 2 - side, LID_PLATE) if w - 2 - side else []:
                made.append(frame.add(LID_PLATE[ln], at, yo, zz, col))
                at += ln
        else:
            _row2(frame, made, LID_PLATE2, "3023", w, x, y2, zz, col, shift=bool(course % 2))
        course += 1
        zz += 1
    at = x
    for ln in _runs(w, LID_CURVE, shift=bool(course % 2)):  # the rolled top edge: no studs, nothing holds it shut
        made.append(frame.add(LID_CURVE[ln], at, y2, zz, col, rot=180 if back else 0))
        at += ln
    return plate_part


def build_lid(frame, L):
    """Hinges, panel and trim of a lid in its closed position. Returns {'parts', 'plate', 'group'}."""
    b = frame.b
    x, y, z, w, h, col = L["x"], L["y"], L["z"], L["w"], L["h"], L["col"]
    back = L["facing"] == "back"
    rot = 180 if back else 0
    out_face = "back" if back else "front"
    made = []
    n = w - 4
    at = x + 2
    yin = y - 1 if back else y + 1                          # the row behind the wall
    if n:
        # The sill between the hinges (part of the body). The hinge pin lies in the middle of the wall, 1.75 plates
        # up, and the lid's first course sweeps a quarter circle round it - so the sill stops 2 plates up and a slot
        # one plate tall stays under the lid. A second row behind the wall closes that slot: the lid never swings
        # further in than the wall's inner face.
        deep = L.get("sill_row", True)                      # False: there is no row behind the wall to use
        if deep:
            _row2(frame, made, LID_PLATE2, "3023", n, at, min(y, yin), z, col)
        top = LID_PLATE if L.get("sill_studs") else LID_TILE     # studs if the body goes on above the sill's back
        for ln in _runs(n, LID_TILE):
            if not deep:
                made.append(frame.add(LID_PLATE[ln], at, y, z, col))
            made.append(frame.add(LID_TILE[ln], at, y, z + 1, col))
            if deep:
                made.append(frame.add(LID_PLATE[ln], at, yin, z + 1, col))
                made.append(frame.add(top[ln], at, yin, z + 2, col))
            at += ln
    prev = b.group_name
    group = "lid:" + L["name"]
    b.group_name = group
    try:
        for xh in (x, x + w - 2):
            made.append(frame.add(HINGE_BASE, xh, y, z, col, rot=rot))
        b.model.placements[made[-1].idx].group = prev
        b.model.placements[made[-2].idx].group = prev        # the two bases stay on the body
        for xh in (x, x + w - 2):
            made.append(frame.add(HINGE_TOP, xh, y, z + 1, col, rot=rot))
        # nothing of the lid hangs between the hinges: a part there would dip into the sill as the lid swings
        plate_part = None
        if L.get("crown"):
            plate_part = _crowned(frame, L, made, rot, out_face)
        rest = h - 4
        zz = z + 3
        bricks = 0 if L.get("crown") else rest // 3
        plates = 0 if L.get("crown") else rest - 3 * bricks
        course = 0
        for c in range(bricks):
            if c == 0 and L.get("plate") and w >= 6:
                side = (w - 4) // 2
                at = x
                for ln in _runs(side, LID_BRICK):
                    made.append(frame.add(LID_BRICK[ln], at, y, zz, col))
                    at += ln
                plate_part = frame.add(LID_STUDS, at, y, zz, col, facing=out_face)
                made.append(plate_part)
                at += 4
                for ln in _runs(w - 4 - side, LID_BRICK):
                    made.append(frame.add(LID_BRICK[ln], at, y, zz, col))
                    at += ln
            else:
                at = x
                for ln in _runs(w, LID_BRICK, shift=bool(course % 2)):
                    made.append(frame.add(LID_BRICK[ln], at, y, zz, col))
                    at += ln
            course += 1
            zz += 3
        for c in range(plates):
            if c == 0 and L.get("handle") and w >= 4:
                side = (w - 2) // 2
                at = x
                for ln in _runs(side, LID_PLATE):
                    made.append(frame.add(LID_PLATE[ln], at, y, zz, col))
                    at += ln
                made.append(frame.add(LID_HANDLE, at, y, zz, L["handle"], facing=out_face))
                at += 2
                for ln in _runs(w - 2 - side, LID_PLATE):
                    made.append(frame.add(LID_PLATE[ln], at, y, zz, col))
                    at += ln
            else:
                at = x
                for ln in _runs(w, LID_PLATE, shift=bool(course % 2)):
                    made.append(frame.add(LID_PLATE[ln], at, y, zz, col))
                    at += ln
            course += 1
            zz += 1
        at = x
        for ln in ([] if L.get("crown") else _runs(w, LID_TILE, shift=bool(course % 2))):    # smooth top edge:
            made.append(frame.add(LID_TILE[ln], at, y, zz, col))                             # nothing holds it shut
            at += ln
        if plate_part is not None:
            g = plate_part.side(out_face)
            made.append(g.add("2431", 0, 0, 0, L["plate"]))
    finally:
        b.group_name = prev
    moving = b.model.meta.setdefault("movable", [])
    # the angle is what the hinges allow; the build then simulates the swing and sets what the lid really reaches
    moving.append({"group": group, "name": L["name"], "facing": L["facing"], "angle": 82, "max_angle": 82})
    return {"parts": made, "plate": plate_part, "group": group}
