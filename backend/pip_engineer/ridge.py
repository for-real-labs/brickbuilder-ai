"""Finish the exposed stair steps surrounding a fan of adjustable blades."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fanfit import hits, make_pose, neighbors
from .fit import verify
from .frames import frame
from .infill import bounds, sites
from .surfaces import crossings
from .workshop import instances


def shorten(parts, graph, regions):
    """A lone square end cap on a three-stud plate can retreat by one stud."""
    result = list(parts)
    omit = set()
    for i, p in enumerate(parts):
        if (
            p.part != "3024"
            or not any(
                0 <= x - side * p.xyz[0] <= 130 and -20 <= p.xyz[1] - y <= 140
                for side, x, y in regions
            )
            or i not in graph
            or graph.degree(i) != 1
            or p.matrix[2, 1] < 0.999
        ):
            continue
        j = next(iter(graph[i]))
        q = parts[j]
        if (
            q.part == "3623"
            and abs(q.matrix[1, 0]) > 0.999
            and np.allclose(p.xyz, q.xyz + [0, -20, -8])
        ):
            result[j] = replace(q, part="3023", xyz=q.xyz + [0, 10, 0])
            omit.add(i)
    return [p for i, p in enumerate(result) if i not in omit]


def edges(parts, pairs):
    arms, links = neighbors(parts, pairs)
    regions = []
    for group in nx.connected_components(nx.Graph(links)):
        if len(group) < 4:
            continue
        points = np.array([parts[a].xyz for a in group])
        side = int(np.sign(parts[arms[min(group)][0]].matrix[0, 0]))
        if side:
            regions.append((side, max(side * points[:, 0]), points[:, 1].min()))
    if not regions:
        return parts
    trial = shorten(parts, nx.Graph(pairs), regions)
    lo, hi = bounds(trial)
    pool = {}
    for i, pt, rear in sites(trial, lo, hi):
        if rear:
            continue
        for side, x, y in regions:
            if 0 <= x - side * pt[0] <= 130 and -20 <= pt[1] - y <= 140:
                pool[tuple(pt)] = (i, side)
    new = []
    for pt, (i, side) in sorted(pool.items()):
        if (pt[0], pt[1] - 20, pt[2]) in pool:
            continue
        for pid, offset, yaw in [
            ("11477", -10 * side, -90 * side),
            ("54200", 0, 180),
            ("3070b", 0, 0),
        ]:
            p = replace(
                trial[i],
                part=pid,
                xyz=np.array(pt) + [offset, 0, -8 if pid == "3070b" else 0],
                matrix=np.array(frame(pitch=90, yaw=yaw)[1]),
            )
            if (
                not hits(make_pose([p]), trial, lo, hi)
                and next(crossings(new + [p], {len(new)}), None) is None
            ):
                new.append(p)
                break
        if len(new) >= 48:
            break
    return trial + new if new else parts


def lip(parts):
    """Use the two outer studs of a wide windscreen to bridge across its top."""
    for p in parts:
        if p.part != "45705" or not np.allclose(
            p.matrix, frame(pitch=90)[1], atol=0.001
        ):
            continue

        def piece(pid, x, y, z, yaw=0, base=p):
            return replace(
                base,
                part=pid,
                xyz=base.xyz + [x, y, z],
                matrix=np.array(frame(pitch=90, yaw=yaw)[1]),
            )

        return (
            [piece("3023", 30 * s, -20, -8, 90) for s in (-1, 1)]
            + [piece("3666", 0, -30, -16)]
            + [piece("15068", x, -40, -16) for x in (-40, 0, 40)]
        )
    return []


def candidates(workshop, source):
    script = workshop.runner.run((source / "build.py").read_text())
    if script.error or not script.build:
        return []
    parts = instances(script.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    trial = edges(parts, pairs)
    options = []
    if trial is not parts and verify(
        workshop, source / "edges", trial, {"edges": True}
    ):
        options.append(source / "edges")
    else:
        trial = parts
    extra = lip(trial)
    if extra and verify(workshop, source / "lip", trial + extra, {"lip": True}):
        options.append(source / "lip")
    return options
