"""Combine complete runs of rectangular supports while preserving the outer faces."""

from collections import defaultdict
from functools import lru_cache

import numpy as np

from .ldraw import Instance
from .parts import RECT, colors, profile, rotation

# Tall solids with the same top and bottom sites as ordinary stacked bricks.
TALL = ("14716", "2453b", "22886", "30145", "49311")
SOLIDS = frozenset((*RECT["plate"], *RECT["brick"], *TALL))


@lru_cache(maxsize=1)
def _stock():
    options = {}
    for number in sorted(SOLIDS):
        spec = profile(number)
        for face in ("R", "B"):
            w, d = spec.width * 20, spec.depth * 20
            if face == "R":
                w, d = d, w
            options[w, spec.height * 8, d] = number, face
    return options


def _combine(parts, axis, studs):
    lines = defaultdict(list)
    result = []
    for p in parts:
        if (
            p.part not in SOLIDS
            or not p.section
            or not np.array_equal(p.matrix[:, 1], [0, 1, 0])
            or not np.array_equal(p.matrix, p.matrix.round())
        ):
            result.append(p)
            continue
        spec = profile(p.part)
        size = np.abs(p.matrix) @ [20 * spec.width, 8 * spec.height, 20 * spec.depth]
        start = p.xyz - [size[0] / 2, 0, size[2] / 2]
        key = tuple((start[i], size[i]) for i in range(3) if i != axis)
        lines[p.section, p.color, key].append((start[axis], size, p))

    options = _stock()
    for (section, color, _), line in lines.items():
        line.sort(key=lambda item: item[0])
        i = 0
        while i < len(line):
            start, size, first = line[i]
            end = start + size[axis]
            winner, after = first, i + 1
            for j in range(i + 1, len(line)):
                pos, extent, _ = line[j]
                if pos != end:
                    break
                end += extent[axis]
                dims = list(size)
                dims[axis] = end - start
                if dims[axis] > 320:
                    break
                option = options.get(tuple(dims))
                if option and color in colors(option[0]):
                    number, face = option
                    xyz = first.xyz.copy()
                    if axis != 1:
                        xyz[axis] += (dims[axis] - size[axis]) / 2
                    turn = rotation(face)
                    if number in TALL and not any(
                        tuple(xyz + turn @ site) in studs for site in profile(number).sockets
                    ):
                        continue
                    winner = Instance(number, color, xyz, turn, section)
                    after = j + 1
            result.append(winner)
            i = after
    return result


def compact(parts):
    """Only remove internal seams. Revalidate stability and insertion after packing."""
    studs = {
        tuple(p.xyz + p.matrix @ site[:3])
        for p in parts
        if p.part in SOLIDS and np.array_equal(p.matrix[:, 1], [0, 1, 0])
        for site in profile(p.part).studs
    }
    best = parts
    for axes in ((1, 0, 2), (0, 2, 1), (2, 0, 1)):
        variant = parts
        for axis in axes:
            variant = _combine(variant, axis, studs)
        if len(variant) < len(best):
            best = variant
    return best
