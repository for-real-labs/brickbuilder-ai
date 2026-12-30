"""Explore tilted supports under projecting assemblies separated by a narrow plate stack."""

from collections import Counter, defaultdict
from dataclasses import replace
from time import monotonic

import networkx as nx
import numpy as np

from .frames import frame
from .sheet import PLATES
from .surfaces import crossings
from .workshop import instances


def footprint(parts, indices):
    widths = {name: n for n, name in PLATES.items()}
    result = set()
    for i in indices:
        p = parts[i]
        n = widths.get(p.part)
        if not n or not np.allclose(p.matrix[:, 1], (0, 1, 0)):
            return set()
        for k in range(n):
            x, _, z = p.xyz + (k - (n - 1) / 2) * 20 * p.matrix[:, 0]
            result.add((round(float(x / 20), 3), round(float(z / 20), 3)))
    return result


def collars(parts, pairs):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(parts)))
    graph.add_edges_from(pairs)
    if not nx.is_connected(graph):
        return
    sections = defaultdict(set)
    for i, p in enumerate(parts):
        sections[p.section].add(i)
    for stack in sections.values():
        if not 4 <= len(stack) <= 100 or not footprint(parts, stack):
            continue
        layers = defaultdict(set)
        for i in stack:
            layers[round(-parts[i].xyz[1] / 8, 3)].add(i)
        floor = min(layers) - 1
        ceiling = max(layers)
        if not 4 <= ceiling - floor <= 10 or len(layers) != ceiling - floor:
            continue
        # Retain a complete course as a lintel joining the upper subassemblies.
        stack = stack - layers[ceiling] - layers[ceiling - 1] - layers[ceiling - 2]
        ceiling -= 3
        nodes = list(nx.connected_components(nx.restricted_view(graph, stack, [])))
        if len(nodes) != 2:
            continue
        top, base = sorted(nodes, key=len)
        if not 10 <= len(top) <= 300:
            continue
        neighbors = set(nx.node_boundary(graph, stack))
        if not (neighbors & top and neighbors & base):
            continue
        if any(parts[i].xyz[1] > -ceiling * 8 + 0.01 for i in neighbors & top):
            continue
        if any(parts[i].xyz[1] < -floor * 8 - 0.01 for i in neighbors & base):
            continue
        below = footprint(parts, layers[floor + 1])
        above = footprint(parts, layers[ceiling])

        def runs(studs):
            return [
                (x, z + 1.5)
                for x, z in sorted(studs)
                if all((x, z + k) in studs for k in range(1, 4))
            ]

        anchors = runs(below & above)
        if anchors:
            yield stack, top, floor, ceiling, anchors


def supports(workshop):
    # Build in the restricted worker so the fit uses the same physical hinge pair as Claude.
    result = workshop.runner.run("bank(0,0,0,21,0)\nbank(0,0,0,-21,0)")
    if result.error or not result.build:
        return {}
    items = instances(result.build)
    return {21: items[:4], -21: items[4:]}


