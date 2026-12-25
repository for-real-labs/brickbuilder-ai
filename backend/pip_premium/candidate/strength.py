"""Check single-stud load paths independent of instruction grouping."""

from dataclasses import dataclass

import numpy as np

from ..assembly.fit import contacts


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
