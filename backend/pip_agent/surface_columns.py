"""Clip each LDraw face to a column before bounding its possible interior."""

import numpy as np
from numba import njit

# LDraw rounds transformed curve primitives. One thousandth of an LDU is 0.0004 mm.
FACE_PRECISION = 0.001


@njit(cache=True)
def _clip(vertices, size, dest, axis, bound, sign):
    """One half-plane of Sutherland–Hodgman clipping, keeping the third coordinate."""
    count = 0
    previous = vertices[size - 1]
    old = sign * (previous[axis] - bound)
    for i in range(size):
        point = vertices[i]
        new = sign * (point[axis] - bound)
        if (old > 0 and new < 0) or (old < 0 and new > 0):
            fraction = old / (old - new)
            for j in range(3):
                dest[count, j] = previous[j] + fraction * (point[j] - previous[j])
            count += 1
        if new >= 0:
            dest[count] = point
            count += 1
        previous, old = point, new
    return count


@njit(cache=True)
def clipped_columns(triangles, x, y):
    near = np.full((len(x) - 1, len(y) - 1), np.inf)
    far = np.full_like(near, -np.inf)
    work = np.empty((9, 3))
    strip = np.empty_like(work)
    clipped = np.empty_like(work)
    for triangle in triangles:
        normal_z = (triangle[1, 0] - triangle[0, 0]) * (triangle[2, 1] - triangle[0, 1]) - (
            triangle[2, 0] - triangle[0, 0]
        ) * (triangle[1, 1] - triangle[0, 1])
        if normal_z == 0:  # edge-on faces bound no open column
            continue
        start = max(0, np.searchsorted(x, triangle[:, 0].min(), side="right") - 1)
        stop = min(len(x) - 1, np.searchsorted(x, triangle[:, 0].max()))
        for i in range(start, stop):
            n = _clip(triangle, 3, work, 0, x[i], 1)
            if n < 3:
                continue
            n = _clip(work, n, strip, 0, x[i + 1], -1)
            if n < 3:
                continue
            first = max(0, np.searchsorted(y, strip[:n, 1].min(), side="right") - 1)
            last = min(len(y) - 1, np.searchsorted(y, strip[:n, 1].max()))
            for j in range(first, last):
                m = _clip(strip, n, work, 1, y[j], 1)
                if m < 3:
                    continue
                m = _clip(work, m, clipped, 1, y[j + 1], -1)
                if m >= 3:
                    near[i, j] = min(near[i, j], clipped[:m, 2].min())
                    far[i, j] = max(far[i, j], clipped[:m, 2].max())
    return near, far


@njit(cache=True)
def depth_interval(first, second, second_normal, edge_play=0.0):
    """Range of first minus second depth over their common projected interior."""
    polygon = np.empty((9, 3))
    dest = np.empty_like(polygon)
    polygon[:3] = first
    n = 3
    sign = 1 if second_normal[2] > 0 else -1
    for i in range(3):
        a, b = second[i], second[(i + 1) % 3]
        dx, dy = b[0] - a[0], b[1] - a[1]
        prev = polygon[n - 1]
        old = sign * (dx * (prev[1] - a[1]) - dy * (prev[0] - a[0]))
        count = 0
        for j in range(n):
            point = polygon[j]
            new = sign * (dx * (point[1] - a[1]) - dy * (point[0] - a[0]))
            if old * new < 0:
                f = old / (old - new)
                for k in range(3):
                    dest[count, k] = prev[k] + f * (point[k] - prev[k])
                count += 1
            if new >= 0:
                dest[count] = point
                count += 1
            prev, old = point, new
        if count < 3:
            return np.inf, -np.inf
        polygon, dest = dest, polygon
        n = count
    # Contact on an edge or point alone cannot obstruct a volume.
    origin = polygon[0]
    area = 0.0
    for i in range(1, n - 1):
        area += (polygon[i, 0] - origin[0]) * (polygon[i + 1, 1] - origin[1]) - (polygon[i, 1] - origin[1]) * (
            polygon[i + 1, 0] - origin[0]
        )
    if abs(area) <= 1e-10:
        return np.inf, -np.inf
    if edge_play > 0:
        # Near-tangent faceted surfaces can share a hairline strip. Measure its
        # width perpendicular to every polygon edge, independently of area.
        for i in range(n):
            dx = polygon[i, 0] - polygon[i-1, 0]
            dy = polygon[i, 1] - polygon[i-1, 1]
            length = np.hypot(dx, dy)
            if length > 1e-9:
                width = 0.0
                for j in range(n):
                    width = max(width, abs(dx*(polygon[j,1]-polygon[i,1])-dy*(polygon[j,0]-polygon[i,0])))
                if width <= edge_play * length:
                    return np.inf, -np.inf
    low, high = np.inf, -np.inf
    for i in range(n):
        gap = np.dot(polygon[i] - second[0], second_normal) / second_normal[2]
        low, high = min(low, gap), max(high, gap)
    return low, high


@njit(cache=True)
def _ordered(a, a_lo, a_hi, b, b_lo, b_hi, normals):
    evidence = 0
    # A budget overrun leaves the pair unresolved. In particular, two highly
    # tessellated decorations cannot consume an unbounded narrow-phase review.
    if len(a) * len(b) > 24_000_000:
        return False
    for i, first in enumerate(a):
        for j, second in enumerate(b):
            if (
                a_hi[i, 0] <= b_lo[j, 0]
                or b_hi[j, 0] <= a_lo[i, 0]
                or a_hi[i, 1] <= b_lo[j, 1]
                or b_hi[j, 1] <= a_lo[i, 1]
            ):
                continue
            if evidence == 1 and a_lo[i, 2] >= b_hi[j, 2]:
                continue
            if evidence == 2 and a_hi[i, 2] <= b_lo[j, 2]:
                continue
            low, high = depth_interval(first, second, normals[j])
            if high > FACE_PRECISION:
                evidence |= 1
            if low < -FACE_PRECISION:
                evidence |= 2
            if evidence == 3:
                return False
    return True


def ordered_surfaces(a, b):
    """If either surface is in front on every shared ray, their interiors are disjoint."""
    normals = np.cross(b[:, 1] - b[:, 0], b[:, 2] - b[:, 0])
    a = a[np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0])[:, 2] != 0]
    keep = normals[:, 2] != 0
    b, normals = b[keep], normals[keep]
    if not len(a) or not len(b):
        return False
    return _ordered(a, a.min(axis=1), a.max(axis=1), b, b.min(axis=1), b.max(axis=1), normals)
