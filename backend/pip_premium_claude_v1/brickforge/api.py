"""Construction API: everything a generated build script may call.

Build coordinates: x -> right, y -> back (the model's front faces -y), z -> up.
x and y are in studs, z is in plates (brick = 3 plates, 5 plates = 2 studs).
LDraw world = (20*x, -8*z, 20*y).
"""
from __future__ import annotations

import difflib
import math
import sys

import numpy as np

from . import STUD, PLATE
from . import catalog
from .ldraw import library, colour_code, colour_name
from .model import Model, Placement, part_world_aabb
from .validate import part_connectors, KINDS, KID, MALE

UP = np.array([0.0, -1.0, 0.0])
DIRV = {"front": np.array([0.0, 0.0, -1.0]), "back": np.array([0.0, 0.0, 1.0]), "left": np.array([-1.0, 0.0, 0.0]),
        "right": np.array([1.0, 0.0, 0.0]), "up": UP, "down": np.array([0.0, 1.0, 0.0])}
FACE_ORDER = ["front", "right", "back", "left"]          # where a front-facing feature points at rot 0/90/180/270
UPS = {"up": (0, 0), "front": (0, 90), "back": (180, 90), "right": (90, 90), "left": (270, 90), "down": (0, 180)}
SCRIPT_NAME = "<build>"
MAX_PARTS = 6000

PLATES = {(1, 1): "3024", (2, 1): "3023", (3, 1): "3623", (4, 1): "3710", (6, 1): "3666", (8, 1): "3460",
          (2, 2): "3022", (3, 2): "3021", (4, 2): "3020", (6, 2): "3795", (8, 2): "3034", (4, 4): "3031",
          (6, 4): "3032", (8, 4): "3035", (6, 6): "3958"}
BRICKS = {(1, 1): "3005", (2, 1): "3004", (3, 1): "3622", (4, 1): "3010", (6, 1): "3009", (8, 1): "3008",
          (2, 2): "3003", (3, 2): "3002", (4, 2): "3001", (6, 2): "2456", (8, 2): "3007"}
TILES = {(1, 1): "3070b", (2, 1): "3069b", (3, 1): "63864", (4, 1): "2431", (6, 1): "6636", (8, 1): "4162",
         (2, 2): "3068b", (3, 2): "26603", (4, 2): "87079"}
KIND_TABLE = {"plate": (PLATES, 1), "brick": (BRICKS, 3), "tile": (TILES, 1)}

JOINT_PRIORITY = [("bar", "clip"), ("ball", "socket"), ("gen", "gen"), ("finger", "finger"), ("pin", "pinhole"),
                  ("axle", "axlehole"), ("bar", "barhole"), ("axle", "pinhole"), ("stud", "astud"),
                  ("stud", "pinhole")]
POINT_KINDS = ("ball", "socket", "gen", "finger")


class BuildError(Exception):
    """A mistake in the construction script that the author can fix."""


# ------------------------------------------------------------------ rotations (LDraw axes)
def _clean(R):
    R = np.asarray(R, dtype=float)
    R[np.abs(R) < 1e-12] = 0.0
    snap = np.round(R)
    if np.allclose(R, snap, atol=1e-9):
        return snap
    return R


def _ry(deg):       # yaw: counter-clockwise seen from above, +x -> +z(back)
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return _clean([[c, 0, -s], [0, 1, 0], [s, 0, c]])


def _rx(deg):       # pitch: lifts the back (+y build) edge
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return _clean([[1, 0, 0], [0, c, -s], [0, s, c]])


def _rz(deg):       # roll: tips the top toward +x (right side goes down)
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return _clean([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def _orient(rot=0, pitch=0, roll=0):
    return _clean(_ry(rot) @ _rx(pitch) @ _rz(roll))


def _axis_rot(axis, deg):
    a = np.asarray(axis, dtype=float)
    a = a / np.linalg.norm(a)
    t = math.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return _clean(np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * (K @ K))


def _min_rot(a, b):
    """Smallest rotation taking unit vector a to unit vector b."""
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    c = float(a @ b)
    if c > 1 - 1e-12:
        return np.eye(3)
    if c < -1 + 1e-12:
        other = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 0, 1.0])
        ax = np.cross(a, other)
        return _axis_rot(ax, 180)
    ax = np.cross(a, b)
    return _axis_rot(ax, math.degrees(math.atan2(np.linalg.norm(ax), c)))


