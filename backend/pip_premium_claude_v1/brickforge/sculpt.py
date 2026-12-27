"""Deterministic shaping: simple solids -> voxels at stud x plate resolution -> interlocked bricks, plates and slopes."""
from __future__ import annotations

import math

import numpy as np

from .api import BuildError, _place_rect, KIND_TABLE

SCULPT_DOC = """sculpt(shapes, smooth=True, mirror_x=None) -> Sculpture
  shapes is a list; later shapes paint over earlier ones; a shape with color=None carves a hole (use it to make room
  for hand-placed parts such as side-stud bricks for a face). All x, y are in studs and z in plates, as everywhere.
    ball(cx, cy, cz, rx, ry, rz, color)        ellipsoid: centre, then radii (rx, ry in studs; rz in plates)
    box(x, y, z, w, d, h, color)               block from its min corner (w, d studs; h plates)
    cyl(cx, cy, z, r, h, color)                upright cylinder: centre, base height, radius (studs), height (plates)
    cone(cx, cy, z, r0, r1, h, color)          upright cone/frustum: base radius r0, top radius r1
    limb((x0,y0,z0), (x1,y1,z1), r0, r1, color)  round tapered limb between two points (radii in studs); use it for
                                               legs, necks, tails, arms, branches - any direction
  smooth=True caps exposed steps with small slopes so the surface reads as rounded rather than stepped.
  mirror_x=6 also adds every shape mirrored across the plane x=6 (model a left leg once).
  Remember 1 stud of width = 2.5 plates of height: a round ball of radius 4 studs is ball(.., 4, 4, 10, ..).
  The returned Sculpture has .parts, .bounds ((x0,y0,z0),(x1,y1,z1)), .top(x, y) -> z of the surface above a cell
  (None if empty), .surface("front", x, z) -> y of the first filled cell looking from that side at column x, height z
  (works for "front", "back", "left", "right" - for left/right pass (y, z)), and print(s.rows(z)) draws the filled
  cells at height z. Use these to put details exactly on the surface, e.g. an eye on a side-stud brick:
      s = sculpt([ball(6, 6, 30, 4, 4, 10, "white"), box(4, 2, 30, 1, 1, 3, None)])   # leave a 1x1 hole
      add("87087", 4, 2, 30, "white", facing="front").side("front").add("98138", 0, 0, 0, "black")
  Typical use: body, head and limbs from 4-10 shapes in one sculpt() call, then details by hand."""

MAX_CELLS = 96
MAX_LEVELS = 260


def ball(cx, cy, cz, rx, ry, rz, color):
    return {"t": "ball", "c": (cx, cy, cz), "r": (rx, ry, rz), "color": color}


def box(x, y, z, w, d, h, color):
    return {"t": "box", "p": (x, y, z), "s": (w, d, h), "color": color}


def cyl(cx, cy, z, r, h, color):
    return {"t": "cone", "c": (cx, cy, z), "r0": r, "r1": r, "h": h, "color": color}


def cone(cx, cy, z, r0, r1, h, color):
    return {"t": "cone", "c": (cx, cy, z), "r0": r0, "r1": r1, "h": h, "color": color}


def limb(a, b, r0, r1, color):
    return {"t": "limb", "a": tuple(a), "b": tuple(b), "r0": r0, "r1": r1, "color": color}


def _num(v, what):
    if not isinstance(v, (int, float, np.integer, np.floating)) or v != v:
        raise BuildError(f"sculpt(): {what} must be a number, got {v!r}")
    return float(v)


def _mirror_shape(s, mx):
    s = dict(s)
    if s["t"] in ("ball", "cone"):
        c = s["c"]
        s["c"] = (2 * mx - c[0], c[1], c[2])
    elif s["t"] == "box":
        p, sz = s["p"], s["s"]
        s["p"] = (2 * mx - p[0] - sz[0], p[1], p[2])
    elif s["t"] == "limb":
        a, b = s["a"], s["b"]
        s["a"] = (2 * mx - a[0], a[1], a[2])
        s["b"] = (2 * mx - b[0], b[1], b[2])
    return s


