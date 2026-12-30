"""Match nearby stud seats without changing the shape of an isolated subassembly."""

from dataclasses import replace
from itertools import islice
from time import monotonic

import networkx as nx
import numpy as np


def components(count, pairs):
    graph = nx.Graph()
    graph.add_nodes_from(range(count))
    graph.add_edges_from(pairs)
    return sorted(nx.connected_components(graph), key=len, reverse=True)


def seats(parts, shapes):
    """Propose underside grid positions. The checker decides if a socket actually exists."""
    for i, p in enumerate(parts):
        m = np.reshape(p.matrix, (3, 3))
        shape = shapes.get(p.part)
        for s in shape.studs:
            yield i, True, m @ s[:3] + p.position, m @ s[3:6]
        if shape.width > 32 or shape.depth > 32:
            continue
        for x in range(round(shape.width)):
            for z in range(round(shape.depth)):
                corner = (
                    shape.lo[0] + 10 + 20 * x,
                    shape.hi[1],
                    shape.lo[2] + 10 + 20 * z,
                )
                yield i, False, m @ corner + p.position, -m[:, 1]


def offsets(entries, group, fixed, deadline):
    stationary = [entry for entry in entries if entry[0] in fixed]
    if not stationary:
        return []
    points = np.array([s[2] for s in stationary])
    axes = np.array([s[3] for s in stationary])
    kinds = np.array([s[1] for s in stationary])
    proposals = set()
    for i, stud, position, axis in entries:
        if i not in group:
            continue
        if monotonic() >= deadline:
            break
        delta = points - position
        mask = (
            (kinds != stud)
            & ((axes @ axis) > 0.9999)
            & (np.sum(delta**2, axis=1) <= 24**2)
        )
        proposals.update(map(tuple, delta[mask].round(4)))
    proposals.discard((0, 0, 0))
    return sorted(proposals, key=lambda d: (sum(x * x for x in d), d))


def snap(bench, build, report, deadline):
    groups = components(len(build.placements), report.upload_pairs)
    if len(groups) < 2 or len(groups) > 12 or report.overlap_pairs:
        return None
    entries = list(islice(seats(build.placements, bench.shapes), 50001))
    if len(entries) > 50000:
        return None
    fixed = groups[0].copy()
    for group in groups[1:]:
        if len(group) > 60 or monotonic() >= deadline:
            return None
        for delta in offsets(entries, group, fixed, deadline)[:8]:
            if monotonic() >= deadline:
                return None
            trial = list(build.placements)
            for i in group:
                trial[i] = replace(
                    trial[i],
                    position=tuple(
                        float(v) for v in trial[i].position + np.asarray(delta)
                    ),
                )
            candidate = replace(build, placements=trial)
            checked = bench.checker.check(candidate, instruction_upload=True)
            if checked.ok and checked.plan:
                return candidate, checked
            if checked.overlap_pairs:
                continue
            connected = components(len(trial), checked.upload_pairs)
            if any(fixed | group <= cluster for cluster in connected):
                build = candidate
                fixed.update(group)
                entries = list(seats(trial, bench.shapes))
                break
    return None