def tilted(parts, stack, top, floor, ceiling, anchor, angle, spacer, hinges, slide=0):
    x, z = anchor
    base = np.array([20 * x, -8 * floor, 20 * z])
    direction = -90 if angle > 0 else 90
    first = frame(yaw=direction)
    joint = frame(y=1.75, pitch=-abs(angle), parent=first)
    offset, basis = frame(y=1.25, yaw=-direction, parent=joint)
    old = np.array([20 * (x - slide), -8 * ceiling, 20 * z])
    new = base + [0, -8 * spacer, 0] + offset
    rotation = np.array(basis)
    shifted = list(parts)
    for i in top:
        p = parts[i]
        shifted[i] = replace(
            p, xyz=new + rotation @ (p.xyz - old), matrix=rotation @ p.matrix
        )
    label = parts[min(stack)].section
    color = Counter(parts[i].color for i in stack).most_common(1)[0][0]
    mount = [
        replace(p, xyz=p.xyz + base + [0, -8 * spacer, 0], section=label)
        for p in hinges
    ]
    # Widen the pedestal on the rising side if both rows have support.
    direction = 1 if angle > 0 else -1
    lowest = {i for i in stack if abs(-parts[i].xyz[1] / 8 - floor - 1) < 0.001}
    studs = footprint(parts, lowest)
    # Clad the gap with actual supported rows, stopping short of the hinge.
    for dx in range(-2, 5):
        col = x + direction * dx
        if not all((col, z + dz) in studs for dz in (-1.5, -0.5, 0.5, 1.5)):
            continue
        count = max(0, spacer + min(dx, 0))
        if dx > 0:
            count += min(2, dx)
        for i in range(count):
            mount.append(
                replace(
                    hinges[0],
                    part="3710",
                    color=color,
                    section=label,
                    xyz=base + [20 * dx * direction, -8 * (i + 1), 0],
                    matrix=np.array(frame(yaw=90)[1]),
                )
            )
    return [p for i, p in enumerate(shifted) if i not in stack] + mount


def compensate(parts, pairs, top, angle):
    """Counter-rotate long projections where an independent round stud permits it."""
    from .fit import turn

    graph = nx.Graph()
    graph.add_edges_from(pairs)
    for a, b in nx.bridges(graph.copy()):
        if a not in top or b not in top:
            continue
        if parts[b].part == "4073":
            a, b = b, a
        if parts[a].part != "4073" or parts[b].part == "4073":
            continue
        if abs(parts[a].matrix[2, 1]) < 0.999:
            continue
        graph.remove_edge(a, b)
        branch = nx.node_connected_component(graph, b)
        graph.add_edge(a, b)
        if (
            branch <= top
            and len(branch) <= 18
            and any(
                p in {"61406p05", "3710", "3666", "3460"}
                for p in (parts[i].part for i in branch)
            )
        ):
            parts = turn(parts, a, branch, angle * parts[a].matrix[2, 1])
    return parts


def candidates(workshop, parts, pairs, score):
    """Give the visual reviewer two mechanically testable tilt directions."""
    eligible = next(collars(parts, pairs), None)
    if not eligible:
        return
    stack, top, floor, ceiling, anchors = eligible
    deadline = monotonic() + 24
    for angle, hinges in supports(workshop).items():
        shifted = compensate(parts, pairs, top, angle)
        options = []
        search_until = deadline - 5
        # The hinge may engage a different row on the upper pad. Search only
        # offsets with a complete four-stud run on both sides of the joint.
        for anchor in anchors[:10]:
            for slide in (0, 1, -1, 2, -2):
                if (anchor[0] - slide, anchor[1]) not in anchors:
                    continue
                for spacer in range(5):
                    if monotonic() >= search_until:
                        break
                    trial = tilted(
                        shifted,
                        stack,
                        top,
                        floor,
                        ceiling,
                        anchor,
                        angle,
                        spacer,
                        hinges,
                        slide,
                    )
                    options.append((score(trial), anchor, spacer, slide))
                if monotonic() >= search_until:
                    break
        lower = {id(p) for i, p in enumerate(parts) if i not in top | stack}
        for error, anchor, spacer, slide in sorted(
            options, key=lambda row: row[0] + 0.001 * row[2]
        ):
            if monotonic() >= deadline:
                return
            trial = tilted(
                shifted,
                stack,
                top,
                floor,
                ceiling,
                anchor,
                angle,
                spacer,
                hinges,
                slide,
            )
            touched = {j for j, p in enumerate(trial) if id(p) not in lower}
            if next(crossings(trial, touched), None) is None:
                yield (
                    trial,
                    {
                        "anchor": anchor,
                        "slide": slide,
                        "angle": angle,
                        "spacer": spacer,
                        "error": error,
                    },
                )
                deadline = monotonic() + 24
                break
