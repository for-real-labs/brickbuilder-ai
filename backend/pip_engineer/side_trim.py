"""Detail raised round inlays and smooth stacked, ribbed columns."""

from dataclasses import replace

import numpy as np

from .frames import frame
from .surfaces import crossings


def finish(parts, graph):
    edits = {}
    for i, p in enumerate(parts):
        if p.part == "92947" and any(
            parts[j].part == "92947" and parts[j].color == p.color for j in graph[i]
        ):
            edits[i] = replace(p, part="3941")
    for i, p in enumerate(parts):
        if p.part != "98138" or p.color != 0 or graph.degree(i) != 1:
            continue
        j = next(iter(graph[i]))
        base = parts[j]
        if base.part != "87087" or not np.allclose(
            base.xyz + base.matrix @ [0, 10, -18], p.xyz, atol=0.01
        ):
            continue

        def at(pid, x, y, z, pitch=0, yaw=0, color=base.color, base=base):
            return replace(
                base,
                part=pid,
                color=color,
                xyz=base.xyz + base.matrix @ [x, y, z],
                matrix=base.matrix @ frame(pitch=pitch, yaw=yaw)[1],
            )

        grid = {}
        for k, q in enumerate(parts):
            v = base.matrix.T @ (q.xyz - base.xyz)
            if (
                abs(v[2]) < 0.01
                and np.max(abs(v - v.round())) < 0.01
                and np.allclose(q.matrix, base.matrix, atol=0.001)
            ):
                grid[tuple(v.round().astype(int)[:2])] = k
        back = grid.get((-70, 24))
        if (
            back is None
            or parts[back].part != "3004"
            or parts[back].color != base.color
        ):
            continue
        if not all(
            grid.get((40, y)) is not None and parts[grid[40, y]].part == "87087"
            for y in (0, 24, 48)
        ):
            continue
        new = [at("87087", x, 24, 0) for x in (-80, -60)]
        new.extend(
            [
                at("4073", 0, 10, -18, 90, color=p.color),
                at("98138", 0, 10, -26, 90, color=p.color),
            ]
        )
        new.extend(at("4073", x, 34, -18, 90) for x in (-80, -60))
        new.extend(at("11477", x, 44, -18, 90, 180) for x in (-80, -60))
        new.extend(at("3023", 30, y, 0) for y in (88, 96, 104))
        rest = [q for k, q in enumerate(parts) if k not in (back, i)]
        if next(crossings(new + rest, set(range(len(new)))), None) is None:
            return edits, {back, i}, new
    return edits, set(), []