def _quarter(rot):
    try:
        r = float(rot)
    except (TypeError, ValueError):
        raise BuildError(f"rot must be 0, 90, 180 or 270, got {rot!r}")
    if abs(r / 90 - round(r / 90)) > 1e-6:
        raise BuildError(f"add() only takes rot in steps of 90 (got {rot}). For other angles build inside a tilted "
                         f"frame: f = sub(x, y, z, rot={rot}); f.add(...), or use attach() on a hinge/clip/ball joint.")
    return int(round(r)) % 360


def _to_build(p):
    return (float(p[0]) / STUD, float(p[2]) / STUD, -float(p[1]) / PLATE)


def _r(v, n=2):
    v = round(float(v), n)
    return int(v) if abs(v - round(v)) < 1e-9 else v


def _script_line():
    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_filename == SCRIPT_NAME:
            return f.f_lineno
        f = f.f_back
    return 0


# ------------------------------------------------------------------ builder
class Builder:
    def __init__(self, name="model"):
        self.model = Model(name=name)
        self.root = Frame(self, np.eye(4), root=True)
        self.group_name = ""
        self.parts: list[Part] = []
        self.topcells: dict[tuple, int] = {}
        self.notes: list[str] = []
        self._mirror = None

    # -- lookups with helpful errors
    def info(self, part):
        if isinstance(part, Part):
            return part.info
        pid = str(part).strip()
        if pid.lower().endswith(".dat"):
            pid = pid[:-4]
        try:
            return catalog.part_info(pid)
        except KeyError:
            pass
        lib = library()
        ids = [r[0] for r in catalog._search_index()]
        close = difflib.get_close_matches(pid, ids, n=5, cutoff=0.7)
        base = [i for i in ids if i.startswith(pid.rstrip("abcdefgh"))][:5]
        hint = sorted(set(close + base))[:6]
        raise BuildError(f"unknown part id '{part}'." + (f" Similar real ids: {', '.join(hint)}." if hint else "")
                         + " Use find_parts to look parts up; do not guess ids.")

    def colour(self, c):
        try:
            return colour_code(c)
        except ValueError as e:
            raise BuildError(str(e))

    def place(self, info, code, M, frame, x, y, z, rot, w, d):
        if len(self.model.placements) >= MAX_PARTS:
            raise BuildError(f"more than {MAX_PARTS} parts - the model is too large")
        pl = Placement(part=info["file"], color=code, M=np.array(M, dtype=float), group=self.group_name,
                       line=_script_line())
        self.model.placements.append(pl)
        h = Part(self, len(self.model.placements) - 1, info, frame, x, y, z, rot, w, d)
        self.parts.append(h)
        if frame.root and info["top_studs"] and abs(x - round(x)) < 1e-6 and abs(y - round(y)) < 1e-6:
            zt = round(z + info["h"], 3)
            for i in range(int(round(w))):
                for j in range(int(round(d))):
                    self.topcells[(int(round(x)) + i, int(round(y)) + j, zt)] = h.idx
        return h


