"""Read LDraw type-1 assemblies and resolve official type-3/4 triangle geometry.
Coordinates use native LDU. Type 2/5 outlines aren't surfaces.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from .paths import LIB

IDENTITY = np.eye(3)
ZERO = np.zeros(3)


@dataclass
class Instance:
    part: "str | EmbeddedPart"
    color: int
    xyz: np.ndarray
    matrix: np.ndarray
    section: str = ""

    def line(self):
        nums = (*self.xyz, *self.matrix.flat)
        return (
            f"1 {self.color} "
            + " ".join(f"{v:.12g}" if abs(v) > 1e-9 else "0" for v in nums)
            + f" {self.part}.dat"
        )


@dataclass
class Mesh:
    faces: np.ndarray
    colors: np.ndarray
    # Stud center on mating plane and outward direction. Underside tubes excluded.
    studs: np.ndarray
    low: np.ndarray
    high: np.ndarray


@dataclass(eq=False)
class EmbeddedPart:
    """A render-only mesh scoped to one CAD file, never a buildable part ID."""

    name: str
    mesh: Mesh


def norm(s):
    s = s.strip().replace(chr(92), "/").lower()
    if s.startswith("/") or ".." in s.split("/") or ":" in s or not s:
        raise ValueError("Invalid part name")
    return s


@lru_cache(maxsize=1)
def palette():
    colors = {}
    for l in (LIB / "LDConfig.ldr").read_text().splitlines():
        if not l.startswith("0 !COLOUR "):
            continue
        t = l.split()
        code = int(t[4])
        colors[code] = (
            t[2],
            int(t[6][1:], 16),
            "ALPHA" in t,
            any(x in t for x in ["PEARLESCENT", "METAL", "CHROME"]),
        )
    from src.utils.supplier_colors import FINISHES

    for code, name, rgb, pearl in FINISHES.values():
        colors[code] = (name, int(rgb[1:], 16), False, pearl)
    return colors


@lru_cache(maxsize=40000)
def lookup(name):
    name = norm(name)
    for sub in ["parts", "p"]:
        path = LIB / sub / name
        if path.is_file():
            return path
    raise FileNotFoundError(name)


def read1(s):
    t = s.split(None, 14)
    if len(t) != 15:
        raise ValueError("Bad type-1 line")
    v = np.array(t[2:14], dtype=float)
    if not np.isfinite(v).all():
        raise ValueError("Nonfinite placement")
    return int(t[1], 0), v[:3], v[3:].reshape(3, 3), norm(t[-1])


def sections(path):
    blocks = {}
    name = None
    for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = line.strip()
        if line.upper().startswith("0 FILE "):
            name = norm(line[7:])
            blocks[name] = []
        elif line.upper() == "0 NOFILE":
            name = None
        elif line.startswith(("1 ", "3 ", "4 ")):
            if name is None:
                name = norm(Path(path).name)
            blocks.setdefault(name, []).append(line)
    return blocks


def load(path, root=None, *, embedded=False):
    """Flatten MPD assembly transforms. Embedded geometry is opt-in for reference renders."""
    blocks = sections(path)
    if not blocks:
        raise ValueError("Empty model")
    out = []
    custom = {}
    mesh_blocks = (
        {
            n
            for n, lines in blocks.items()
            if n.endswith(".dat") or any(l.startswith(("3 ", "4 ")) for l in lines)
        }
        if embedded
        else set()
    )

    def inline(name, stack=()):
        if name in custom:
            return custom[name]
        if name in stack or len(stack) > 64:
            raise ValueError("Recursive MPD mesh")

        def resolve(child):
            if child in blocks:
                return inline(child, (*stack, name)).mesh
            return geometry(child.removesuffix(".dat"))

        mesh = _triangulate(blocks[name], resolve)
        custom[name] = EmbeddedPart(name, mesh)
        return custom[name]

    def expand(name, xyz, rot, col, stack):
        if name in stack or len(stack) > 64:
            raise ValueError("Recursive MPD")
        for line in blocks[name]:
            if not line.startswith("1 "):
                raise ValueError(f"Embedded mesh {name} requires an official part equivalent")
            c, x, r, child = read1(line)
            c = col if c == 16 else c
            x = xyz + rot @ x
            r = rot @ r
            if child in mesh_blocks:
                if len(out) >= 50000:
                    raise ValueError("Assembly size limit")
                out.append(Instance(inline(child), c, x, r, name))
            elif child in blocks and not child.endswith(".dat"):
                expand(child, x, r, c, (*stack, name))
            elif child.endswith(".dat"):
                if len(out) >= 50000:
                    raise ValueError("Assembly size limit")
                out.append(Instance(child[:-4], c, x, r, name))
            else:
                raise ValueError("Missing assembly " + child)

    expand(root or next(iter(blocks)), ZERO, IDENTITY, 16, ())
    if not out:
        raise ValueError("Empty assembly")
    return out


@lru_cache(maxsize=8000)
def geometry(name):
    if isinstance(name, EmbeddedPart):
        return name.mesh
    path = lookup(norm(name) + ".dat")
    return _triangulate(
        path.read_text(encoding="utf-8-sig", errors="replace").splitlines(),
        lambda sub: geometry(sub.removesuffix(".dat")),
    )


def _triangulate(lines, resolve):
    triangles, colors, studs = [], [], []
    own, inks = [], []
    for ln in lines:
        ln = ln.strip()
        if ln.startswith("1 "):
            c, o, R, sub = read1(ln)
            submesh = resolve(sub)
            triangles.append(submesh.faces @ R.T + o)
            colors.append(
                submesh.colors if c == 16 else np.where(submesh.colors == 16, c, submesh.colors)
            )
            if re.fullmatch(r"(?:48/|8/)?stud(?:10|2|2a|2b|2p|2hl|a|p|el)?\.dat", sub):
                studs.append(np.r_[o, -R[:, 1] / np.linalg.norm(R[:, 1])])
            elif submesh.studs.size:
                for s in submesh.studs:
                    studs.append(np.r_[o + R @ s[:3], R @ s[3:]])
        elif ln.startswith(("3 ", "4 ")):
            t = ln.split()
            v = np.array(t[2 : 2 + int(t[0]) * 3], float).reshape(-1, 3)
            if not np.isfinite(v).all():
                raise ValueError("Nonfinite mesh vertex")
            own.append(v[[0, 1, 2]])
            inks.append(int(t[1], 0))
            if len(v) == 4:
                own.append(v[[2, 3, 0]])
                inks.append(int(t[1], 0))
    if own:
        triangles.append(np.array(own))
        colors.append(np.array(inks))
    tri = (
        np.concatenate(triangles, dtype=np.float32)
        if triangles
        else np.empty((0, 3, 3), np.float32)
    )
    col = np.concatenate(colors, dtype=np.int32) if colors else np.empty(0, np.int32)
    pts = tri.reshape(-1, 3)
    low, high = (pts.min(0), pts.max(0)) if len(pts) else (ZERO, ZERO)
    return Mesh(tri, col, np.array(studs).reshape(-1, 6), low, high)


def measure(part):
    g = geometry(part)
    lines = lookup(part + ".dat").read_text(errors="replace").splitlines()
    return dict(
        number=part,
        name=lines[0][2:].strip(),
        aabb_ldu=[g.low.tolist(), g.high.tolist()],
        dimensions_ldu=(g.high - g.low).round(4).tolist(),
        triangles=len(g.faces),
        studs_ldu_normal=g.studs.round(3).tolist(),
        credit=[l[2:] for l in lines if l.startswith(("0 Author:", "0 !LICENSE"))],
    )


def bounds(parts):
    boxes = []
    for p in parts:
        g = geometry(p.part)
        mid = (g.high + g.low) / 2
        w = np.abs(p.matrix) @ ((g.high - g.low) / 2)
        c = p.xyz + p.matrix @ mid
        boxes.append([c - w, c + w])
    b = np.array(boxes)
    return np.stack((b[:, 0].min(0), b[:, 1].max(0)))
