"""Re-seat a hinged assembly closer to the deck by removing complete spacer layers."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .fanfit import hits, make_pose
from .fit import verify
from .infill import bounds
from .workshop import instances

HEIGHTS = dict.fromkeys(
    ["3024", "3023", "3623", "3710", "3666", "3022", "3021", "3020", "3795", "3034"], 8
)
HEIGHTS.update(
    dict.fromkeys(
        ["3005", "3004", "3622", "3010", "3009", "3003", "3002", "3001", "2456"], 24
    )
)


def stacks(parts, pairs):
    graph = nx.Graph(pairs)
    if len(graph) != len(parts) or not parts or not nx.is_connected(graph):
        return
    cut = graph.copy()
    for i, p in enumerate(parts):
        if p.part != "3937" or p.matrix[1, 1] < 0.999:
            continue
        for j in graph[i]:
            q = parts[j]
            if q.part in HEIGHTS and abs(q.xyz[1] - p.xyz[1] - 24) < 0.01:
                cut.remove_edge(i, j)
    for top in nx.connected_components(cut):
        if not 10 <= len(top) <= min(250, len(parts) // 3):
            continue
        feet = {i for i, _ in nx.edge_boundary(graph, top)}
        if len(feet) != 2 or any(parts[i].part != "3937" for i in feet):
            continue
        sockets = np.array(
            [
                parts[i].xyz + parts[i].matrix @ [x, 24, 0]
                for i in sorted(feet)
                for x in (-10, 10)
            ]
        )
        if np.ptp(sockets[:, 1]) > 0.01:
            continue
        omitted = set()
        drop = 0
        while drop < 48:
            layer = set(nx.node_boundary(graph, top | omitted))
            heights = {HEIGHTS.get(parts[i].part) for i in layer}
            if not 1 <= len(layer) <= 6 or len(heights) != 1 or None in heights:
                break
            if any(
                parts[i].matrix[1, 1] < 0.999
                or abs(parts[i].xyz[1] - sockets[0, 1] - drop) > 0.01
                for i in layer
            ):
                break
            drop += heights.pop()
            omitted.update(layer)
            if drop > 48 or not nx.is_connected(
                nx.restricted_view(graph, top | omitted, [])
            ):
                break
            deck = nx.node_boundary(graph, top | omitted)
            if any(abs(parts[i].xyz[1] - sockets[0, 1] - drop) > 0.01 for i in deck):
                break
            seats = {
                tuple((parts[i].xyz + parts[i].matrix @ s[:3]).round(3))
                for i in deck
                for s in geometry(parts[i].part).studs
                if (parts[i].matrix @ s[3:])[1] < -0.999
            }
            for x in (0, 1, -1, 2, -2):
                delta = np.array([20 * x, drop, 0])
                if all(tuple(pt.round(3)) in seats for pt in sockets + delta):
                    yield top, omitted.copy(), delta


def candidate(workshop, source, dest):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    for top, removed, delta in sorted(stacks(parts, pairs), key=lambda row: -row[2][1])[
        :24
    ]:
        fixed = [p for i, p in enumerate(parts) if i not in removed and i not in top]
        moved = [replace(parts[i], xyz=parts[i].xyz + delta) for i in sorted(top)]
        if hits(make_pose(moved), fixed, *bounds(fixed)):
            continue
        if verify(
            workshop,
            dest,
            fixed + moved,
            {"shift": delta.tolist(), "removed": sorted(removed)},
        ):
            return dest
        break
