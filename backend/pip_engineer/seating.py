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
        # An asymmetric leaf or flag can overhang its socket. Offer the
        # underside of its sole top stud before trying bounding-box corners.
        if len(shape.studs) == 1 and shape.studs[0][4] < -0.999:
            x, _, z = shape.studs[0][:3]
            if abs(x - shape.lo[0] - 10) > 0.01 or abs(z - shape.lo[2] - 10) > 0.01:
                yield i, False, m @ (x, shape.hi[1], z) + p.position, -m[:, 1]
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


def overhangs(build, groups, entries, shapes):
    """Try centering loose, asymmetric single-stud caps as one batch."""
    if any(len(group) != 1 for group in groups[1:]):
        return
    proposed = list(build.placements)
    fixed = [entry for entry in entries if entry[1] and entry[0] in groups[0]]
    for group in groups[1:]:
        i = next(iter(group))
        p = proposed[i]
        shape = shapes.get(p.part)
        if len(shape.studs) != 1 or shape.studs[0][4] > -0.999:
            return
        x, _, z = shape.studs[0][:3]
        if abs(x - shape.lo[0] - 10) < 0.01 and abs(z - shape.lo[2] - 10) < 0.01:
            return
        mat = np.reshape(p.matrix, (3, 3))
        socket = p.position + mat @ (x, shape.hi[1], z)
        offsets = []
        for j, _, point, axis in fixed:
            if proposed[j].module != p.module or axis @ mat[:, 1] > -0.999:
                continue
            delta = point - socket
            if abs(delta @ axis) < 0.01 and delta @ delta <= 15**2:
                offsets.append(delta)
        if len(offsets) != 1:
            return
        proposed[i] = replace(p, position=tuple(p.position + offsets[0]))
    return replace(build, placements=proposed)


def snap(bench, build, report, deadline):
    groups = components(len(build.placements), report.upload_pairs)
    if len(groups) < 2 or len(groups) > 12 or report.overlap_pairs:
        return None
    entries = list(islice(seats(build.placements, bench.shapes), 50001))
    if len(entries) > 50000:
        return None
    aligned = overhangs(build, groups, entries, bench.shapes)
    if aligned and monotonic() < deadline:
        checked = bench.checker.check(aligned, instruction_upload=True)
        if checked.ok and checked.plan:
            return aligned, checked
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
