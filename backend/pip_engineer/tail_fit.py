"""Fan out a pair of parallel tail slopes on their existing forward-facing studs."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fit import verify
from .frames import frame
from .surfaces import crossings
from .workshop import instances


def panels(p, side, angle):
    # Center each pivot between two studs to close the gap at the root.
    base = p.xyz + [0, 20, 24]
    yield replace(p, part="15573", xyz=base - [0, 0, 8])
    for h in (16, 24):
        yield replace(p, part="4073", xyz=base - [0, 0, h])
    axis = np.array(frame(roll=-side * angle, pitch=90)[1])
    for pid, y, z in (
        ("3795", 8, -10),
        ("30363", 32, 0),
        ("15068", 8, 30),
        ("3069b", 40, 0),
    ):
        yield replace(
            p,
            part=pid,
            matrix=axis @ frame(yaw=90)[1] if pid == "3795" else axis,
            xyz=base - [0, 0, 24] + axis @ [side * 10, -y, z],
        )


def fit(parts, graph):
    tips = sorted(
        [
            i
            for i, p in enumerate(parts)
            if p.part == "30363"
            and "tail" in p.section.lower()
            and graph.degree(i) == 1
        ],
        key=lambda i: parts[i].xyz[0],
    )
    if len(tips) != 2 or len(nx.node_boundary(graph, tips)) != 1:
        return
    left, right = (parts[i] for i in tips)
    if not np.allclose(right.xyz - left.xyz, [40, 0, 0]) or any(
        not np.allclose(p.matrix, frame(pitch=90)[1]) for p in (left, right)
    ):
        return
    parent = next(iter(graph[tips[0]]))
    if parts[parent].part != "3020":
        return
    indices = [i for i in range(len(parts)) if i not in tips]
    fixed = [parts[i] for i in indices]
    for angle in (7, 10, 14):
        items = list(panels(left, -1, angle)) + list(panels(right, 1, angle))
        if next(crossings(items), None):
            continue
        removed = {
            indices[i - len(items)]
            for i, _ in crossings(items + fixed, set(range(len(items))))
        }
        remaining = nx.restricted_view(graph, removed | set(tips), [])
        if not remaining:
            continue
        connected = max(nx.connected_components(remaining), key=len)
        removed = set(indices) - connected
        if len(removed) > 30 or any(
            "water" not in parts[i].section.lower() or parts[i].color != 47
            for i in removed
        ):
            continue
        return [
            replace(parts[i], color=left.color) if i == parent else parts[i]
            for i in sorted(connected)
        ] + items, {
            "spread": angle,
            "trimmed": len(removed),
        }


def candidate(workshop, source, dest):
    if not (source / "parts.json").is_file() or not (source / "build.py").is_file():
        return
    stock = json.loads((source / "parts.json").read_text())
    if stock["counts"].get("30363", 0) < 2:
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    trial = fit(instances(result.build), nx.Graph(stock["joints"]))
    if trial and verify(workshop, dest, *trial):
        return dest