# ------------------------------------------------------------------ frames
class Frame:
    """A local stud grid. The world is the root frame; sub-frames are rotated/tilted grids."""

    def __init__(self, b: Builder, M, root=False):
        self.b = b
        self.M = np.array(M, dtype=float)
        self.root = root

    # -- placing
    def add(self, part, x, y, z, color, rot=0, facing=None):
        b = self.b
        info = b.info(part)
        code = b.colour(color)
        if facing is not None:
            if facing not in FACE_ORDER:
                raise BuildError(f"facing must be one of {FACE_ORDER}, got {facing!r}")
            if not info["facing"]:
                raise BuildError(f"part {info['id']} ({info['desc']}) has no directional feature; use rot= instead "
                                 f"of facing=")
            rot = (FACE_ORDER.index(facing) - FACE_ORDER.index(info["facing"])) * 90 % 360
        rot = _quarter(rot)
        for name, v in (("x", x), ("y", y), ("z", z)):
            if not isinstance(v, (int, float, np.integer, np.floating)) or v != v:
                raise BuildError(f"{name} must be a number, got {v!r}")
        R = _ry(rot)
        f0, f1 = info["f0"], info["f1"]
        xs, zs = [], []
        for cx in (f0[0], f1[0]):
            for cz in (f0[1], f1[1]):
                p = R @ np.array([cx, 0.0, cz])
                xs.append(p[0])
                zs.append(p[2])
        L = np.eye(4)
        L[:3, :3] = R
        L[:3, 3] = (STUD * x - min(xs), -PLATE * z - info["bottom_y"], STUD * y - min(zs))
        w, d = (info["w"], info["d"]) if rot in (0, 180) else (info["d"], info["w"])
        h = b.place(info, code, self.M @ L, self, x, y, z, rot, w, d)
        if b._mirror is not None and not b._mirror["busy"]:
            b._mirror["made"].append(h)
        return h

    def sub(self, x=0, y=0, z=0, rot=0, pitch=0, roll=0, up=None, spin=0):
        """Child grid whose origin sits at (x, y, z) of this grid."""
        if up is not None:
            if up not in UPS:
                raise BuildError(f"up must be one of {list(UPS)}, got {up!r}")
            r0, p0 = UPS[up]
            R = _ry(r0) @ _rx(p0) @ _ry(spin)
        else:
            R = _orient(rot, pitch, roll) @ _ry(spin)
        L = np.eye(4)
        L[:3, :3] = _clean(R)
        L[:3, 3] = (STUD * x, -PLATE * z, STUD * y)
        return Frame(self.b, self.M @ L)

    def where(self, x=0, y=0, z=0):
        """World (x, y, z) of a point of this grid."""
        p = self.M @ np.array([STUD * x, -PLATE * z, STUD * y, 1.0])
        return tuple(_r(v, 3) for v in _to_build(p))

    # -- helpers that place many parts
    def layer(self, z, art, colors=None, x=0, y=0, kind="plate", color=None):
        return _layer(self, z, art, colors, x, y, kind, color)

    def block(self, x, y, z, w, d, h, color, kind=None):
        return _block(self, x, y, z, w, d, h, color, kind)

    def attach(self, part, color, to, at=None, by=None, turn=0, rot=None, pitch=None, roll=None, slide=0.5):
        return _attach(self, part, color, to, at, by, turn, rot, pitch, roll, slide)


