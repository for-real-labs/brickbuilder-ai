"""Check single-stud load paths independent of instruction grouping."""

import json
from dataclasses import dataclass

import numpy as np

from .. import grid
from ..assembly.fit import contacts
from ..assembly.order import components
from ..geometry import expand
from .studies import open_ports


@dataclass(frozen=True)
class WeakJoint:
    edge: tuple[int, int]
    size: int
    stud: tuple[float, float, float]

    def describe(self, parts):
        x, y, z = self.stud
        first, second = (parts[i].name for i in self.edge)
        return (
            f"{self.size} pieces on one stud joining {first} to {second} at "
            f"grid x={x / 20 - 0.5:g},z={z / 20 - 0.5:g},h={-y / 8:g}. "
            "Bridge this seam with a second spaced anchor."
        )


def _cuts(links):
    """DFS bridges in a connected model, with contiguous subtree ranges.

    A stack avoids the recursion limit on long chains. The returned order
    is complete by the time the caller starts measuring branches.
    """
    order = [0]
    entered = {0: 0}
    low = [0] * len(links)
    stack = [(0, None, iter(links[0]))]
    cuts = []
    while stack:
        i, parent, neighbors = stack[-1]
        j = next(neighbors, None)
        if j is None:
            stack.pop()
            if parent is not None:
                if low[i] > entered[parent]:
                    cuts.append(((min(i, parent), max(i, parent)), entered[i], len(order)))
                low[parent] = min(low[parent], low[i])
        elif j not in entered:
            low[j] = entered[j] = len(order)
            order.append(j)
            stack.append((j, i, iter(links[j])))
        elif j != parent:
            low[i] = min(low[i], entered[j])
    if len(order) != len(links):
        raise ValueError("Check the disconnected model before analysing loads.")
    return order, cuts


def weak_joints(parts, links, sites):
    """Use the smaller side of each cut. Counts and centroids are conservative proxies."""
    if len(parts) < 16:
        return []
    order, cuts = _cuts(links)
    sums = np.zeros((len(order) + 1, 3))
    np.cumsum([parts[i].xyz for i in order], axis=0, out=sums[1:])
    weak = []
    for edge, start, end in cuts:
        studs = sites.get(edge, ())
        if len(studs) != 1:
            continue
        stud = next(iter(studs))
        count = end - start
        total = sums[end] - sums[start]
        if 2 * count > len(parts):
            count = len(parts) - count
            total = sums[-1] - total
        if count >= 20 or (count >= 8 and np.linalg.norm((total / count - stud)[[0, 2]]) > 80):
            weak.append(WeakJoint(edge, count, stud))
    return sorted(weak, key=lambda joint: -joint.size)


def inspect(studio, parts):
    if len(parts) < 16:
        return []
    sites = {}
    links = contacts(parts, studio.profiles, sites)
    return weak_joints(parts, links, sites)


def require_braces(studio, parts):
    weak = inspect(studio, parts)
    if weak:
        raise ValueError(" ".join(joint.describe(parts) for joint in weak[:3]))


def _rectangles(parts):
    """Map stud cells back to ordinary upright, grid-aligned bricks and plates."""
    sizes = {
        f"{pid}.dat": (*size, height)
        for table, height in ((grid.P, 1), (grid.B, 3))
        for size, pid in table.items()
    }
    cells = {}
    for i, part in enumerate(parts):
        # The guest can only repack the root. A child's local paint belongs to its definition.
        if part.section and part.section != "main.ldr":
            continue
        size = sizes.get(part.name)
        if size is None or not np.allclose(part.rotation[:, 1], (0, 1, 0)):
            continue
        width, depth, height = size
        if abs(part.rotation[0, 2]) > 0.99999:
            width, depth = depth, width
        elif abs(part.rotation[0, 0]) < 0.99999:
            continue
        x, y, z = part.xyz
        origin = x / 20 - width / 2, z / 20 - depth / 2, -y / 8 - height
        a, b, c = map(round, origin)
        if not np.allclose(origin, (a, b, c), rtol=0, atol=1e-5):
            continue
        for u in range(a, a + width):
            for v in range(b, b + depth):
                for h in range(c, c + height):
                    cells[u, v, h] = i
    return cells


