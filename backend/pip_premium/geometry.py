"""Read hierarchical MPDs and resolve actual geometry from a local LDraw installation."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from .diagnostics import overlaps


@dataclass
class Piece:
    name: str
    color: int
    xyz: np.ndarray
    rotation: np.ndarray
    section: str = ""


def placement(line: str) -> Piece:
    fields = line.split(maxsplit=14)
    if len(fields) != 15:
        raise ValueError(f"Incomplete placement: {line[:100]}")
    data = np.array(fields[2:14], dtype=float)
    if not np.isfinite(data).all() or abs(data).max() > 1e6:
        raise ValueError("Invalid coordinates")
    return Piece(fields[14].lower().replace("\\", "/"), int(fields[1], 0), data[:3], data[3:].reshape(3, 3))


def sections(text):
    groups = {}
    current = "main.ldr"
    for raw in text.splitlines():
        line = raw.strip()
        if line.upper().startswith("0 FILE "):
            current = line[7:].strip().lower().replace("\\", "/")
            if current in groups:
                raise ValueError(f"Repeated section: {current}")
            groups[current] = []
        elif line.startswith(("1 ", "1\t")):
            groups.setdefault(current, []).append(placement(line))
        elif line and line[0] != "0":
            raise ValueError(f"Expected LDraw placements, got {line[:100]}")
    if not groups:
        raise ValueError("Empty model")
    return groups


def expand(groups, root=None):
    parts = []
    visits = 0

    def walk(name, offset, axes, color, path):
        nonlocal visits
        if name in path or len(path) > 48:
            raise ValueError(f"Recursive or over-deep MPD: {name}")
        for child in groups[name]:
            visits += 1
            if visits > 30000:
                raise ValueError("Model exceeds local expansion limit")
            xyz = offset + axes @ child.xyz
            rot = axes @ child.rotation
            if np.abs(rot).max() > 1e4 or np.abs(xyz).max() > 1e8:
                raise ValueError("MPD transformation out of range")
            shade = color if child.color == 16 else child.color
            if child.name in groups:
                walk(child.name, xyz, rot, shade, (*path, name))
            else:
                parts.append(Piece(child.name, shade, xyz, rot, name))

    walk(root or next(iter(groups)), np.zeros(3), np.eye(3), 16, ())
    if not parts:
        raise ValueError("Root has no parts")
    return parts


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.mesh = lru_cache(maxsize=2048)(self._mesh)
        self.bounds = lru_cache(maxsize=2048)(self._bounds)
        self.files = {}
        self.titles = {}
        for folder in ("p", "parts"):
            base = root / folder
            for path in base.rglob("*.dat"):
                key = path.relative_to(base).as_posix().lower()
                self.files[key] = path
                if folder == "parts" and "/" not in key:
                    with path.open(errors="replace") as source:
                        self.titles[key] = source.readline().strip()[2:]
        self.colors = {}
        for line in (root / "LDConfig.ldr").read_text(errors="replace").splitlines():
            match = re.search(r"!COLOUR\s+(\S+)\s+CODE\s+(\d+)\s+VALUE\s+#(\w{6})", line)
            if match:
                label, code, rgb = match.groups()
                self.colors[int(code)] = (label, tuple(bytes.fromhex(rgb)))

    def _mesh(self, name):
        if name not in self.files:
            raise ValueError(f"Unknown part {name}")
        chunks, colors = [], []
        for line in self.files[name].read_text(errors="replace").splitlines():
            fields = line.split()
            if not fields:
                continue
            if fields[0] == "1":
                child = placement(line)
                vertices, paint = self.mesh(child.name)
                chunks.append(vertices @ child.rotation.T + child.xyz)
                colors.append(np.where(paint == 16, child.color, paint))
            elif fields[0] in ("3", "4"):
                vertices = np.array(fields[2:], dtype=float).reshape(-1, 3)
                faces = [[0, 1, 2]] if fields[0] == "3" else [[0, 1, 2], [0, 2, 3]]
                chunks.append(vertices[faces])
                colors.append(np.full(len(faces), int(fields[1], 0)))
        if not chunks:
            return np.empty((0, 3, 3)), np.empty(0, int)
        return np.concatenate(chunks), np.concatenate(colors)

    def _bounds(self, name):
        points = self.mesh(name)[0].reshape(-1, 3)
        if not len(points):
            raise ValueError(f"No geometry for {name}")
        return np.stack((points.min(0), points.max(0)))


def boxes(library, parts):
    out = []
    for part in parts:
        lo, hi = library.bounds(part.name)
        center = part.xyz + part.rotation @ ((hi + lo) / 2)
        half = abs(part.rotation) @ ((hi - lo) / 2)
        out.append([center - half, center + half])
    return np.array(out)


def inspect_model(library, parts):
    """Broad-phase only. Proximity does not imply a connection."""
    missing = Counter(p.name for p in parts if p.name not in library.titles)
    invalid = [p.name for p in parts if not np.allclose(p.rotation.T @ p.rotation, np.eye(3), atol=0.005)]
    report = {
        "parts": len(parts),
        "combinations": len({(p.name, p.color) for p in parts}),
        "unknown": dict(missing),
        "non_rigid": len(invalid),
        "examples": invalid[:5],
    }
    known = [p for p in parts if p.name in library.titles]
    if not known:
        return report
    report.update(overlaps(library, known))
    lo, hi = boxes(library, known).transpose(1, 0, 2)
    report["size_studs_xyz"] = ((hi.max(0) - lo.min(0)) / 20).round(2).tolist()
    tree = cKDTree((lo + hi) / 2)
    radius = (hi - lo).max(axis=1) / 2
    isolated = []
    max_radius = radius.max()
    for i in range(len(known)):
        near = tree.query_ball_point((lo[i] + hi[i]) / 2, radius[i] + max_radius + 2, p=np.inf)
        if not any(j != i and np.all(lo[i] <= hi[j] + 2) and np.all(lo[j] <= hi[i] + 2) for j in near):
            p = known[i]
            isolated.append(f"{p.section} {p.name} at {p.xyz.round(1).tolist()}")
    report["isolated_boxes"] = len(isolated)
    report["isolated_examples"] = isolated[:6]
    seen = set()
    duplicates = []
    for p in known:
        pose = (p.name, *p.xyz.round(2), *p.rotation.flatten().round(3))
        if pose in seen and len(duplicates) < 4:
            duplicates.append(f"{p.section[:60]} {p.name} at {p.xyz.round(2).tolist()}")
        seen.add(pose)
    report["duplicate_placements"] = len(known) - len(seen)
    if duplicates:
        report["duplicate_examples"] = duplicates
    return report