# ------------------------------------------------------------------ part handles
class Part:
    def __init__(self, b, idx, info, frame, x, y, z, rot, w, d):
        self.b, self.idx, self.info, self._frame = b, idx, info, frame
        self.id = info["id"]
        self.x, self.y, self.z, self.rot = x, y, z, rot
        self.w, self.d, self.h = w, d, info["h"]

    def __repr__(self):
        x0, y0, z0, x1, y1, z1 = self.bounds
        return (f"<{self.id} {self.info['desc'][:30]} {colour_name(self.placement.color)} "
                f"x {x0}..{x1} y {y0}..{y1} z {z0}..{z1}>")

    @property
    def placement(self) -> Placement:
        return self.b.model.placements[self.idx]

    @property
    def top(self):
        """Height (in the grid it was placed in) where a part stacked on top of it starts."""
        return self.z + self.h

    @property
    def bounds(self):
        """World bounding box (x0, y0, z0, x1, y1, z1) in studs/plates, studs included."""
        lo, hi = part_world_aabb(self.placement)
        return (_r(lo[0] / STUD), _r(lo[2] / STUD), _r(-hi[1] / PLATE), _r(hi[0] / STUD), _r(hi[2] / STUD),
                _r(-lo[1] / PLATE))

    def frame(self):
        """The part's own grid: origin at its cell (0,0) corner on its underside, axes as the part at rot=0."""
        i = self.info
        L = np.eye(4)
        L[:3, 3] = (i["f0"][0], i["bottom_y"], i["f0"][1])
        return Frame(self.b, self.placement.M @ L)

    def _studs_world(self):
        pc = part_connectors(self.info["file"])
        sel = pc["kind"] == KID["stud"]
        M = self.placement.M
        R, T = M[:3, :3], M[:3, 3]
        ax = pc["axis"][sel] @ R.T
        base = (pc["pos"][sel] + pc["axis"][sel] * pc["t0"][sel][:, None]) @ R.T + T
        return base, ax

    def studs(self, direction=None):
        """World (x, y, z) of each stud's base centre, optionally only studs pointing one way."""
        base, ax = self._studs_world()
        out = []
        for p, a in zip(base, ax):
            if direction is None or float(a @ DIRV[direction]) > 0.7:
                out.append(tuple(_r(v, 3) for v in _to_build(p)))
        return sorted(out)

    def side(self, direction=None):
        """Grid lying on the studs that point `direction` (front/back/left/right/up/down, world terms).
        You look at that face from outside: x -> your right, y -> up the face, z -> out of the face (plates).
        Cell (0,0) is the lowest-left stud."""
        base, ax = self._studs_world()
        if len(base) == 0:
            raise BuildError(f"{self.id} ({self.info['desc']}) has no studs to build on")
        R = self.placement.M[:3, :3]
        keys = {}
        for k, a in enumerate(ax):
            keys.setdefault(tuple(np.round(a, 2)), []).append(k)
        names = {key: max(DIRV, key=lambda n: float(np.array(key) @ DIRV[n])) for key in keys}
        if direction is None:
            own_up = R @ UP
            cands = [key for key in keys if float(np.array(key) @ own_up) < 0.9] or list(keys)
            if len(cands) > 1:
                raise BuildError(f"{self.id} has studs facing {sorted(names[k] for k in cands)}; "
                                 f"say which: .side('front') etc.")
            key = cands[0]
        else:
            if direction not in DIRV:
                raise BuildError(f"direction must be one of {list(DIRV)}, got {direction!r}")
            key = max(keys, key=lambda k: float(np.array(k) @ DIRV[direction]))
            if float(np.array(key) @ DIRV[direction]) < 0.6:
                raise BuildError(f"{self.id} as placed has no studs facing {direction}; its studs face "
                                 f"{sorted(set(names.values()))}. Turn it with rot= / facing=.")
        idx = keys[key]
        Zc = np.array(key, dtype=float)
        Zc /= np.linalg.norm(Zc)
        if abs(float(Zc @ UP)) < 0.9:
            want = UP
        else:
            want = DIRV["back"] if float(Zc @ UP) > 0 else DIRV["front"]
        best = None
        for c in range(3):
            for sgn in (1.0, -1.0):
                v = sgn * R[:, c]
                if abs(float(v @ Zc)) < 0.1 and (best is None or float(v @ want) > float(best @ want)):
                    best = v
        if best is None:
            best = want - float(want @ Zc) * Zc
        Yc = best / np.linalg.norm(best)
        Xc = np.cross(Yc, Zc)
        pts = base[idx]
        u, v, wv = pts @ Xc, pts @ Yc, pts @ Zc
        origin = Xc * (u.min() - STUD / 2) + Yc * (v.min() - STUD / 2) + Zc * wv.max()
        M = np.eye(4)
        M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = Xc, -Zc, Yc, origin
        M[:3, :3] = _clean(M[:3, :3])
        return Frame(self.b, M)

    def connectors(self, kind=None):
        """[(index, kind, (x, y, z) world, direction)] for this part."""
        pc = part_connectors(self.info["file"])
        M = self.placement.M
        R, T = M[:3, :3], M[:3, 3]
        out = []
        counts = {}
        for k in range(len(pc["kind"])):
            kn = KINDS[pc["kind"][k]]
            n = counts.get(kn, 0)
            counts[kn] = n + 1
            if kind and kn != kind:
                continue
            a = R @ pc["axis"][k]
            p = R @ pc["pos"][k] + T
            out.append((n, kn, tuple(_r(v) for v in _to_build(p)), tuple(_r(v) for v in (a[0], a[2], -a[1]))))
        return out


# ------------------------------------------------------------------ joints
def _pick(spec, kinds, what):
    """Indices allowed by a connector spec: None | 'clip' | ('clip', 1)."""
    if spec is None:
        return None
    if isinstance(spec, str):
        name, n = spec, None
    elif isinstance(spec, (tuple, list)) and len(spec) == 2:
        name, n = spec
    else:
        raise BuildError(f"{what} must be a connector kind like 'clip' or ('clip', 1), got {spec!r}")
    if name not in KID:
        raise BuildError(f"{what}: unknown connector kind {name!r}; kinds are {KINDS}")
    idx = [k for k in range(len(kinds)) if KINDS[kinds[k]] == name]
    if not idx:
        have = sorted({KINDS[k] for k in kinds})
        raise BuildError(f"{what}: the part has no '{name}' connector (it has: {', '.join(have) or 'none'})")
    if n is not None:
        if not (0 <= int(n) < len(idx)):
            raise BuildError(f"{what}: index {n} out of range, the part has {len(idx)} '{name}' connectors")
        idx = [idx[int(n)]]
    return idx


