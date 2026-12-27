"""Connection points for LDraw parts, read from the LDCad shadow library (CC BY-SA 4.0).

Each part gets a list of connectors in part coordinates:
  kind   : stud | astud | bar | barhole | pin | pinhole | axle | axlehole | clip | ball | socket | finger | gen
  pos    : anchor point
  axis   : unit vector. For studs it points out of the part; for holes it points from the opening into the part.
  t0, t1 : extent along `axis` measured from `pos`
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

import numpy as np

from . import SHADOW_DIR
from .ldraw import LDrawLibrary, library, norm_name

_PROP = re.compile(r"\[\s*([A-Za-z]+)\s*=\s*([^\]]*)\]")

# connection info written for this project, for parts the shadow library has no file for (measured on the LDraw
# geometry; see the header of each file)
EXTRA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shadow_extra")


@dataclass
class Snap:
    kind: str          # cyl | clp | fgr | gen | sph
    gender: str        # M | F | ''
    pos: np.ndarray
    ori: np.ndarray    # 3x3, columns are the snap's local axes in part space
    secs: tuple = ()   # ((shape, radius, length), ...)
    caps: str = "one"
    center: bool = False
    slide: bool = False
    radius: float = 0.0
    length: float = 0.0
    group: str = ""
    sid: str = ""

    def moved(self, R: np.ndarray, T: np.ndarray) -> "Snap":
        return Snap(self.kind, self.gender, R @ self.pos + T, R @ self.ori, self.secs, self.caps, self.center,
                    self.slide, self.radius, self.length, self.group, self.sid)


@dataclass
class Connector:
    kind: str
    pos: np.ndarray
    axis: np.ndarray
    t0: float
    t1: float
    radius: float
    ori: np.ndarray
    gender: str = ""
    group: str = ""
    slide: bool = False


class SnapLibrary:
    def __init__(self, lib: LDrawLibrary | None = None, root: str = SHADOW_DIR):
        self.lib = lib or library()
        self.index: dict[str, str] = {}
        # the shadow library first; then this project's own files for parts it does not cover yet (EXTRA_DIR)
        for base in (root, EXTRA_DIR):
            for sub, prefix in (("parts", ""), ("parts/s", "s/"), ("p", ""), ("p/48", "48/"), ("p/8", "8/")):
                d = os.path.join(base, sub)
                if not os.path.isdir(d):
                    continue
                for fn in os.listdir(d):
                    if fn.lower().endswith(".dat"):
                        self.index.setdefault(prefix + fn.lower(), os.path.join(d, fn))
        self._shadow: dict[str, tuple] = {}
        self._snaps: dict[str, list] = {}
        self._conn: dict[str, list] = {}

    # --------------------------------------------------------- shadow file
    def _read_shadow(self, name: str):
        n = norm_name(name)
        if n in self._shadow:
            return self._shadow[n]
        own, clears, incls = [], [], []
        path = self.index.get(n)
        if path:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line.startswith("0 !LDCAD SNAP_"):
                        continue
                    cmd = line.split()[2]
                    props = {k.lower(): v.strip() for k, v in _PROP.findall(line)}
                    pos = _vec(props.get("pos"), 3, [0, 0, 0])
                    ori = _vec(props.get("ori"), 9, [1, 0, 0, 0, 1, 0, 0, 0, 1]).reshape(3, 3)
                    offsets = _grid(props.get("grid"))
                    if cmd == "SNAP_CLEAR":
                        clears.append(props.get("id"))
                        continue
                    if cmd == "SNAP_INCL":
                        ref = props.get("ref")
                        if ref:
                            for off in offsets:
                                incls.append((norm_name(ref), pos + ori @ off, ori))
                        continue
                    kind = {"SNAP_CYL": "cyl", "SNAP_CLP": "clp", "SNAP_FGR": "fgr", "SNAP_GEN": "gen",
                            "SNAP_SPH": "sph"}.get(cmd)
                    if not kind:
                        continue
                    secs = _secs(props.get("secs"))
                    radius = float(props.get("radius", secs[0][1] if secs else 0) or 0)
                    if kind == "cyl":
                        length = sum(s[2] for s in secs)
                    elif kind == "fgr":
                        length = sum(float(x) for x in props.get("seq", "0").split())
                    else:
                        length = float(props.get("length", 0) or 0)
                    gender = props.get("gender", props.get("genderofs", "")).upper()[:1]
                    for off in offsets:
                        own.append(Snap(kind, gender, pos + ori @ off, ori, secs, props.get("caps", "one").lower(),
                                        props.get("center", "false").lower() == "true",
                                        props.get("slide", "false").lower() == "true",
                                        radius, length, props.get("group", ""), props.get("id", "")))
        self._shadow[n] = (own, clears, incls)
        return self._shadow[n]

    # --------------------------------------------------------- recursion
    def snaps(self, name: str) -> list[Snap]:
        n = norm_name(name)
        if not n.endswith(".dat"):
            n += ".dat"
        if n in self._snaps:
            return self._snaps[n]
        self._snaps[n] = []  # recursion guard
        own, clears, incls = self._read_shadow(n)
        inherited: list[Snap] = []
        if self.lib.has(n):
            for r in self.lib.parse(n).refs:
                if not self.lib.has(r.child):
                    continue
                for s in self.snaps(r.child):
                    inherited.append(s.moved(r.R, r.T))
        if clears:
            if any(c is None for c in clears):
                inherited = []
            else:
                cl = {c.lower() for c in clears if c}
                inherited = [s for s in inherited if s.sid.lower() not in cl]
        out = inherited + list(own)
        for ref, pos, ori in incls:
            for s in self.snaps(ref):
                out.append(s.moved(ori, pos))
        self._snaps[n] = out
        return out

    # --------------------------------------------------------- connectors
    def connectors(self, name: str) -> list[Connector]:
        n = norm_name(name)
        if not n.endswith(".dat"):
            n += ".dat"
        if n in self._conn:
            return self._conn[n]
        out: list[Connector] = []
        seen = set()
        for s in self.snaps(n):
            up = -s.ori[:, 1]                       # snap's local -Y (LDraw 'up')
            ln = np.linalg.norm(up)
            if ln < 1e-9:
                continue
            scale = ln
            axis = up / ln
            if s.kind == "cyl":
                # One connector per usable section. Sections run from `pos` along the axis (LDraw -Y of the snap).
                total = s.length * scale
                off = -total / 2 if s.center else 0.0
                nsec = len(s.secs)
                for k, (shape, r, ln_) in enumerate(s.secs):
                    seg0, seg1 = off, off + ln_ * scale
                    off = seg1
                    sh = shape.upper()
                    if sh.startswith("L_") or sh.endswith("_L") or sh in ("L", "_L", "L_"):
                        continue
                    if sh.startswith("A"):
                        kind, rad = ("axle" if s.gender == "M" else "axlehole"), 6.0
                    elif abs(r - 6) < 0.6:
                        rad = 6.0
                        if s.gender == "M":
                            kind = "stud" if (seg1 - seg0) <= 5.5 else "pin"
                        else:
                            opening = (k == 0 and not s.center) or s.caps == "one"
                            kind = "astud" if opening else "pinhole"
                    elif abs(r - 4) < 0.6:
                        rad = 4.0
                        if s.gender == "M":
                            if (seg1 - seg0) < 6.0:
                                continue          # small under-pins between anti-studs
                            kind = "bar"
                        else:
                            kind = "barhole"
                    else:
                        continue
                    cpos = s.pos + axis * seg0
                    key = (kind, tuple(np.round(cpos, 1)), tuple(np.round(axis, 2)))
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(Connector(kind, cpos.astype(np.float64), axis.astype(np.float64), 0.0,
                                         float(seg1 - seg0), rad, s.ori.astype(np.float64), s.gender, s.group,
                                         s.slide))
                continue
            elif s.kind == "clp":
                kind, rad = "clip", s.radius or 4.0
                axis = s.ori[:, 1] / max(np.linalg.norm(s.ori[:, 1]), 1e-9)
                total = (s.length or 8.0)
                t0, t1 = (-total / 2, total / 2) if s.center else (0.0, total)
            elif s.kind == "sph":
                kind, rad = ("ball" if s.gender == "M" else "socket"), s.radius
                t0 = t1 = 0.0
            elif s.kind == "fgr":
                kind, rad = "finger", s.radius
                axis = s.ori[:, 1] / max(np.linalg.norm(s.ori[:, 1]), 1e-9)
                total = s.length
                t0, t1 = (-total / 2, total / 2) if s.center else (0.0, total)
            else:
                kind, rad = "gen", 0.0
                t0 = t1 = 0.0
            key = (kind, tuple(np.round(s.pos, 1)), tuple(np.round(axis, 2)))
            if key in seen:
                continue
            seen.add(key)
            out.append(Connector(kind, s.pos.astype(np.float64), axis.astype(np.float64), float(t0), float(t1),
                                 float(rad), s.ori.astype(np.float64), s.gender, s.group, s.slide))
        self._conn[n] = out
        return out


def _vec(s, n, default):
    if not s:
        return np.array(default, dtype=np.float64)
    try:
        v = [float(x) for x in s.replace(",", " ").split()]
    except ValueError:
        return np.array(default, dtype=np.float64)
    if len(v) != n:
        return np.array(default, dtype=np.float64)
    return np.array(v, dtype=np.float64)


def _secs(s):
    if not s:
        return ()
    toks = s.split()
    out = []
    i = 0
    while i + 2 < len(toks) + 0 and i + 2 <= len(toks) - 0:
        try:
            out.append((toks[i], float(toks[i + 1]), float(toks[i + 2])))
        except (ValueError, IndexError):
            break
        i += 3
    return tuple(out)


def _grid(s):
    """[grid=C 4 C 2 20 20] -> offsets in the snap's local x/z plane. The 3-D form, e.g. [grid=1 C 2 1 0 60 0]
    (counts along x, y, z, then the three steps), gives offsets along all three local axes."""
    if not s:
        return [np.zeros(3)]
    toks = s.split()
    dims = 3 if sum(1 for t in toks if t.upper() != "C") >= 6 else 2
    try:
        i = 0
        counts, centred = [], []
        for _ in range(dims):
            c = False
            if toks[i].upper() == "C":
                c = True
                i += 1
            counts.append(int(float(toks[i])))
            centred.append(c)
            i += 1
        steps = [float(toks[i + k]) for k in range(dims)]
    except (ValueError, IndexError):
        return [np.zeros(3)]

    def axis(n, c, d):
        return [(k - (n - 1) / 2) * d if c else k * d for k in range(n)]
    if dims == 2:
        xs, zs = axis(counts[0], centred[0], steps[0]), axis(counts[1], centred[1], steps[1])
        return [np.array([x, 0.0, z]) for x in xs for z in zs]
    xs, ys, zs = (axis(counts[k], centred[k], steps[k]) for k in range(3))
    return [np.array([x, y, z]) for x in xs for y in ys for z in zs]


_SNAPLIB: SnapLibrary | None = None


def snap_library() -> SnapLibrary:
    global _SNAPLIB
    if _SNAPLIB is None:
        _SNAPLIB = SnapLibrary()
    return _SNAPLIB
