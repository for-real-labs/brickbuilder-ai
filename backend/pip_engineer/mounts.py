"""Move a side-mounted rigid section upward by rebuilding its supporting column."""

from dataclasses import replace

import networkx as nx
import numpy as np

from .surfaces import crossings


def columns(parts, pairs):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(parts)))
    graph.add_edges_from(pairs)
    if not nx.is_connected(graph):
        return
    for a, b in nx.bridges(graph.copy()):
        if parts[b].part == "87087":
            a, b = b, a
        mount = parts[a]
        if mount.part != "87087" or not np.allclose(mount.matrix[:, 1], [0, 1, 0]):
            continue
        if not np.allclose(parts[b].matrix[:, 1], mount.matrix[:, 2]):
            continue
        graph.remove_edge(a, b)
        group = nx.node_connected_component(graph, b)
        graph.add_edge(a, b)
        if not 12 <= len(group) <= min(350, len(parts) // 2):
            continue
        # A single exposed decorative one-stud cap can be transferred to the new top.
        for i, p in enumerate(parts):
            if p.part != "54200" or graph.degree(i) != 1 or i in group:
                continue
            if not np.allclose(p.matrix[:, 1], [0, 1, 0]):
                continue
            if not np.allclose(p.xyz[[0, 2]], mount.xyz[[0, 2]], atol=0.001):
                continue
            delta = (mount.xyz[1] - p.xyz[1]) / 8
            if 0 <= delta <= 9 and abs(delta - round(delta)) < 0.001:
                yield a, group, i, round(delta)
                break


def elevate(parts, anchor, group, cap, rise):
    """Keep the existing support and its cap. Insert a new stud facing the original direction."""
    moved = list(parts)
    source = parts[anchor]
    origin = parts[cap].xyz
    top = origin + [0, -8 * rise, 0]
    shift = top - source.xyz
    moved[anchor] = replace(source, part="3005")
    moved[cap] = replace(parts[cap], xyz=top)
    for i in group:
        moved[i] = replace(parts[i], xyz=parts[i].xyz + shift)
    level = 0
    while level < rise - 3:
        full = rise - 3 - level >= 3
        level += 3 if full else 1
        moved.append(
            replace(
                source, part="3005" if full else "3024", xyz=origin + [0, -8 * level, 0]
            )
        )
    moved.append(replace(source, xyz=top))
    return moved


def raise_sections(parts, pairs, score, deadline):
    from time import monotonic

    best = parts
    value = score(best)
    changes = []
    for anchor, group, cap, gap in columns(parts, pairs):
        options = []
        for rise in range(3, 14 - gap):
            if monotonic() >= deadline:
                return best, changes
            candidate = elevate(best, anchor, group, cap, rise)
            error = score(candidate) + 0.0001 * (rise + gap)
            if error < value - 0.001:
                options.append((error, rise, candidate))
        for _, rise, candidate in sorted(options):
            touched = group | {anchor, cap} | set(range(len(best), len(candidate)))
            if next(crossings(candidate, touched), None) is None:
                best, value = candidate, score(candidate)
                changes.append((anchor, cap, rise))
                break
    return best, changes