def _compatible(ka, kb):
    a, b = KINDS[ka], KINDS[kb]
    for m, f in ((a, b), (b, a)):
        if f in MALE.get(m, ()):
            return (m, f)
    if {a, b} == {"ball", "socket"}:
        return ("ball", "socket")
    if a == b and a in ("gen", "finger"):
        return (a, b)
    return None


def _attach(frame: Frame, part, color, to, at, by, turn, rot, pitch, roll, slide):
    b = frame.b
    if not isinstance(to, Part):
        raise BuildError("attach(..., to=) needs a part handle returned by add()/attach()")
    info = b.info(part)
    code = b.colour(color)
    tc = part_connectors(to.info["file"])
    nc = part_connectors(info["file"])
    ti = _pick(at, tc["kind"], "at=")
    ni = _pick(by, nc["kind"], "by=")
    ti = list(range(len(tc["kind"]))) if ti is None else ti
    ni = list(range(len(nc["kind"]))) if ni is None else ni
    pairs = []
    for i in ti:
        for j in ni:
            c = _compatible(tc["kind"][i], nc["kind"][j])
            if c:
                pr = JOINT_PRIORITY.index(c) if c in JOINT_PRIORITY else 99
                pairs.append((pr, i, j, c))
    if not pairs:
        raise BuildError(f"no compatible connectors between {to.id} ({', '.join(sorted({KINDS[k] for k in tc['kind']})) or 'none'}) "
                         f"and {info['id']} ({', '.join(sorted({KINDS[k] for k in nc['kind']})) or 'none'}). "
                         f"Pairs that work: stud-astud, bar-clip, bar-barhole, pin-pinhole, axle-axlehole, ball-socket.")
    pairs.sort()
    _, i, j, kinds = pairs[0]
    Mt = to.placement.M
    Rt, Tt = Mt[:3, :3], Mt[:3, 3]
    pt = Rt @ tc["pos"][i] + Tt
    at_w = Rt @ tc["axis"][i]
    at_w = at_w / (np.linalg.norm(at_w) or 1.0)
    an = nc["axis"][j] / (np.linalg.norm(nc["axis"][j]) or 1.0)
    pn = nc["pos"][j]
    Rf = frame.M[:3, :3]
    explicit = any(v is not None for v in (rot, pitch, roll))
    point = kinds[0] in POINT_KINDS and kinds[0] != "finger"
    cands = []
    if explicit or point:
        Rn = Rf @ _orient(rot or 0, pitch or 0, roll or 0)
        if not point and abs(float((Rn @ an) @ at_w)) < 0.98:
            d = Rf.T @ at_w
            raise BuildError(f"the {kinds[0]}-{kinds[1]} joint only turns about its own axis, which runs along "
                             f"(x={_r(d[0])}, y={_r(d[2])}, z={_r(-d[1])}); the rot/pitch/roll given would not keep the "
                             f"two connectors in line. Leave rot/pitch/roll out and use turn=<degrees> instead.")
        cands.append(Rn)
    else:
        for sgn in (1.0, -1.0):
            R0 = _min_rot(Rf @ an, sgn * at_w) @ Rf
            # twist about the joint axis so the part stays as upright (then as x-aligned) as possible
            A = B = 0.0
            for wgt, local, world in ((1.0, UP, Rf @ UP), (0.05, np.array([1.0, 0, 0]), Rf[:, 0])):
                v = R0 @ local
                A += wgt * (float(world @ v) - float(at_w @ world) * float(at_w @ v))
                B += wgt * float(world @ np.cross(at_w, v))
            th = math.degrees(math.atan2(B, A)) if abs(A) + abs(B) > 1e-9 else 0.0
            cands.append(_clean(_axis_rot(at_w, turn) @ _axis_rot(at_w, th) @ R0))
    best = None
    for Rn in cands:
        if point or kinds[0] == "finger":
            offs = [0.0]
        else:
            sg = 1.0 if float((Rn @ an) @ at_w) >= 0 else -1.0
            n0, n1 = sorted((sg * nc["t0"][j], sg * nc["t1"][j]))
            t0, t1 = sorted((tc["t0"][i], tc["t1"][i]))
            s_lo, s_hi = t0 - n0, t1 - n1
            if abs(s_lo - s_hi) < 1.0:
                offs = [s_lo]
            elif "bar" in kinds or "axle" in kinds:
                offs = [s_lo + (s_hi - s_lo) * float(min(1.0, max(0.0, slide)))]
            else:
                offs = [s_lo, s_hi]
        for s in offs:
            T = pt + at_w * s - Rn @ pn
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = Rn, T
            depth = _pair_depth(info["file"], M, to) if (len(cands) > 1 or len(offs) > 1) else 0.0
            if best is None or depth < best[0] - 1e-6:
                best = (depth, M)
    M = best[1]
    h = b.place(info, code, M, frame, 0, 0, 0, 0, info["w"], info["d"])
    lo = h.bounds
    h.x, h.y, h.z = lo[0], lo[1], lo[2]
    if b._mirror is not None and not b._mirror["busy"]:
        b._mirror["made"].append(h)
    return h