def _inside(s, X, Y, Z):
    """Boolean grid for one shape. X, Y in studs; Z in plates (cell centres)."""
    t = s["t"]
    if t == "ball":
        cx, cy, cz = (_num(v, "ball centre") for v in s["c"])
        rx, ry, rz = (max(_num(v, "ball radius"), 0.05) for v in s["r"])
        return ((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2 + ((Z - cz) / rz) ** 2 <= 1.0
    if t == "box":
        x, y, z = (_num(v, "box corner") for v in s["p"])
        w, d, h = (_num(v, "box size") for v in s["s"])
        return (X >= x) & (X <= x + w) & (Y >= y) & (Y <= y + d) & (Z >= z) & (Z <= z + h)
    if t == "cone":
        cx, cy, z0 = (_num(v, "cylinder position") for v in s["c"])
        r0, r1, h = _num(s["r0"], "radius"), _num(s["r1"], "radius"), max(_num(s["h"], "height"), 0.1)
        f = np.clip((Z - z0) / h, 0, 1)
        r = r0 + (r1 - r0) * f
        return ((X - cx) ** 2 + (Y - cy) ** 2 <= r ** 2) & (Z >= z0) & (Z <= z0 + h)
    if t == "limb":
        a = np.array([_num(v, "limb point") for v in s["a"]])
        b = np.array([_num(v, "limb point") for v in s["b"]])
        r0, r1 = max(_num(s["r0"], "radius"), 0.05), max(_num(s["r1"], "radius"), 0.05)
        # work in stud units (z plates -> studs)
        a = a * (1, 1, 0.4)
        b = b * (1, 1, 0.4)
        P = np.stack([X, Y, Z * 0.4], axis=-1)
        ab = b - a
        L2 = float(ab @ ab) or 1e-9
        f = np.clip(((P - a) @ ab) / L2, 0, 1)
        Q = a + f[..., None] * ab
        r = r0 + (r1 - r0) * f
        return np.sum((P - Q) ** 2, axis=-1) <= r ** 2
    raise BuildError(f"sculpt(): unknown shape {s!r}; use ball(), box(), cyl(), cone() or limb()")


def _extent(s):
    t = s["t"]
    if t == "ball":
        c, r = s["c"], s["r"]
        return (c[0] - r[0], c[1] - r[1], c[2] - r[2]), (c[0] + r[0], c[1] + r[1], c[2] + r[2])
    if t == "box":
        p, sz = s["p"], s["s"]
        return tuple(p), (p[0] + sz[0], p[1] + sz[1], p[2] + sz[2])
    if t == "cone":
        c = s["c"]
        r = max(s["r0"], s["r1"])
        return (c[0] - r, c[1] - r, c[2]), (c[0] + r, c[1] + r, c[2] + s["h"])
    a, b = s["a"], s["b"]
    r = max(s["r0"], s["r1"])
    lo = (min(a[0], b[0]) - r, min(a[1], b[1]) - r, min(a[2], b[2]) - r * 2.5)
    hi = (max(a[0], b[0]) + r, max(a[1], b[1]) + r, max(a[2], b[2]) + r * 2.5)
    return lo, hi


def _runs(cells_sorted):
    """Split a sorted list of integer positions into contiguous runs [(start, length)]."""
    out = []
    for v in cells_sorted:
        if out and v == out[-1][0] + out[-1][1]:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return [(a, n) for a, n in out]


def _split(n, lengths, lead=0):
    """Cut a run of n cells into allowed piece lengths without leaving a remainder nothing fits."""
    lengths = sorted(lengths, reverse=True)
    smallest = lengths[-1]
    out = []
    if lead and lead in lengths and n - lead >= smallest and (n - lead) != 1:
        out.append(lead)
        n -= lead
    while n >= smallest:
        for L in lengths:
            rest = n - L
            if L <= n and (rest == 0 or rest >= smallest):
                out.append(L)
                n = rest
                break
        else:
            break
    return out


def _weave(cells: set, table: dict, along_x: bool, parity: int, lead: int = 0):
    """Tile a layer with 2-wide strips running along x (or y). The strip direction and the strip offset cycle over
    four layers, so every pair of neighbouring cells is covered by one piece in some layer of the cycle."""
    len2 = sorted({a for (a, b) in table if b == 2 and a >= 2})          # 2 x N pieces
    len1 = sorted({a for (a, b) in table if b == 1})                     # 1 x N pieces
    cross = (2, 1) in table
    if not along_x:
        cells = {(y, x) for (x, y) in cells}
    out = []
    left = set(cells)
    if not left:
        return out
    ymin = min(c[1] for c in left)
    ymax = max(c[1] for c in left)
    band0 = ymin - ((ymin - parity) % 2)
    for y0 in range(band0, ymax + 1, 2):
        both = sorted(x for (x, y) in left if y == y0 and (x, y0 + 1) in left)
        for a, n in _runs(both):
            x = a
            pieces = [1] if n == 1 else _split(n, len2, lead)
            for L in pieces:
                if L == 1 and not cross:
                    break
                out.append((x, y0, L, 2))
                for i in range(L):
                    left.discard((x + i, y0))
                    left.discard((x + i, y0 + 1))
                x += L
        for yy in (y0, y0 + 1):
            row = sorted(x for (x, y) in left if y == yy)
            for a, n in _runs(row):
                x = a
                for L in _split(n, len1):
                    out.append((x, yy, L, 1))
                    for i in range(L):
                        left.discard((x + i, yy))
                    x += L
    if not along_x:
        out = [(y, x, d, w) for (x, y, w, d) in out]
    return out


def _rect_cells(x, y, w, d):
    return frozenset((x + i, y + j) for i in range(w) for j in range(d))


def _loose(specs, anchored):
    """Union-find over pieces linked by a stud going into the piece above. Returns (root per piece, main root)."""
    n = len(specs)
    parent = list(range(n + 1))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    top = {}
    for idx, s in enumerate(specs):
        if s["kind"] != "slope":
            zt = s["z"] + s["h"]
            for c in s["cells"]:
                top[(c[0], c[1], zt)] = idx
    for idx, s in enumerate(specs):
        z = s["z"]
        for c in s["cells"]:
            j = top.get((c[0], c[1], z))
            if j is not None:
                ra, rb = find(idx), find(j)
                if ra != rb:
                    parent[ra] = rb
        if s.get("anchor"):
            ra, rb = find(idx), find(n)
            if ra != rb:
                parent[ra] = rb
    roots = [find(i) for i in range(n)]
    if anchored:
        main = find(n)
    else:
        count = {}
        for r in roots:
            count[r] = count.get(r, 0) + 1
        main = max(count, key=count.get) if count else None
    return roots, main


def _interlock(specs, tables, anchored, max_tries=500):
    """Re-cut pieces so that loose stacks get a piece reaching into the main body. Greedy: a change is kept only if
    it lowers the number of loose pieces."""
    import time
    from .api import _tile
    t0 = time.time()
    tries = 0
    while tries < max_tries and time.time() - t0 < 8.0:
        roots, main = _loose(specs, anchored)
        nloose = sum(1 for r in roots if r != main)
        if not nloose:
            break
        cellmap = {}
        for i, s in enumerate(specs):
            if s["kind"] != "slope":
                for c in s["cells"]:
                    cellmap[(c[0], c[1], s["z"], s["h"])] = i
        cands = []
        for i, s in enumerate(specs):
            if roots[i] == main or s["kind"] == "slope":
                continue
            for c in s["cells"]:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nb = (c[0] + dx, c[1] + dy)
                    j = cellmap.get((nb[0], nb[1], s["z"], s["h"]))
                    if j is None or roots[j] == roots[i]:
                        continue
                    q = specs[j]
                    rank = (0 if roots[j] == main else 1, 0 if q["col"] == s["col"] else 1,
                            len(s["cells"]) + len(q["cells"]))
                    cands.append((rank, i, c, j, nb))
        cands.sort(key=lambda t: t[0])
        improved = False
        seen = set()
        for rank, i, c, j, nb in cands[:60]:
            if (i, j) in seen:
                continue
            seen.add((i, j))
            tries += 1
            P, Q = specs[i], specs[j]
            table = tables[P["kind"]]
            fresh = [dict(P, cells=frozenset((c, nb)), rect=(min(c[0], nb[0]), min(c[1], nb[1]),
                                                             abs(c[0] - nb[0]) + 1, abs(c[1] - nb[1]) + 1))]
            for src, gone in ((P, c), (Q, nb)):
                rest = set(src["cells"]) - {gone}
                for (x, y, w, d) in _tile(rest, table, lambda cell: None, True):
                    fresh.append(dict(src, cells=_rect_cells(x, y, w, d), rect=(x, y, w, d)))
            trial = [s for k, s in enumerate(specs) if k not in (i, j)] + fresh
            r2, m2 = _loose(trial, anchored)
            n2 = sum(1 for r in r2 if r != m2)
            if n2 < nloose:
                specs = trial
                improved = True
                break
            if tries >= max_tries:
                break
        if not improved:
            break
    return specs


SLOPE1, SLOPE2 = "54200", "85984"
DIRS = {"front": (0, -1), "back": (0, 1), "left": (-1, 0), "right": (1, 0)}


class Sculpture:
    def __init__(self, parts, grid, origin):
        self.parts = parts
        self._g = grid               # int colour code or -1, shape (nx, ny, nz)
        self._o = origin             # (x0, y0, z0) integers
        f = np.argwhere(grid >= 0)
        if len(f):
            lo, hi = f.min(axis=0), f.max(axis=0) + 1
            self.bounds = (tuple(int(v) for v in lo + origin), tuple(int(v) for v in hi + origin))
        else:
            self.bounds = ((0, 0, 0), (0, 0, 0))

    def __repr__(self):
        (x0, y0, z0), (x1, y1, z1) = self.bounds
        return f"<Sculpture {len(self.parts)} parts, x {x0}..{x1}, y {y0}..{y1}, z {z0}..{z1}>"

    def _col(self, x, y):
        i, j = int(math.floor(x)) - self._o[0], int(math.floor(y)) - self._o[1]
        if 0 <= i < self._g.shape[0] and 0 <= j < self._g.shape[1]:
            return self._g[i, j, :]
        return None

    def top(self, x, y):
        c = self._col(x, y)
        if c is None or not (c >= 0).any():
            return None
        return int(np.nonzero(c >= 0)[0].max()) + 1 + self._o[2]

    def surface(self, direction, a, z):
        if direction not in DIRS:
            raise BuildError(f"surface(): direction must be one of {list(DIRS)}")
        k = int(math.floor(z)) - self._o[2]
        if not (0 <= k < self._g.shape[2]):
            return None
        if direction in ("front", "back"):
            i = int(math.floor(a)) - self._o[0]
            if not (0 <= i < self._g.shape[0]):
                return None
            line = np.nonzero(self._g[i, :, k] >= 0)[0]
            if not len(line):
                return None
            return int(line.min()) + self._o[1] if direction == "front" else int(line.max()) + 1 + self._o[1]
        j = int(math.floor(a)) - self._o[1]
        if not (0 <= j < self._g.shape[1]):
            return None
        line = np.nonzero(self._g[:, j, k] >= 0)[0]
        if not len(line):
            return None
        return int(line.min()) + self._o[0] if direction == "left" else int(line.max()) + 1 + self._o[0]

    def rows(self, z):
        k = int(math.floor(z)) - self._o[2]
        if not (0 <= k < self._g.shape[2]):
            return "(empty)"
        g = self._g[:, :, k] >= 0
        out = [f"z={int(math.floor(z))}: x from {self._o[0]}, y from {self._o[1]} (top row = back)"]
        for j in range(g.shape[1] - 1, -1, -1):
            out.append("".join("#" if g[i, j] else "." for i in range(g.shape[0])))
        return "\n".join(out)


def sculpt(frame, shapes, smooth=True, mirror_x=None):
    b = frame.b
    if isinstance(shapes, dict):
        shapes = [shapes]
    shapes = list(shapes)
    if not shapes:
        raise BuildError("sculpt(): give at least one shape")
    for s in shapes:
        if not isinstance(s, dict) or "t" not in s:
            raise BuildError("sculpt(): shapes must be made with ball(), box(), cyl(), cone() or limb()")
    if mirror_x is not None:
        mx = _num(mirror_x, "mirror_x")
        allsh = []
        for s in shapes:
            allsh.append(s)
            m = _mirror_shape(s, mx)
            if m != s:
                allsh.append(m)
        shapes = allsh
    los, his = zip(*[_extent(s) for s in shapes])
    lo = np.floor(np.min(np.array(los, dtype=float), axis=0)).astype(int)
    hi = np.ceil(np.max(np.array(his, dtype=float), axis=0)).astype(int)
    n = hi - lo
    if n[0] > MAX_CELLS or n[1] > MAX_CELLS or n[2] > MAX_LEVELS:
        raise BuildError(f"sculpt(): shape is {n[0]} x {n[1]} studs, {n[2]} plates - too large (max {MAX_CELLS} "
                         f"studs, {MAX_LEVELS} plates)")
    X, Y, Z = np.meshgrid(lo[0] + np.arange(n[0]) + 0.5, lo[1] + np.arange(n[1]) + 0.5,
                          lo[2] + np.arange(n[2]) + 0.5, indexing="ij")
    grid = np.full(tuple(n), -1, dtype=int)
    for s in shapes:
        m = _inside(s, X, Y, Z)
        grid[m] = -1 if s["color"] is None else b.colour(s["color"])
    filled = grid >= 0
    if not filled.any():
        raise BuildError("sculpt(): the shapes contain no cell centres - make them larger (sizes are in studs "
                         "for x, y and plates for z)")
    nx, ny, nz = grid.shape

    def F(i, j, k):
        return 0 <= i < nx and 0 <= j < ny and 0 <= k < nz and grid[i, j, k] >= 0

    specs = []
    # ---- slope caps on exposed steps (2 plates tall, sitting on a filled cell)
    slope_at = {}
    if smooth:
        for k in range(nz - 1, 1, -1):
            for i in range(nx):
                for j in range(ny):
                    if not (F(i, j, k) and F(i, j, k - 1) and F(i, j, k - 2)) or F(i, j, k + 1):
                        continue
                    if (i, j, k - 1) in slope_at or (i, j, k + 1) in slope_at:
                        continue
                    if grid[i, j, k] != grid[i, j, k - 1]:
                        continue
                    best = None
                    for dname, (dx, dy) in DIRS.items():
                        if F(i + dx, j + dy, k) or F(i + dx, j + dy, k - 1):
                            continue
                        if not F(i - dx, j - dy, k):          # needs something behind it, else it is a spike
                            continue
                        drop = 0
                        while drop < 6 and not F(i + dx, j + dy, k - 2 - drop):
                            drop += 1
                        if best is None or drop > best[0]:
                            best = (drop, dname)
                    if best:
                        slope_at[(i, j, k)] = best[1]
        used = set()
        for (i, j, k), dname in sorted(slope_at.items(), key=lambda t: (t[0][2], t[0][0], t[0][1])):
            if (i, j, k) in used:
                continue
            col = int(grid[i, j, k])
            dx, dy = DIRS[dname]
            ax = (1, 0) if dx == 0 else (0, 1)             # run along the edge
            nb = (i + ax[0], j + ax[1], k)
            wx, wy, wz = int(i + lo[0]), int(j + lo[1]), int(k - 1 + lo[2])
            cells = [(wx, wy)]
            pid = SLOPE1
            if nb in slope_at and slope_at[nb] == dname and nb not in used and int(grid[nb]) == col:
                pid = SLOPE2
                used.add(nb)
                cells.append((wx + ax[0], wy + ax[1]))
            specs.append({"kind": "slope", "pid": pid, "cells": frozenset(cells), "z": wz, "h": 2, "col": col,
                          "pos": (wx, wy), "facing": dname})
            used.add((i, j, k))
        for (i, j, k) in slope_at:
            grid[i, j, k] = -2
            grid[i, j, k - 1] = -2
    # ---- bricks where a cell keeps its colour for three plates, plates elsewhere
    done = np.zeros(grid.shape, dtype=bool)
    btab, _ = KIND_TABLE["brick"]
    ptab, _ = KIND_TABLE["plate"]
    tables = {"brick": btab, "plate": ptab}
    for k in range(nz):
        z = int(k + lo[2])
        colours = sorted(set(int(v) for v in np.unique(grid[:, :, k]) if v >= 0))
        for col in colours:
            cells = {(i, j) for i in range(nx) for j in range(ny) if grid[i, j, k] == col and not done[i, j, k]}
            if not cells:
                continue
            # bricks only start on one shared lattice (every third plate level), so neighbouring regions share
            # brick layers and the weave can bridge them; everything off the lattice is filled with plates
            bc = set()
            if k % 3 == 0:
                bc = {c for c in cells if k + 2 < nz and grid[c[0], c[1], k + 1] == col
                      and grid[c[0], c[1], k + 2] == col}
            for group, kind, hgt in ((bc, "brick", 3), (cells - bc, "plate", 1)):
                if not group:
                    continue
                world = {(int(c[0] + lo[0]), int(c[1] + lo[1])) for c in group}
                turn = (k // 3) if hgt == 3 else k
                phase = turn % 4
                for (cx, cy, w, d) in _weave(world, tables[kind], along_x=(phase in (0, 2)), parity=phase // 2,
                                             lead=3 if (turn // 4) % 2 else 0):
                    cs = _rect_cells(cx, cy, w, d)
                    anchor = bool(frame.root) and any(
                        b.topcells.get((c[0], c[1], round(float(z), 3))) is not None for c in cs)
                    specs.append({"kind": kind, "cells": cs, "rect": (cx, cy, w, d), "z": z, "h": hgt, "col": col,
                                  "anchor": anchor})
                for c in group:
                    done[c[0], c[1], k:k + hgt] = True
    anchored = any(s.get("anchor") for s in specs)
    specs = _interlock(specs, tables, anchored)
    roots, main = _loose(specs, anchored)
    nloose = sum(1 for r in roots if r != main)
    made = []
    for s in sorted(specs, key=lambda t: (t["z"], min(t["cells"])[1], min(t["cells"])[0])):
        if s["kind"] == "slope":
            made.append(frame.add(s["pid"], s["pos"][0], s["pos"][1], s["z"], s["col"], facing=s["facing"]))
        else:
            x, y, w, d = s["rect"]
            made.append(_place_rect(frame, tables[s["kind"]], x, y, w, d, s["z"], s["col"]))
    if nloose:
        groups = len({r for r in roots if r != main})
        b.notes.append(f"sculpt(): {nloose} pieces in {groups} group(s) have no stud connection to the main body - the "
                       "shapes there only touch side by side. Make those shapes overlap more (at least 1 stud deep and "
                       "3 plates tall) or join them with a plate above or below.")
    out = np.where(grid == -2, 0, grid)
    return Sculpture(made, out, (int(lo[0]), int(lo[1]), int(lo[2])))
