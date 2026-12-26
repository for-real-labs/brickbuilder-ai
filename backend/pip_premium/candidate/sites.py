"""Locate exterior surfaces for a small mounted assembly on a checked draft."""

from collections import defaultdict
from math import ceil, floor
from typing import NamedTuple

import numpy as np

from .. import grid
from ..geometry import boxes

_BLOCKS = {str(pid) + ".dat" for table in (grid.B, grid.P) for pid in table.values()}


class Seat(NamedTuple):
    x: int
    z: int
    h: int
    a: int
    width: int
    rows: int
    base: int


def _planes(lib, parts):
    """Project the outermost occupied interval onto the four vertical planes."""
    layers = {a: {} for a in (0, 90, 180, 270)}
    budget = 400000
    for part, (minimum, maximum) in zip(parts, boxes(lib, parts)):
        lo = np.array([minimum[0] / 20, minimum[2] / 20, -maximum[1] / 8])
        hi = np.array([maximum[0] / 20, maximum[2] / 20, -minimum[1] / 8])
        usable = (
            part.name in _BLOCKS
            and np.allclose(part.rotation[1], (0, 1, 0), atol=0.00001)
            and abs(part.rotation).max(axis=1).min() > 0.99999
            and all(abs(value - round(value)) < 0.001 for value in (*lo, *hi[:2], part.xyz[1] / 8))
            and getattr(lib, "opacity", {}).get(part.color, 1) == 1
        )
        if usable:
            # Only the vertical wall belongs to the plate or brick.
            # Count the studs in the next part's course instead.
            hi[2] = -part.xyz[1] / 8
        bottom, top = floor(lo[2] + 0.01), ceil(hi[2] - 0.01)
        tag = part.color if usable else None
        for axis, a, opposite in ((0, 90, 270), (1, 0, 180)):
            begin, end = floor(lo[1 - axis] + 0.01), ceil(hi[1 - axis] - 0.01)
            budget -= (end - begin) * (top - bottom)
            if budget < 0:
                return {}
            for angle, depth in ((a, -lo[axis]), (opposite, hi[axis])):
                view = layers[angle]
                for i in range(begin, end):
                    for h in range(bottom, top):
                        prev = view.get((i, h))
                        if (
                            prev is None
                            or depth > prev[0] + 0.01
                            or (tag is None and depth >= prev[0] - 0.01)
                        ):
                            view[i, h] = (depth, tag)
    return layers


def _seats(view, angle, stock):
    """Rank solid rectangles by area, then margin. No two touch the same face cell."""
    by_wall = defaultdict(set)
    for (u, h), (distance, color) in view.items():
        if color in stock.get("87087", ()):
            coord = -round(distance) if angle in (90, 0) else round(distance) - 1
            by_wall[coord, color].add((u, h))
    for (pos, color), area in by_wall.items():
        if len(area) < 12:
            continue
        candidates = []
        for rows, height in ((4, 10), (2, 5), (1, 3)):
            starts = {(u, h) for u, h in area if all((u, h + k) in area for k in range(1, height))}
            for begin, h in sorted(starts):
                if (begin - 1, h) in starts:
                    continue
                length = 1
                while (begin + length, h) in starts:
                    length += 1
                width = next(
                    (
                        size
                        for size in (8, 6, 4)
                        if size <= length and color in stock.get(str(grid.P[size, rows]), ())
                    ),
                    0,
                )
                if not width:
                    continue
                u = begin + (length - width) // 2
                x, z = (pos, u) if angle % 180 else (u, pos)
                slot = Seat(x, z, h, angle, width, rows, color)
                room = sum(all((j, h + k) in area for j in range(u, u + width)) for k in (-1, height))
                candidates.append((width * rows, room, length, slot, u, height))
        used = set()
        for _, _, _, slot, u, height in sorted(candidates, reverse=True):
            cells = {(u + i, slot.h + j) for i in range(slot.width) for j in range(height)}
            if not cells.intersection(used):
                yield slot
                used.update(cells)


def sites(lib, parts, stock):
    """Advisory only. The rebuilt model still needs real wall studs and a clear insertion path."""
    candidates = []
    if not parts:
        return []
    for angle, view in _planes(lib, parts).items():
        if not view:
            continue
        bottom = min(h for _, h in view)
        for seat in _seats(view, angle, stock):
            if seat.h > bottom + 1:
                candidates.append(seat)
    return sorted(candidates, key=lambda slot: (-slot.rows * slot.width, -slot.h, slot))[:8]