def _pair_depth(fn, M, other: "Part") -> float:
    """How deeply a part placed at M would sink into another part (0 = no clash)."""
    try:
        from .shapes import shape
        from .validate import _collide
        sa, sb = shape(fn), shape(other.info["file"])
        pa = Placement(part=fn, color=0, M=M)
        thr = 0.75 + max(sa.voxel, sb.voxel)
        n1, d1, _ = _collide(pa, other.placement, sa, sb, thr)
        n2, d2, _ = _collide(other.placement, pa, sb, sa, thr)
        return float(max(d1 if n1 >= 4 else 0.0, d2 if n2 >= 4 else 0.0))
    except Exception:
        return 0.0


# ------------------------------------------------------------------ layers and blocks
def _parse_art(art):
    rows = [r.rstrip() for r in str(art).strip("\n").split("\n")]
    rows = [r for r in rows]
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        raise BuildError("layer(): the drawing is empty")
    ind = min(len(r) - len(r.lstrip(" ")) for r in rows if r.strip())
    rows = [r[ind:] for r in rows]
    cells = {}
    n = len(rows)
    for k, r in enumerate(rows):          # first text row = back
        yy = n - 1 - k
        for xx, ch in enumerate(r):
            if ch not in ". _-":
                cells[(xx, yy)] = ch
    return cells


def _tile(cells: set, table: dict, below, prefer_x: bool):
    """Cover a set of cells with rectangles from the size table, bridging seams of the layer below."""
    sizes = sorted(table, key=lambda s: -(s[0] * s[1]))
    remaining = set(cells)
    out = []
    for (x, y) in sorted(cells, key=lambda c: (c[1], c[0])):
        if (x, y) not in remaining:
            continue
        best = None
        for (L, S) in sizes:
            for (w, d) in ({(L, S), (S, L)}):
                rect = [(x + i, y + j) for i in range(w) for j in range(d)]
                if not all(c in remaining for c in rect):
                    continue
                bel = {below(c) for c in rect}
                bel.discard(None)
                score = w * d + 2.5 * max(0, len(bel) - 1)
                if (w >= d) == prefer_x and w != d:
                    score += 0.4
                if best is None or score > best[0]:
                    best = (score, w, d, rect)
        _, w, d, rect = best
        remaining.difference_update(rect)
        out.append((x, y, w, d))
    return out


def _place_rect(frame, table, x, y, w, d, z, color):
    pid = table[(max(w, d), min(w, d))]
    info = frame.b.info(pid)
    rot = 0 if (abs(info["w"] - w) < 1e-6 and abs(info["d"] - d) < 1e-6) else 90
    return frame.add(pid, x, y, z, color, rot=rot)


def _layer(frame, z, art, colors, x, y, kind, color):
    if kind not in KIND_TABLE:
        raise BuildError(f"layer(kind=) must be one of {list(KIND_TABLE)}, got {kind!r}")
    table, hgt = KIND_TABLE[kind]
    cells = _parse_art(art)
    colors = dict(colors or {})
    by_colour = {}
    for c, ch in cells.items():
        col = colors.get(ch, color)
        if col is None:
            raise BuildError(f"layer(): character {ch!r} has no colour; pass colors={{'{ch}': 'red', ...}}")
        by_colour.setdefault(frame.b.colour(col), set()).add((c[0] + x, c[1] + y))
    b = frame.b
    level = int(round(z / hgt))

    def below(c):
        return b.topcells.get((c[0], c[1], round(z, 3))) if frame.root else None
    made = []
    for code in sorted(by_colour):
        for (cx, cy, w, d) in _tile(by_colour[code], table, below, prefer_x=(level % 2 == 0)):
            made.append(_place_rect(frame, table, cx, cy, w, d, z, code))
    return made


