"""Two rigid roof skins with aligned bearings and a separate ridge support."""

import math
from functools import lru_cache
import numpy as np
from .ldraw import Instance
from .parts import ROOF_ANGLES, match, roof_lid, rotation, standard, rectangles, colors


def _spans(total, sizes):
    while total:
        step = next(v for v in sizes if v <= total)
        yield step
        total -= step


@lru_cache(maxsize=128)
def courses(total, large, second):
    sizes = (8, 6, 4, 2, 1) if large == 8 else (6, 4, 2, 1)
    if not second:
        return tuple(_spans(total, sizes))
    # Every interior seam must be covered by a plate on the other layer.
    blocked = set(np.cumsum(courses(total, large, False))[:-1])
    choices = {total: ()}
    for i in range(total - 1, -1, -1):
        if i in blocked:
            continue
        options = [(w, *choices[i + w]) for w in sizes if i + w in choices]
        if options:
            choices[i] = min(options, key=lambda seq: (len(seq), seq.count(1), max(seq) - min(seq)))
    return choices[0]


def _sheet(length, rows, overhang, roof, rim, rib):
    # Alternate seams both along and across the pitch. Every tile sits on a solid plate.
    catalog = rectangles()
    for h in (0, 1, 2):
        kind = "plate" if h < 2 else "tile"
        c = rim if h == 0 else roof
        u = -1
        spans = courses(length, 6, h == 1)
        if h == 2:
            spans = []
            while sum(spans) < length:
                n = sum(spans)
                spans.append(2 if n + 1 < length and (not rib or n % rib and (n + 1) % rib) else 1)
        for width in spans:
            tint = rim if h == 2 and rib and (u + 1) % rib == 0 else c
            v = -overhang
            lengths = [
                i
                for (k, w, i), (part, _) in catalog.items()
                if k == kind and w == width and tint in colors(part)
            ]
            # Keep full-width stock for structural layers. Available colors win on the outside.
            if 1 not in lengths:
                lengths = [i for k, w, i in catalog if k == kind and w == width]
            along = (
                courses(rows, 8, h == 1) if h < 2 else _spans(rows, sorted(lengths, reverse=True))
            )
            for depth in along:
                part, face = catalog[kind, width, depth]
                yield standard(
                    part, u, v, h, (0 if h < 2 and tint not in colors(part) else tint), face
                )
                v += depth
            u += width


def plane(x, z, y, hand, depth, rows, overhang, angle, rim, roof, rib, section):
    if (
        hand not in ("L", "R")
        or angle not in ROOF_ANGLES
        or not (4 <= depth <= 52 and 4 <= rows <= 58 and 0 <= overhang <= 2 and 0 <= rib <= 12)
    ):
        raise ValueError("Check roof span, side and supported angle")
    if y + math.ceil((24 + 20 * rows * math.sin(math.radians(angle)) + 24) / 8) > 220:
        raise ValueError("Roof exceeds vertical limit")
    out = []
    for i in range(0, depth - 1, 4):
        base = Instance(
            "3937",
            match("3937", rim),
            np.array([x * 20, -8 * (y + 3), 20 * (z + i) + 10]),
            rotation(hand),
            section,
        )
        out.extend([base, roof_lid(base, hand, angle)])
    # Include a pair of supports at opposite ends, at least two studs apart.
    if not out or depth - 2 - (out[-2].xyz[2] - 10 - 20 * z) / 20 >= 2:
        base = Instance(
            "3937",
            match("3937", rim),
            np.array([x * 20, -8 * (y + 3), 20 * (z + depth - 2) + 10]),
            rotation(hand),
            section,
        )
        out.extend([base, roof_lid(base, hand, angle)])
    lid = out[1]
    origin = lid.xyz.copy()
    origin[2] = 20 * (z + depth - 1 if hand == "L" else z)
    for p in _sheet(depth + 2, rows, overhang, roof, rim, rib):
        out.append(
            Instance(p.part, p.color, origin + lid.matrix @ p.xyz, lid.matrix @ p.matrix, section)
        )
    return out
