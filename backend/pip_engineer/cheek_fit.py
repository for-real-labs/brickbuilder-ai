"""Rebalance two adjacent cheek stripes and turn an offset eye onto the upper row."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fit import verify
from .frames import frame
from .workshop import instances


def stripe(parts, graph, origin):
    ref = parts[origin]
    if ref.matrix[2, 1] < 0.999:
        return

    def at(x, y, z):
        return ref.xyz + ref.matrix @ [x, y, z]

    def single(pid, x, y, z):
        matches = [
            i
            for i, p in enumerate(parts)
            if p.section == ref.section
            and p.part == pid
            and graph.degree(i) == 1
            and np.allclose(p.xyz, at(x, y, z), atol=0.01)
        ]
        return matches[0] if len(matches) == 1 else None

    rear = single("11477", -30, 8, -24)
    mid = single("11477", 10, 8, -24)
    front = single("98138", 40, 0, -24)
    upper = single("98138", 40, 0, 0)
    if (
        None in (rear, mid, front, upper)
        or len({parts[i].color for i in (rear, mid, front)}) != 3
        or parts[front].color != parts[upper].color
    ):
        return
    trial = parts.copy()
    trial[rear] = replace(
        parts[rear], part="3070b", xyz=at(-40, 0, -24), matrix=ref.matrix
    )
    trial[mid] = replace(parts[mid], xyz=at(-10, 8, -24))
    trial[front] = replace(
        parts[front],
        part="11477",
        xyz=at(30, 8, -24),
        matrix=ref.matrix @ frame(yaw=-90)[1],
    )
    trial[upper] = replace(parts[upper], part="3070b", color=ref.color)
    # The eye can sit on the free end of a two-stud arm on a headlight brick.
    for i, p in enumerate(parts):
        if p.part != "3023" or graph.degree(i) != 2:
            continue
        stem, cap = sorted(graph[i], key=lambda j: parts[j].part)
        if (
            parts[stem].part != "4070"
            or parts[cap].part != "98138"
            or parts[cap].color != 0
            or graph.degree(cap) != 1
        ):
            continue
        if not np.allclose(parts[stem].xyz, at(20, -40, 0), atol=0.01):
            continue
        trial[i] = replace(
            p, matrix=ref.matrix @ frame(yaw=-90)[1], xyz=at(20, -48, 10)
        )
        trial[cap] = replace(parts[cap], matrix=ref.matrix, xyz=at(20, -56, 20))
        for j, q in enumerate(parts):
            if (
                q.part == "4073"
                and q.section == p.section
                and any(
                    np.allclose(q.xyz, at(20, y, 0), atol=0.01) for y in (0, -8, -16)
                )
            ):
                trial[j] = replace(q, color=ref.color)
        break
    return trial


def candidate(workshop, source, dest):
    if not (source / "parts.json").is_file() or not (source / "build.py").is_file():
        return
    stock = json.loads((source / "parts.json").read_text())
    if not {"11477", "98138"} <= stock["counts"].keys():
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    graph = nx.Graph(stock["joints"])
    for i, p in enumerate(parts):
        if p.part in ("6141", "4073") and "eye" in p.section.lower():
            trial = stripe(parts, graph, i)
            if trial and verify(workshop, dest, trial, {"origin": i}):
                return dest