def _block(frame, x, y, z, w, d, h, color, kind):
    for name, v in (("w", w), ("d", d), ("h", h)):
        if int(v) != v or v <= 0:
            raise BuildError(f"block(): {name} must be a positive whole number, got {v!r}")
    w, d, h = int(w), int(d), int(h)
    cells = {(x + i, y + j) for i in range(w) for j in range(d)}
    b = frame.b
    made = []
    zz = z
    left = h
    while left > 0:
        use = "brick" if (left >= 3 and kind in (None, "brick")) else "plate"
        if kind == "plate":
            use = "plate"
        table, hgt = KIND_TABLE[use]
        level = int(round(zz))

        def below(c, zz=zz):
            return b.topcells.get((c[0], c[1], round(zz, 3))) if frame.root else None
        for (cx, cy, ww, dd) in _tile(cells, table, below, prefer_x=(level % 2 == 0)):
            made.append(_place_rect(frame, table, cx, cy, ww, dd, zz, color))
        zz += hgt
        left -= hgt
    return made


# ------------------------------------------------------------------ mirroring
def _mirror_parts(b: Builder, parts, x):
    lib = library()
    plane = STUD * float(x)
    S = np.eye(4)
    S[0, 0] = -1.0
    S[0, 3] = 2.0 * plane
    out = []
    for h in list(parts):
        if isinstance(h, (list, tuple)):
            out.extend(_mirror_parts(b, h, x))
            continue
        if not isinstance(h, Part):
            raise BuildError("mirror() takes part handles (or lists of them)")
        pl = h.placement
        sx, sz, sd1, sd2 = catalog.symmetry(h.info["file"])
        info = h.info
        if sx:
            L = np.diag([-1.0, 1.0, 1.0, 1.0])
        elif sz:
            L = np.diag([1.0, 1.0, -1.0, 1.0])
        elif sd1:
            L = np.array([[0.0, 0, 1, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 1]])
        elif sd2:
            L = np.array([[0.0, 0, -1, 0], [0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 0, 1]])
        else:
            L = np.diag([-1.0, 1.0, 1.0, 1.0])
            partner = catalog.mirror_partner(h.id)
            if partner:
                info = b.info(partner)
            elif "pattern" not in info["desc"].lower():
                b.notes.append(f"mirror: {h.id} is not symmetric and has no left/right partner; "
                               f"the copy may not be a true mirror image")
        M = S @ pl.M @ L
        M[:3, :3] = _clean(M[:3, :3])
        lo0, hi0 = part_world_aabb(pl)
        probe = Placement(part=info["file"], color=pl.color, M=M)
        lo1, hi1 = part_world_aabb(probe)
        if info is h.info and np.allclose(lo0, lo1, atol=0.6) and np.allclose(hi0, hi1, atol=0.6):
            continue                                  # the part sits on the mirror plane
        b._mirror_busy = True
        new = b.place(info, pl.color, M, b.root, 0, 0, 0, 0, info["w"], info["d"])
        new.placement.group = pl.group
        bb = new.bounds
        new.x, new.y, new.z = bb[0], bb[1], bb[2]
        out.append(new)
    return out


class _Symmetric:
    def __init__(self, b, x):
        self.b, self.x = b, x

    def __enter__(self):
        if self.b._mirror is not None:
            raise BuildError("symmetric() blocks cannot be nested")
        self.b._mirror = {"made": [], "busy": False, "x": self.x}
        return self

    def __exit__(self, et, ev, tb):
        st = self.b._mirror
        if et is None:
            st["busy"] = True
            try:
                _mirror_parts(self.b, st["made"], self.x)
            finally:
                self.b._mirror = None
        else:
            self.b._mirror = None
        return False


class _Group:
    def __init__(self, b, name):
        self.b, self.prev = b, b.group_name
        b.group_name = str(name)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.b.group_name = self.prev
        return False


