"""Offer a shorter support and a one-stud slide under a hinged assembly."""

from collections import Counter
from dataclasses import replace

import networkx as nx
import numpy as np


def lower(parts, pairs):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(parts)))
    graph.add_edges_from(pairs)
    if not nx.is_connected(graph):
        return parts
    for i, cap in enumerate(parts):
        if cap.part != "3001" or not np.allclose(cap.matrix[:, 1], (0, 1, 0)):
            continue
        neighbors = set(graph[i])
        if Counter(parts[k].part for k in neighbors) != {"3003": 1, "3937": 2}:
            continue
        j = next(k for k in neighbors if parts[k].part == "3003")
        if graph.degree(j) != 2 or not np.allclose(parts[j].xyz - cap.xyz, (0, 24, 0)):
            continue
        bases = neighbors - {j}
        nodes = list(nx.connected_components(nx.restricted_view(graph, [i, j], [])))
        if len(nodes) != 2:
            continue
        top = min(nodes, key=len)
        if not bases <= top or not 10 <= len(top) <= 300:
            continue
        hinged = {k for k in top if parts[k].part == "3938"}
        if len(hinged) != 2:
            continue
        direction = parts[min(hinged)].matrix[:, 2]
        if direction[1] >= 0 or not all(
            np.allclose(parts[k].matrix[:, 2], direction) for k in hinged
        ):
            continue
        # Slide the upper assembly along its inclined stud grid while keeping
        # both hinge halves paired. Replace six plates of height with two.
        trial = list(parts)
        for k in top:
            offset = np.array([0.0, 32.0, 0.0])
            if k not in bases | hinged:
                offset += 20 * direction
            trial[k] = replace(parts[k], xyz=parts[k].xyz + offset)
        trial[i] = replace(
            cap, part="3020", xyz=cap.xyz + [0, 32, 0], color=parts[j].color
        )
        trial[j] = replace(trial[i], part="3022", xyz=cap.xyz + [0, 40, 0])
        return trial
    return parts


def finishes(workshop, source, folder):
    """Offer the shorter support and a compatible water surface for photo review."""
    import json

    from .fit import verify
    from .stems import curve_columns
    from .water import rebuild
    from .workshop import instances

    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return []
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    options = []
    trial = lower(parts, pairs)
    if trial is not parts and verify(
        workshop,
        folder / "shorter",
        trial,
        {"source": source.name, "shortened": 4, "slide": 1},
    ):
        options.append(folder / "shorter")
        # The post edit preserves indices but may change contact pairs.
        pairs = json.loads((options[-1] / "parts.json").read_text())["joints"]
        parts = trial
    pool = rebuild(parts, pairs)
    if pool is not parts and verify(
        workshop,
        folder / "water",
        pool,
        {"source": options[-1].name if options else source.name, "ripples": True},
    ):
        options.append(folder / "water")
        parts = pool
    curved, meta = curve_columns(workshop, parts)
    if meta and verify(
        workshop,
        folder / "swept-post",
        curved,
        {"source": options[-1].name if options else source.name, **meta},
    ):
        options.append(folder / "swept-post")
    return options