def ledges(studio, groups):
    """Reach an unused vertical connector by extending an adjacent course one stud.

    Keep the branch in place. Only the main body may donate plate material.
    The guest still needs to protect deliberate openings and find real stock.
    """
    parts = [p for p in groups["main.ldr"] if p.name not in groups]
    clusters = components(contacts(parts, studio.profiles))
    if not 2 <= len(clusters) <= 24 or sum(map(len, clusters[1:])) > 180:
        return ()
    owner = {i: n for n, cluster in enumerate(clusters) for i in cluster}
    colors = [{parts[i].color for i in cluster} for cluster in clusters]
    cells = _rectangles(parts)
    available = json.loads(studio.ws.read("refs/stock.json")).get("3023b", ())
    offers = [set() for _ in clusters]
    for i, kind, _, (x, y, z), axis in open_ports(studio, parts):
        cluster = owner[i]
        if not cluster or (kind, axis) not in (("stud", (0, -1, 0)), ("socket", (0, 1, 0))):
            continue
        pos = x / 20 - 0.5, z / 20 - 0.5, -y / 8
        u, v, h = map(round, pos)
        if not np.allclose(pos, (u, v, h), rtol=0, atol=1e-5):
            continue
        under = kind == "socket"
        level = h - int(under)
        edge = u, v, level
        if edge in cells:
            continue
        for a, b in ((u + 1, v), (u - 1, v), (u, v + 1), (u, v - 1)):
            source = a, b, level
            j = cells.get(source)
            if j is None or owner[j] or parts[j].color not in available:
                continue
            # Prefer a step against a wall to a long unsupported projection.
            inward = (a, b, level + (1 if under else -1)) in cells
            score = inward, parts[j].color in colors[cluster], under
            offers[cluster].add((score, source, edge))
    if not all(offers[1:]):
        return ()
    # Reserve the most constrained seats first. Send only small numeric tuples.
    plans = []
    for k in sorted(range(1, len(clusters)), key=lambda n: len(offers[n])):
        required = 2 if len(clusters[k]) >= 8 else 1
        plan = tuple((source, edge) for _, source, edge in sorted(offers[k], reverse=True)[:12])
        if len({edge[:2] for _, edge in plan}) < required:
            return ()
        plans.append((required, plan))
    return tuple(plans)


def bond_plans(studio, parts, weak):
    """Suggest cross-bonds through the actual loaded cuts, inside existing material.

    A pair must be packed as one piece. A single new bond can bypass a chain
    of weak joints. Prefer adjacent material a few studs away from the pivot.
    """
    order, cuts = _cuts(contacts(parts, studio.profiles))
    mask = [0] * len(parts)
    targets = {joint.edge: i for i, joint in enumerate(weak[:8])}
    for edge, start, end in cuts:
        if edge in targets:
            for node in order[start:end]:
                mask[node] |= 1 << targets[edge]
    cells = _rectangles(parts)
    candidates = []
    for (x, z, h), i in cells.items():
        for other in ((x + 1, z, h), (x, z + 1, h)):
            j = cells.get(other)
            if j is None or parts[i].color != parts[j].color:
                continue
            spans = mask[i] ^ mask[j]
            if not spans:
                continue
            distances = []
            for k in range(len(targets)):
                if spans & (1 << k):
                    a, b, c = weak[k].stud
                    distances.append(
                        (x + 0.5 - a / 20) ** 2 + (z + 0.5 - c / 20) ** 2 + ((h + 0.5 + b / 8) / 2.5) ** 2
                    )
            score = (spans.bit_count(), min(min(distances), 16), -max(distances))
            candidates.append((score, spans, (x, z, h), other))
    candidates.sort(reverse=True)
    first = None
    for reverse in (False, True):
        covered, bonds = 0, {}
        for _, spans, here, other in reversed(candidates) if reverse else candidates:
            if not spans & ~covered or here in bonds or other in bonds:
                continue
            bonds[here] = other
            bonds[other] = here
            covered |= spans
        if not bonds:
            return
        if not reverse or bonds != first:
            yield bonds
        first = bonds


def reweave(studio, parts, weak, repack):
    """Retain earlier cross-bonds when a changed seam exposes a new load path.

    A partial solution is only a search state. Pass the resulting proposal
    through the full validator, including the independent strength check.
    """
    for first in bond_plans(studio, parts, weak):
        bonds = dict(first)
        for _ in range(3):
            try:
                groups = repack(bonds)
                # Include every installed copy in the load estimate, even if
                # the bond itself may only change material in the loose core.
                packed = groups["main.ldr"] if len(groups) == 1 else expand(groups, "main.ldr")
            except (KeyError, ValueError):
                break
            if len(packed) > 3000:
                break
            if any(p.name not in studio.lib.titles for p in packed):
                break
            try:
                remaining = inspect(studio, packed)
            except ValueError:
                # A disconnected packing may be recoverable by the ordinary
                # seam and alignment pass, which rechecks all its placements.
                yield groups
                break
            if not remaining:
                yield groups
                break
            plan = next(
                (
                    candidate
                    for candidate in bond_plans(studio, packed, remaining)
                    if all(a not in bonds or bonds[a] == b for a, b in candidate.items())
                    and candidate.keys() - bonds.keys()
                ),
                None,
            )
            if not plan:
                break
            bonds.update(plan)