# ------------------------------------------------------------------ stamping reference assemblies
def _stamp(frame, ref, x, y, z, rot, recolor):
    from . import reflib
    b = frame.b
    r = reflib.get(str(ref).strip())
    if r is None:
        raise BuildError(f"stamp(): unknown reference id {ref!r}; use find_references to get real ids")
    lib = library()
    R = _ry(_quarter(rot))
    sx, sy = r["size"][0] * STUD, r["size"][1] * STUD
    cs = [R @ np.array([cx, 0.0, cz]) for cx in (0.0, sx) for cz in (0.0, sy)]
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = (STUD * x - min(c[0] for c in cs), -PLATE * z, STUD * y - min(c[2] for c in cs))
    recol = {b.colour(k): b.colour(v) for k, v in dict(recolor or {}).items()}
    made = []
    for fn, c, M in reflib.load_placements(r):
        try:
            info = b.info(lib.part_id(fn))
        except BuildError:
            continue
        h = b.place(info, recol.get(c, c), frame.M @ T @ M, frame, 0.5, 0.5, 0, 0, info["w"], info["d"])
        lo = h.bounds
        h.x, h.y, h.z = lo[0], lo[1], lo[2]
        made.append(h)
    if not made:
        raise BuildError(f"stamp(): reference {ref} has no usable parts")
    return made


# ------------------------------------------------------------------ script namespace
def namespace(b: Builder, out: list) -> dict:
    root = b.root

    def _print(*args, **kw):
        if sum(len(s) for s in out) < 6000:
            out.append(" ".join(str(a) for a in args))

    def info(part):
        return catalog.describe_part(b.info(part)["id"], colours_too=True)

    def size(part):
        i = b.info(part)
        return (i["w"], i["d"], i["h"])

    def mirror(parts, x):
        if isinstance(parts, Part):
            parts = [parts]
        return _mirror_parts(b, parts, x)

    from . import sculpt as _sc

    def sculpt(shapes, smooth=True, mirror_x=None):
        return _sc.sculpt(root, shapes, smooth=smooth, mirror_x=mirror_x)

    def stamp(ref, x, y, z, rot=0, recolor=None):
        return _stamp(root, ref, x, y, z, rot, recolor)

    from . import shell as _sh

    def shell(shapes, wall=1, skin=2, mirror_x=None, finish="smooth", studs=None, edge=2, hollow=True, inside=None):
        return _sh.shell(root, shapes, wall=wall, skin=skin, mirror_x=mirror_x, finish=finish, studs=studs,
                         edge=edge, hollow=hollow, inside=inside)

    from . import wheels as _wh
    from . import fittings as _fit

    def wheel(x, y, z, side, size="3.8", rim="light bluish grey", mount="black"):
        return _wh.wheel(root, x, y, z, side, size=size, rim=rim, mount=mount)

    from . import kit as _kit

    def _k(fn):
        return lambda *a, **kw: fn(root, *a, **kw)

    ns = {
        "wheel": wheel, "well": _wh.well, "screen": _fit.screen,
        "seat": _k(_kit.seat), "dashboard": _k(_kit.dashboard), "headlight": _k(_kit.headlight), "lamp": _k(_kit.lamp), "grille": _k(_kit.grille),
        "door_mirror": _k(_kit.door_mirror), "antenna": _k(_kit.antenna), "interior": _k(_kit.interior),
        "bumper": _k(_kit.bumper),
        "sculpt": sculpt, "ball": _sc.ball, "box": _sc.box, "cyl": _sc.cyl, "cone": _sc.cone, "limb": _sc.limb,
        "stamp": stamp,
        "shell": shell, "solid": _sh.solid, "roof": _sh.roof, "cylx": _sh.cylx, "cyly": _sh.cyly, "cut": _sh.cut, "paint": _sh.paint, "stud": _sh.stud, "inset": _sh.inset, "lid": _fit.lid,
        "arc": _sh.arc, "rounded": _sh.rounded,
        "add": root.add, "sub": root.sub, "layer": root.layer, "block": root.block, "attach": root.attach,
        "where": root.where, "mirror": mirror, "symmetric": lambda x: _Symmetric(b, x),
        "group": lambda name: _Group(b, name), "info": info, "size": size, "print": _print,
        "note": lambda s: b.notes.append(str(s)[:300]), "math": math,
        "pi": math.pi, "sin": math.sin, "cos": math.cos, "tan": math.tan, "atan2": math.atan2, "sqrt": math.sqrt,
        "radians": math.radians, "degrees": math.degrees, "floor": math.floor, "ceil": math.ceil, "hypot": math.hypot,
    }
    return ns
