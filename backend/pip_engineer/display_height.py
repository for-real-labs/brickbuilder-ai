"""Raise a display on copies of its lowest course and move paired stalks off center."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fit import verify
from .frames import frame
from .workshop import instances


def taller(parts, pairs):
    graph = nx.Graph(pairs)
    # Find the seating plane from a matching pair of side-stud feet.
    seats = {
        tuple(p.xyz)
        for p in parts
        if p.part == "11211" and np.allclose(p.matrix, np.eye(3))
    }
    if not seats:
        return
    y = max(pos[1] for pos in seats)
    if sum(pos[1] == y for pos in seats) != 2:
        return
    plane = y + 24
    graph.remove_edges_from(
        [
            (i, j)
            for i, j in pairs
            if (parts[i].xyz[1] < plane) != (parts[j].xyz[1] < plane)
        ]
    )
    stalks = []
    cores = []
    for group in nx.connected_components(graph):
        if len(group) < 20 or max(parts[i].xyz[1] for i in group) != y:
            continue
        bottom = [parts[i] for i in sorted(group) if parts[i].xyz[1] == y]
        if any(not np.allclose(p.matrix, np.eye(3)) for p in bottom):
            continue
        if (
            len(bottom) == 1
            and bottom[0].part == "3062b"
            and any(parts[i].part == "30367" for i in group)
        ):
            stalks.append((group, bottom))
        if sorted(p.part for p in bottom) == ["11211", "11211", "3010"]:
            cores.append((group, bottom))
    if len(stalks) != 2 or len(cores) != 1:
        return
    mid = np.mean([p.xyz[0] for p in cores[0][1]])
    side = np.sign(stalks[0][1][0].xyz[0] - mid)
    if not side or side * (stalks[1][1][0].xyz[0] - mid) <= 0:
        return
    result = list(parts)
    omit = set()
    for group, bottom in stalks + cores:
        stalk = len(bottom) == 1
        levels = 4 if stalk else 1
        move = np.array([20 * side, 0, -20]) if stalk else np.zeros(3)
        if stalk:
            top = bottom[0].xyz + move + [0, 16, 0]
            for i, p in enumerate(parts):
                if (
                    p.part in {"3070b", "98138", "4073"}
                    and np.allclose(p.xyz, top)
                    and graph.degree(i) <= 1
                ):
                    omit.add(i)
        for i in group:
            p = parts[i]
            result[i] = replace(p, xyz=p.xyz + move - [0, 24 * levels, 0])
        for p in bottom:
            for n in range(levels):
                result.append(replace(p, xyz=p.xyz + move - [0, 24 * n, 0]))
                if p.part == "11211":
                    result.append(
                        replace(
                            p,
                            part="3069b",
                            matrix=np.array(frame(pitch=90)[1]),
                            xyz=p.xyz + [0, 10, -18],
                        )
                    )
    return [p for i, p in enumerate(result) if i not in omit]


def raised(workshop, source, dest):
    script = workshop.runner.run((source / "build.py").read_text())
    if script.error or not script.build:
        return
    trial = taller(
        instances(script.build),
        json.loads((source / "parts.json").read_text())["joints"],
    )
    if trial and verify(workshop, dest, trial, {"raised": True, "parent": source.name}):
        return dest


def ripples(workshop, source, dest):
    """Carry the lighter inner trim up the lower half of a diagonal panel."""
    from .water import rebuild

    script = workshop.runner.run((source / "build.py").read_text())
    if script.error or not script.build:
        return
    parts = instances(script.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    graph = nx.Graph(pairs)
    for i, p in enumerate(parts):
        if (
            p.part != "2445"
            or p.matrix[2, 1] < 0.999
            or abs(p.matrix[1, 0]) < 0.8
            or i not in graph
        ):
            continue
        near = nx.single_source_shortest_path_length(graph, i, cutoff=2)
        caps = [
            j
            for j in near
            if parts[j].part in ("15068", "11477") and parts[j].xyz[1] > p.xyz[1]
        ]
        colors = {parts[j].color for j in caps if parts[j].part == "11477"}
        if len(colors) == 1 and len(caps) == 5:
            for j in caps:
                parts[j] = replace(parts[j], color=next(iter(colors)))
    pool = rebuild(parts, pairs)
    if pool is not parts and verify(
        workshop, dest, pool, {"ripples": True, "parent": source.name}
    ):
        return dest


def highlights(workshop, source, dest):
    """Add white under the clear wave caps and repeat the inner accent color."""
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    graph = nx.Graph(json.loads((source / "parts.json").read_text())["joints"])
    sections = {p.section for p in parts if p.color == 47 and p.part == "54200"}
    for i, p in enumerate(parts):
        if (
            p.section in sections
            and p.color == 47
            and p.part in ("3005", "3024")
            and p.xyz[1] >= -64
            and p.matrix[1, 1] > 0.999
        ):
            parts[i] = replace(p, color=15)
        if (
            p.part != "2445"
            or p.matrix[2, 1] < 0.999
            or abs(p.matrix[1, 0]) < 0.8
            or i not in graph
        ):
            continue
        near = nx.single_source_shortest_path_length(graph, i, cutoff=2)
        caps = [j for j in near if parts[j].part in ("15068", "11477")]
        colors = {parts[j].color for j in caps if parts[j].color != p.color}
        if len(colors) == 1 and len(caps) == 10:
            for j in caps:
                if parts[j].part == "11477" or parts[j].xyz[1] > p.xyz[1] - 20:
                    parts[j] = replace(parts[j], color=next(iter(colors)))
    if verify(workshop, dest, parts, {"highlights": True, "parent": source.name}):
        return dest
