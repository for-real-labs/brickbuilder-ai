"""Find a bridge between a fixed support and a moving measured section."""

import json
from heapq import nsmallest
from itertools import product

import numpy as np

from . import assemblies, contact, donor_fit, ldraw, parts
from .seated_figure import rotation


def offered(path):
    result = {}
    for name in ("bearing-options.json", "assembly-options.json"):
        file = path / name
        if not file.exists():
            continue
        for row in json.loads(file.read_text())[:16]:
            key = row["key"]
            if key in result or row["ids"][:2] != ["3680", "3679"]:
                continue
            try:
                module = assemblies.resolve(key)
                donor_fit.receiver(module)
            except (KeyError, ValueError, OSError):
                continue
            result[key] = module
    return result


def seats(holes):
    """Centers of full 2x2 seats on the underside of a group."""
    offsets = [(x, 0, z) for x, z in product((-10, 10), repeat=2)]
    for hole in sorted(holes):
        center = np.array(hole) + (10, 0, 10)
        if all(tuple(center + delta) in holes for delta in offsets):
            yield center


def underside(rows):
    holes = set()
    for number, xyz, mat in rows:
        if not np.array_equal(mat[:, 1], [0, 1, 0]):
            continue
        for point in parts.profile(number).sockets:
            holes.add(tuple(xyz + mat @ point))
    if holes:
        bottom = max(p[1] for p in holes)
        yield from seats({p for p in holes if p[1] == bottom})


def bridges(module, supports, loads):
    """Span two disjoint seats on a plate from the suggested assembly."""
    for plate in module.pieces:
        if plate.part not in parts.RECT["plate"]:
            continue
        spec = parts.profile(plate.part)
        for yaw in (0, 90):
            mat = rotation(yaw, 1).round()
            centers = list(seats({tuple(mat @ s[:3]) for s in spec.studs}))
            for start, end in product(centers, repeat=2):
                if max(abs(start - end)) < 40:
                    continue
                for fixed, load in product(supports, loads):
                    origin = fixed - start
                    pivot = origin + end - [0, 8, 0]
                    shift = pivot - load
                    score = (np.linalg.norm(shift), np.linalg.norm(end - start))
                    yield score, plate, yaw, origin, pivot, shift


def clears(fixed, moving, pivot, shift):
    """Screen the measured supports and payload at five-degree intervals."""
    stationary = [ldraw.Instance(n, 0, pos, mat) for n, pos, mat in fixed]
    for angle in range(-30, 31, 5):
        turn = rotation(angle, 1)
        for number, pos, mat in moving:
            xyz = pivot + turn @ (pos + shift - pivot)
            piece = ldraw.Instance(number, 0, xyz, turn @ mat)
            if any(contact.contact(base, piece) == 2 for base in stationary):
                return False
    return True


def insert(code, anchor, model, shared, lines, module):
    """Move only an unchanged tool-generated payload. Never delete a support."""
    block = "\n".join(lines)
    if not block or code.count(block) != 1:
        raise ValueError("Fit the section first or restore the unchanged fit")
    ref = model[anchor - 1]
    fixed = []
    for i in shared:
        p = model[i - 1]
        xyz = ref.matrix.T @ (p.xyz - ref.xyz)
        mat = ref.matrix.T @ p.matrix
        fixed.append((p.part, xyz.round(), mat.round()))
    rows = [json.loads("[" + line[11:-1] + "]") for line in lines]
    moving = []
    for _, part, _, x, y, z, *angles in rows:
        mat = np.eye(3)
        for angle, axis in zip(angles, (1, 0, 2), strict=True):
            mat = mat @ rotation(angle, axis).round()
        moving.append((part, np.array([x, y, z]), mat))
    choices = bridges(module, list(underside(fixed)), list(underside(moving)))
    best = next(
        (
            c
            for c in nsmallest(12, choices, key=lambda c: c[0])
            if clears(fixed, moving, c[4], c[5])
        ),
        None,
    )
    if best is None:
        raise ValueError("No compatible plate and full underside seats")
    _, plate, yaw, origin, pivot, shift = best
    for row in rows:
        row[3:6] = list(map(int, row[3:6] + shift))
    for piece, pos, angle in [
        (plate, origin, yaw),
        *((p, pivot, 0) for p in donor_fit.receiver(module)),
    ]:
        color = parts.match(piece.part, piece.color)
        rows.append([anchor, piece.part, color, *map(int, pos), angle])
    replacement = "\n".join("studyLocal(" + json.dumps(row)[1:-1] + ")" for row in rows)
    return code.replace(block, replacement)
