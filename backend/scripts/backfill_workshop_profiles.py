"""One-time, offline measurements. Only explicit fixture-tested IDs can enter the extension."""

import argparse
import csv
import json
import re
from functools import cache
from pathlib import Path

import numpy as np

from pip_agent.ldraw import LDrawLibrary
from pip_premium_chatgpt.engine import backfill, ldraw, parts
from pip_premium_chatgpt.engine.catalog import db
from src.utils.supplier_catalog import catalog_path

# Similar supplier descriptions do not establish interchangeability.
ALTERNATIVES = {
    "93081a": ("95828", "BrickLink ID in LDraw header"),
    "19482": ("19482-f1", "retracted pump only"),
    "1941": ("20612", "compare open stud variant"),
    "2827": ("53400", "compare track ends and radius"),
}
PRIMITIVE = re.compile(r"(joint8(?:ball|socket\d*)|phandle\d*)\.dat")


def cross_section(faces, y):
    """Cut triangles between vertices. Return the ends of the resulting XZ segments."""
    above = faces[:, :, 1] > y
    tri = faces[above.any(1) & ~above.all(1)].astype(float)
    a, b = tri, np.roll(tri, 1, axis=1)
    mask = (a[:, :, 1] > y) != (b[:, :, 1] > y)
    a, b = a[mask], b[mask]
    points = a + (b - a) * ((y - a[:, 1]) / (b[:, 1] - a[:, 1]))[:, None]
    return points[:, ::2].reshape(-1, 2, 2)


def surrounds(segments, center):
    """Require clearance and distributed tangencies around a 6 LDU radius stud."""
    a = segments[:, 0] - center
    v = segments[:, 1] - segments[:, 0]
    t = -(a * v).sum(1) / np.maximum((v * v).sum(1), 1e-12)
    nearest = a + v * t.clip(0, 1)[:, None]
    radii = np.linalg.norm(nearest, axis=1)
    if np.any(radii < 5.75):
        return False
    contacts = nearest[radii <= 6.35]
    if len(contacts) < 3:
        return False
    angles = np.sort(np.arctan2(contacts[:, 1], contacts[:, 0]))
    return np.diff(angles, append=angles[0] + 2 * np.pi).max() < np.pi - 0.01


def sockets(mesh):
    """Probe plausible grids at two depths. These observations alone never authorize a fit."""
    bottom = float(mesh.high[1])
    if bottom - mesh.low[1] < 4:
        return []
    low, high = mesh.low[::2], mesh.high[::2]
    origins = {tuple(np.round(low / 10) * 10 + 10)}
    origins.update(tuple(s[[0, 2]]) for s in mesh.studs if s[4] == -1)
    centers = set()
    for x, z in {(x % 20, z % 20) for x, z in origins}:
        start = low + 6 + (([x, z] - (low + 6)) % 20)
        for i in np.arange(start[0], high[0] - 5.99, 20):
            for j in np.arange(start[1], high[1] - 5.99, 20):
                centers.add((float(i), float(j)))
    sections = [cross_section(mesh.faces, bottom - y) for y in (1.37, 3.13)]
    return [
        [x, bottom, z] for x, z in sorted(centers) if all(surrounds(s, (x, z)) for s in sections)
    ]


