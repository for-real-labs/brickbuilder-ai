"""Move isolated bent stems between compatible foundation studs."""

from dataclasses import replace
from itertools import product

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import render

from .cutout import register
from .fanfit import bits, hits, make_pose
from .infill import VIEW, bounds
from .stem_fit import hues, regions


def stems(parts, graph):
    for i, q in enumerate(parts):
        if q.part != "62462" or i not in graph or graph.degree(i) != 2:
            continue
        base = [
            j
            for j in graph[i]
            if parts[j].part not in {"2780", "40378", "62462"}
            and parts[j].matrix[1, 1] > 0.999
        ]
        if len(base) != 1:
            continue
        j = base[0]
        graph.remove_edge(i, j)
        group = nx.node_connected_component(graph, i)
        graph.add_edge(i, j)
        if j in group or len(group) > 40:
            continue
        ids = {parts[b].part for b in group}
        if {"40378", "3941"} <= ids:
            yield i, sorted(group), parts[j].xyz[1]


def sites(parts, graph, y):
    studs = set()
    covers = {}
    for i, q in enumerate(parts):
        if q.matrix[1, 1] < 0.999:
            continue
        if (
            q.part == "3024"
            and i in graph
            and graph.degree(i) == 1
            and abs(q.xyz[1] + 8 - y) < 0.01
        ):
            covers[tuple(q.xyz[[0, 2]].round(2))] = i
        if abs(q.xyz[1] - y) > 0.01:
            continue
        for s in geometry(q.part).studs:
            pos = q.xyz + q.matrix @ s[:3]
            if abs(pos[1] - y) < 0.01 and (q.matrix @ s[3:])[1] < -0.999:
                studs.add(tuple(pos[[0, 2]].round(2)))
    return studs, covers


def layouts(parts, pairs, photo):
    """Yield the draft and up to four alternatives ranked by cap locations and silhouette."""
    yield parts, []
    graph = nx.Graph(pairs)
    groups = list(stems(parts, graph))
    if not 1 <= len(groups) <= 2:
        return
    if len({y for _, _, y in groups}) != 1:
        return
    studs, covers = sites(parts, graph, groups[0][2])
    moving = set().union(*(g for _, g, _ in groups))
    if len(moving) != sum(len(g) for _, g, _ in groups):
        return
    fixed = [
        q for i, q in enumerate(parts) if i not in moving and i not in covers.values()
    ]
    lo, hi = bounds(fixed)

    def view(row):
        return render(row, VIEW, 384, framing=parts, bg=None, aa=1, threads=1)

    colors = {
        parts[j].color for _, g, _ in groups for j in g if parts[j].part == "3941"
    }
    if len(colors) != 1:
        return

    def centers(im):
        field = next(hues(np.asarray(im) / 255, colors), None)
        return regions(field) if field is not None else []

    ref = register(photo, view(parts))
    targets = centers(ref)
    if len(targets) != len(groups):
        return
    groups.sort(key=lambda group: parts[group[0]].xyz[0])
    goal = bits(ref)
    base = bits(view(fixed))
    pools = []
    for (i, g, _), (u, v, _) in zip(groups, targets, strict=True):
        pool = []
        for site in sorted(studs):
            x, z = site - parts[i].xyz[[0, 2]]
            if max(abs(x), abs(z)) > 40:
                continue
            row = [replace(parts[j], xyz=parts[j].xyz + [x, 0, z]) for j in g]
            pose = make_pose(row)
            if hits(pose, fixed, lo, hi):
                continue
            im = view(row)
            pose.mask = bits(im)
            actual = centers(im)
            if not actual:
                continue
            dx, dy, _ = actual[0]
            error = np.hypot(dx - u, dy - v)
            pool.append((pose, covers.get(site), [i, int(x), int(z)], error))
        pools.append(pool)

    def rank(combo):
        mask = base
        for pose, _, _, _ in combo:
            mask |= pose.mask
        return (mask & goal).bit_count() / (mask | goal).bit_count() - 0.002 * sum(
            opt[-1] for opt in combo
        )

    limit = 4
    for combo in sorted(product(*pools), key=rank, reverse=True):
        if len(combo) == 2:
            other = combo[1][0].pieces
            initial = parts[groups[0][0]].xyz[0] - parts[groups[1][0]].xyz[0]
            span = combo[0][0].pieces[0].xyz[0] - other[0].xyz[0]
            if span * initial < 0.8 * initial**2:
                continue
            if hits(combo[0][0], other, *bounds(other)):
                continue
        edits = [move for _, _, move, _ in combo if any(move[1:])]
        if not edits:
            continue
        removed = moving | {idx for _, idx, _, _ in combo}
        out = [q for i, q in enumerate(parts) if i not in removed]
        yield out + [q for pose, _, _, _ in combo for q in pose.pieces], edits
        limit -= 1
        if not limit:
            return
