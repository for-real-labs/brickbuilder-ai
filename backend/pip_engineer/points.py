"""Exchange paired stepped projections for tapered ends in their local frame."""

from dataclasses import replace

import numpy as np

from .frames import frame
from .surfaces import crossings


def points(parts):
    rails = [(i, p) for i, p in enumerate(parts) if p.part == "3666"]
    for i, upper in rails:
        if upper.color != 0:
            continue
        lower = next(
            (
                p
                for _, p in rails
                if p.color == upper.color
                and np.allclose(p.matrix, upper.matrix, atol=0.0001)
                and np.allclose(p.xyz, upper.xyz + upper.matrix @ [0, 40, 0], atol=0.01)
            ),
            None,
        )
        if lower is None:
            continue
        # Require a stepped upper edge and matching single lower stop.
        expected = {
            (50, 0): "54200",
            (30, 0): "54200",
            (-10, -8): "3623",
            (50, 40): "54200",
        }
        remove = {i}
        for j, p in enumerate(parts):
            if p.color != upper.color or p.part not in ("54200", "3623"):
                continue
            x, y, z = upper.matrix.T @ (p.xyz - upper.xyz)
            key = round(x), round(y)
            if (
                expected.get(key) == p.part
                and abs(z) + abs(x - key[0]) + abs(y - key[1]) < 0.02
            ):
                remove.add(j)
                del expected[key]
        if expected:
            continue
        rest = [p for j, p in enumerate(parts) if j not in remove]
        rotation = upper.matrix @ np.array(frame(yaw=-90)[1])
        change = [
            replace(upper, part="3623", xyz=upper.xyz + upper.matrix @ [-30, 0, 0]),
            replace(
                upper,
                part="61406p05",
                matrix=rotation,
                xyz=upper.xyz + upper.matrix @ [-10, -8, -10],
            ),
            replace(
                lower,
                part="49668",
                matrix=rotation,
                xyz=lower.xyz + lower.matrix @ [50, -8, 0],
            ),
        ]
        if next(crossings(change + rest, {0, 1, 2}), None) is None:
            return rest + change, upper.section
    return parts, None