def reader(extra):
    library = LDrawLibrary(ldraw.LIB)
    roots = [ldraw.LIB]
    if extra:
        roots.extend([extra / "UnOfficial", extra])

    @cache
    def locate(name):
        for root in roots:
            for folder in ("parts", "p"):
                path = root / folder / name
                if path.is_file():
                    return path
        raise FileNotFoundError(name)

    @cache
    def read(name):
        return locate(name).read_text(encoding="utf-8-sig", errors="replace").splitlines()

    @cache
    def mesh(name):
        return ldraw._triangulate(read(name), mesh)

    @cache
    def markers(name):
        result = []
        for line in read(name):
            if not line.startswith("1 "):
                continue
            _, pos, rot, child = ldraw.read1(line)
            if PRIMITIVE.fullmatch(child):
                result.append((child[:-4], pos, rot))
            elif any(locate(child).is_relative_to(root / "parts") for root in roots):
                for tag, pt, axes in markers(child):
                    result.append((tag, pos + rot @ pt, rot @ axes))
        return result

    def measure(number):
        source = "ldraw"
        actual, note = number, ""
        try:
            g = ldraw.geometry(number)
        except FileNotFoundError:
            actual, note = ALTERNATIVES.get(number, (number, ""))
            name = actual + ".dat"
            source = "alternate" if note else "supplemental"
            g = mesh(name)
        name = actual + ".dat"
        if not len(g.faces) or not np.isfinite(g.faces).all():
            raise ValueError(f"Invalid mesh {actual}")
        record = {
            "source": source,
            "geometry": actual,
            "bounds": np.array([g.low, g.high], float).round(5).tolist(),
            "studs": g.studs.round(5).tolist(),
            "socket_candidates": sockets(g),
        }
        if source == "ldraw":
            # Use Standard's measured connector conventions. These are evidence,
            # never automatic permission to mate two parts.
            ports = [
                [p.kind, *np.round([*p.position, *p.axis, p.length], 5).tolist()]
                for p in library.ports(number)
            ]
            walls = [
                [int(c.inside), *np.round([*c.base, *c.axis, c.length, c.radius], 5).tolist()]
                for c in library.cylinders(number)
                if 2 <= c.radius <= 11 and c.length >= 1
            ]
            if ports:
                record["ports"] = ports
            if walls:
                record["cylinders"] = walls
        if note:
            record["review"] = note
        cues = [
            [tag, *point.round(5).tolist(), *rot.flatten().round(5).tolist()]
            for tag, point, rot in markers(name)
        ]
        if cues:
            record["primitives"] = cues
        return record

    return measure


def write_measurements(extra, output):
    measure = reader(extra)
    rows = {}
    with catalog_path().open() as stream:
        names = {r["part_id"]: r["name"] for r in csv.DictReader(stream)}
    for part in sorted(set(db("available")) - parts.APPROVED):
        try:
            row = measure(part)
        except FileNotFoundError as exc:
            row = {"source": "missing", "review": str(exc)}
        rows[part] = dict(name=names[part], **row)
    output.write_text(
        "{\n"
        + ",\n".join(
            json.dumps(k) + ":" + json.dumps(r, separators=(",", ":"), allow_nan=False)
            for k, r in rows.items()
        )
        + "\n}\n"
    )


def fixture(part):
    """Exercise each recorded seat with an independent one-stud plate."""
    spec = backfill.supported(part)
    model = [ldraw.Instance(part, min(parts.colors(part)), ldraw.ZERO, ldraw.IDENTITY)] + [
        ldraw.Instance("3024", 0, pos.copy(), ldraw.IDENTITY) for pos in spec.sockets
    ]
    if backfill.tested()[part]["base"]:
        # Long overhangs need a real counterweight under the one-stud supports.
        # Align the support grid under the body center while covering all the seats.
        target = (spec.low + spec.high) / 2
        seats = spec.sockets
        reach = np.maximum(seats.max(axis=0) - target, target - seats.min(axis=0))
        base = "92438" if max(reach[0], reach[2]) > 70 else "41539"
        rotate = reach[2] > reach[0] and np.ptp(seats[:, 0]) <= 140
        rotation = parts.rotation("R") if rotate else ldraw.IDENTITY
        span = abs(rotation) @ (parts.profile(base).high - parts.profile(base).low) / 2 - 10
        origin = seats[0] + [10, 0, 10]
        center = origin + 20 * np.rint((target - origin) / 20)
        for axis in (0, 2):
            center[axis] = np.clip(
                center[axis], seats[:, axis].max() - span[axis], seats[:, axis].min() + span[axis]
            )
        center[1] = seats[0, 1] + 8
        model.append(ldraw.Instance(base, 0, center, rotation))
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write_measurements(args.extra, args.output)
