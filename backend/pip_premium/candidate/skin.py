"""Fit continuous, striped surfaces to a section drawn in studs and plates.

This runs in the isolated designer. The host verifies the resulting geometry,
including all supports, independently of the approximation used for appearance.
"""

import json
from itertools import pairwise
from math import ceil

if __package__:
    from .laminate import Courses, inventory
    from .panels import plaque
    from .shapes import SHAPES


# Upper silhouette sampled from the unrotated LDraw mesh every half stud
# in LDU, referenced to the lowest mating plane. A row may have several
# equal-profile widths. Each underside offset is in plates from that plane.
# 42022 and 44126 have a pair of studded rows. Include the finish tile in
# their fitted silhouette. A straight 28192 has a raised rear socket.
RISING = (
    ((4, 8.6, 13, 16.2, 19.2, 21, 22.8, 23.4, 24), (("61678", 1, (0, 0, 1, 2)),)),
    ((4, 10.6, 15.5, 19.2, 21.8, 23.3, 24), (("24309", 2, (0, 0, 1)), ("50950", 1, (0, 0, 1)))),
    ((4, 9.7, 13.3, 15.3, 16), (("88930", 4, (0, 0)), ("15068", 2, (0, 1)), ("11477", 1, (0, 1)))),
)
BOWS = (
    *RISING,
    ((4, 9.7, 13.3, 15.3, 16, 15.3, 13.3, 9.7, 4), (("93273", 1, (0, 1, 1, 0)),)),
    ((4, 8, 12, 15, 18, 20, 22, 23, 32, 32, 32, 32, 32), (("44126", 2, (0,) * 6), ("42022", 1, (0,) * 6))),
    ((4, 14, 24, 24, 24), (("28192", 1, (0, 2)),)),
    ((4, 10, 15.6), (("85984", 2, (0,)), ("54200", 1, (0,)))),
)
# Depth below a deck, measured on the exposed half-stud sections.
# Offsets are the steps DOWN from the upper mating plane to each stud.
# The last stud of 13547 sits above a recessed lower socket. The leading
# two studs of 42023 are recessed, so only count the four rear seats.
INVERTED = (
    ((4, 8, 12, 15, 18, 20, 22, 23, 24, 24, 24, 24, 24), (("42023", 1, (0,) * 6),)),
    ((4, 10.8, 15.8, 19.5, 22, 23.5, 24, 16, 16), (("13547", 1, (0, 0, 1, 1)),)),
    ((4, 9.6, 13.2, 15.2, 15.9), (("32803", 2, (0, 1)), ("24201", 1, (0, 1)))),
    ((3, 8.3, 13.5, 18.8, 24, 24, 24), (("3747b", 2, (0,) * 3),)),
    ((4, 14, 24, 24, 24), (("3660", 2, (0, 0)), ("3665a", 1, (0, 0)))),
    ((8,) * 5, (("11203", 2, (0, 0)),)),
    ((8,) * 7, (("35459", 1, (0, 0, 0)),)),
)
TILE_RUNS = (
    (1, ("3069b", "3070b")),
    (2, ("3068b", "3069b")),
    (3, (None, "63864")),
    (4, ("87079", "2431")),
    (6, (None, "6636")),
    (8, (None, "4162")),
)


def _stations(points):
    if (
        not isinstance(points, (list, tuple))
        or not 2 <= len(points) <= 32
        or any(not isinstance(row, (tuple, list)) or len(row) != 2 for row in points)
        or points[0][0] != 0
    ):
        raise ValueError("Start a skin at distance zero and give 2 to 32 stations.")
    samples = []
    for index, (x, h) in enumerate(points):
        if type(x) is not int or not 0 <= x <= 48 or type(h) not in (float, int) or not 0.5 <= h <= 32:
            raise ValueError("Use whole stud distances up to 48 and skin heights from 0.5 to 32 plates.")
        if index:
            start, low = points[index - 1]
            span = 2 * (x - start)
            if span <= 0:
                raise ValueError("Use increasing distances along the skin.")
            samples.extend(8 * (low + (h - low) * i / span) for i in range(span))
    return [*samples, 8 * points[-1][1]]


def _cover_width(colors, variants, stock, limits):
    """Use wide parts within a stripe. Keep every requested color boundary."""
    row = []
    used = {}
    i = 0
    while i < len(colors):
        color = colors[i]
        for pid, width, offsets in variants:
            if any(c != color for c in colors[i : i + width]) or i + width > len(colors):
                continue
            needed = [pid]
            if pid in ("42022", "44126"):
                needed.append("3069b" if width == 1 else "3068b")
            if any(color not in stock.get(p, ()) for p in needed):
                continue
            if limits is not None and any(
                used.get((p, color), 0) >= limits.get((p, color), 0) for p in needed
            ):
                continue
            row.append((pid, i, width, color, offsets))
            for p in needed:
                used[p, color] = used.get((p, color), 0) + 1
            i += width
            break
        else:
            return None
    return row, used


def _strips(colors, stock, limits, offset=0, *, under=False):
    flat = (
        ((8,) * (2 * n + 1), [(pid, 2 - i, (0,) * n) for i, pid in enumerate(ids) if pid])
        for n, ids in TILE_RUNS
    )
    for values, variants in INVERTED if under else (*BOWS, *flat):
        if choice := _cover_width(colors, variants, stock, limits):
            row, used = choice
            placed = [(pid, offset + i, w, c, shim) for pid, i, w, c, shim in row]
            yield values, False, placed, used
            if values[0] != values[-1]:
                yield values[::-1], True, placed, used


def _lift_over_seats(row, start, reverse, clearance):
    """Lowest offset for a run, given the stepped underside of each real part."""
    if not clearance:
        return 0
    floor = 0
    for _, offset, width, _, shims in row:
        for i in range(offset, offset + width):
            for j, shim in enumerate(shims[::-1] if reverse else shims, start):
                floor = max(floor, clearance.get((i, j), 0) - shim)
    return floor


def _open_lanes(width, length, ceiling, clearance):
    """Follow shoulders of an existing mount, keeping an unbroken central run."""
    if not clearance:
        return [(0, width)] * length
    windows = []
    for j in range(length):
        free = [i for i in range(width) if clearance.get((i, j), 0) < ceiling]
        if not free or free[-1] - free[0] + 1 != len(free):
            raise ValueError(f"A mount splits the skin at distance {j}. Move or split the run.")
        windows.append((free[0], free[-1] + 1))
    # Preserve at least one full-width row and a continuous lane through
    # every station. Never crop a stripe away or jump across a blocked row.
    if (0, width) not in windows or max(a for a, _ in windows) >= min(b for _, b in windows):
        raise ValueError("No continuous skin fits between these mounts. Narrow or move the run.")
    return windows


def fit_skin(colors, points, stock, limits=None, *, smooth=True, clearance=None, under=False):
    """Fit adjacent runs jointly. Retain the best path per end height and tangent."""
    if (
        not isinstance(colors, (tuple, list))
        or not 1 <= len(colors) <= 24
        or any(type(c) is not int for c in colors)
    ):
        raise ValueError("Give one to 24 integer skin colors, one per stud across the run.")
    target = _stations(points)
    length = len(target) // 2
    strips = {}
    paths = [{} for _ in range(length + 1)]
    paths[0][None, 0] = (0, [], {})
    stations = {2 * x for x, _ in points[1:-1]}
    ceiling = ceil(max(target) / 8)
    lanes = _open_lanes(len(colors), length, ceiling, clearance)
    for start, entries in enumerate(paths):
        if not entries:
            continue
        if start == length:
            break
        left, right = lanes[start]
        if (left, right) not in strips:
            strips[left, right] = list(_strips(colors[left:right], stock, limits, left, under=under))
        for values, reverse, row, used in strips[left, right]:
            stop = start + len(values) // 2
            if stop > length or any(lane != lanes[start] for lane in lanes[start + 1 : stop]):
                continue
            # Only vertical shifts near the best least-squares fit can win.
            delta = [goal - y for goal, y in zip(target[2 * start :], values)]
            center = round(sum(delta) / (8 * len(delta)))
            floor = _lift_over_seats(row, start, reverse, clearance)
            for lift in range(max(floor, center - 1), center + 2):
                if 8 * lift + max(values) > ceiling * 8:
                    continue
                # Reject unsupported pitches instead of flattening a steep
                # station into an unrelated profile. Limit drift to 1.5 plates.
                if any(abs(v - 8 * lift) > 12 for v in delta):
                    continue
                first, end = values[0] + 8 * lift, values[-1] + 8 * lift
                cost = sum((v - 8 * lift) ** 2 for v in delta) + 2 * len(row) / len(colors)
                # A broad tile can fit a shallow arch on average and completely
                # erase its crest. Give each drawn station two extra samples.
                cost += 2 * sum((v - 8 * lift) ** 2 for i, v in enumerate(delta, 2 * start) if i in stations)
                # Include the requested end planes at twice the usual weight.
                if start == 0:
                    cost += (first - target[0]) ** 2
                if stop == length:
                    cost += (end - target[-1]) ** 2
                # A short rise on an otherwise falling surface creates a
                # visible notch. Penalize reverse slopes even on shallow runs.
                if smooth:
                    for i, (a, b) in enumerate(pairwise(values), 2 * start):
                        if (b - a) * (target[i + 1] - target[i]) < 0:
                            cost += 3 * (b - a) ** 2
                tangent = values[1] - values[0]
                state = end, values[-1] - values[-2]
                for (last, slope), (prior, path, reserved) in entries.items():
                    seam = 0
                    if last is not None:
                        # An abrupt jump reads as a separate ledge. Never
                        # exceed one plate at an internal transition.
                        if abs(last - first) > 8:
                            continue
                        seam = (last - first) ** 2 + 0.25 * (tangent - slope) ** 2
                        if (first - last) * (target[2 * start + 1] - target[2 * start - 1]) < 0:
                            seam += 3 * (last - first) ** 2
                    score = prior + cost + (2 if smooth else 0.4) * seam
                    if state in paths[stop] and score >= paths[stop][state][0]:
                        continue
                    taken = {}
                    if limits is not None:
                        taken = reserved.copy()
                        for key, count in used.items():
                            taken[key] = taken.get(key, 0) + count
                        if any(taken[k] > limits.get(k, 0) for k in used):
                            continue
                    paths[stop][state] = score, [*path, (start, lift, reverse, row)], taken
    if not paths[-1]:
        raise ValueError(
            "No stocked skin fits these stripes. Try a gentler pitch, wider stripes or different colors."
        )
    return min(paths[-1].values(), key=lambda v: v[0])[1]


def _layout(body, colors, points, across, clearance=None, *, under=False):
    """Return local supports and panel details in the same frame as grid.q."""
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    limits = inventory(body.m)
    path = fit_skin(
        colors,
        points,
        stock,
        limits,
        smooth=body.profile != "closer contour",
        clearance=clearance,
        under=under,
    )
    supports, details = {}, []

    def corner(i, j):
        return (j, i) if across else (i, j)

    for start, lift, reverse, row in path:
        for pid, offset, width, color, shims in row:
            for i in range(offset, offset + width):
                for j, shim in enumerate(shims[::-1] if reverse else shims):
                    supports[corner(i, start + j)] = lift + shim
            yaw = 90 * across + 180 * reverse
            # The long axis on standard tiles is local X.
            if pid in ("3069b", "63864", "2431", "6636", "4162", "87079", "35459") and len(shims) > 1:
                yaw += 90
            details.append((pid, *corner(offset, start), color, yaw, lift))
            if pid in ("42022", "44126"):
                tile = "3069b" if width == 1 else "3068b"
                u, v = corner(offset, start + (0 if reverse else 4))
                details.append((tile, u, v, color, 90 * (width == 1 and not across), lift + 3))
    return supports, details, stock, limits


def _underside(body, x, z, h, colors, points, across, base):
    """Seat an inverted contour below a deck. Never fill an explicit opening."""
    supports, details, _, _ = _layout(body, colors, points, across, under=True)
    depth = ceil(max(v for _, v in points))
    for (i, j), gap in supports.items():
        u, v = x + i, z + j
        if (u, v, h) not in body.cells:
            raise ValueError(f"Paint the deck above the underside at {(u, v, h)}.")
        if any((u, v, k) in body.cells or (u, v, k) in body.protected for k in range(h - depth, h)):
            raise ValueError(f"Keep {depth} plates free under the deck at {(u, v, h)}.")
        if gap:
            tone = colors[j if across else i] if base is None else base
            body.box(u, v, h - gap, 1, 1, gap, tone)
            body.covered.add((u, v, h - 1))
        body.flat.add((u, v))
    for pid, i, j, color, yaw, drop in details:
        body.place(pid, x + i, z + j, h - drop - SHAPES[pid][2], color, yaw)


def skin(body, x, z, h, colors, points, axis, base, under=False):
    """Seat a strip on each painted column, including the recessed sockets."""
    if axis not in ("x", "z") or any(type(v) is not int for v in (x, z, h)):
        raise ValueError("Use an integer skin origin and axis x or z.")
    if base is not None and type(base) is not int:
        raise ValueError("Use a color number for the skin backing.")
    across = axis == "x"
    if type(under) is not bool:
        raise ValueError("Use under=True to fit below a deck.")
    if under:
        return _underside(body, x, z, h, colors, points, across, base)
    # Only features already assigned a physical seat contribute to the
    # lower envelope. Arbitrary cuts in a painted block are not obstacles.
    clearance = {}
    for (u, v), spans in body.seats.items():
        for low, high in spans:
            if low <= h < high:
                key = (v - z, u - x) if across else (u - x, v - z)
                clearance[key] = max(high - h, clearance.get(key, 0))
    supports, details, _, _ = _layout(body, colors, points, across, clearance)
    backing = max(colors, key=colors.count) if base is None else base
    # Explicit features have priority over the painted volumes. Preserve
    # surrounding columns and the full support course immediately below.
    height = ceil(max(v for _, v in points))
    for (i, j), n in supports.items():
        # Never refill an opening or a previously reserved mount with a
        # spacer. A course may bridge it if actual connections support it.
        start = max((k + 1 for k in range(n) if (x + i, z + j, h + k) in body.protected), default=0)
        body.box(x + i, z + j, h, 1, 1, height, None)
        if n > start:
            body.box(x + i, z + j, h + start, 1, 1, n - start, backing)
        body.covered.add((x + i, z + j, h + n - 1))
        body.flat.add((x + i, z + j))
    for pid, i, j, color, yaw, lift in details:
        body.place(pid, x + i, z + j, h + lift, color, yaw)


def relief(body, x, z, h, a, colors, points, base, axis):
    """Fit in the local panel frame. Snap the complete assembly to the wall."""
    if axis not in ("x", "up") or any(type(v) is not int for v in (x, z, h, base, a)):
        raise ValueError("Give the relief a grid origin, base color, quarter turn and axis x or up.")
    across = axis == "x"
    supports, details, stock, limits = _layout(body, colors, points, across)
    width, rows = points[-1][0], len(colors)
    if not across:
        width, rows = rows, width
    if width not in (4, 6, 8) or rows not in (1, 2, 4) or max(v for _, v in points) > 4:
        raise ValueError("Use relief width 4, 6 or 8, rows 1, 2 or 4 and depth up to four plates.")
    # Plate backs can be packed over *all* the recessed sockets together.
    # A vertical stud pitch occupies exactly 2.5 plate heights on the wall.
    cells = {(i, j, k): base for (i, j), n in supports.items() for k in range(n)}
    shims = []
    Courses(cells, set(), stock, limits, False).pack(3, {}, grid_out=shims)
    plaque(body, x, z, h, a, width, rows, base, shims + details)


def _pairs(features):
    """Bound a potential gap by authored slopes on the same line and plane."""
    families = {pid: (len(offsets), width) for _, variants in RISING for pid, width, offsets in variants}
    runs = {}
    for name, args in features:
        if name != "part" or str(args[0]) not in families:
            continue
        pid, x, z, h, _, yaw = args
        depth, width = families[str(pid)]
        side = yaw % 180
        lane, start = (z, x) if side else (x, z)
        runs.setdefault((start, h, yaw % 360, depth), []).append((lane, lane + width))
    for key, spans in runs.items():
        spans.sort()
        for (_, left), (right, _) in pairwise(spans):
            if 1 <= right - left <= 4:
                yield (*key, left, right)


def _channel(body, start, h, yaw, depth, left, right):
    """Only offer a bare, continuous seat. Preserve multi-color trim and recesses."""
    colors = []
    for i in range(left, right):
        lane = set()
        for j in range(start, start + depth):
            x, z = (j, i) if yaw % 180 else (i, j)
            if (x, z) in body.flat:
                return None
            for level in range(h - 1, h + 4):
                cell = x, z, level
                if cell in body.covered or cell in body.protected:
                    return None
                if cell in body.cells:
                    if level >= h + 2:
                        return None
                    lane.add(body.cells[cell])
                elif level == h - 1:
                    return None
        if len(lane) != 1:
            return None
        colors.append(lane.pop())
    return colors


def complete_curves(body):
    """An optional comparison. Leave cuts and occupied seats in the original design."""
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    limits = inventory(body.m)
    by_depth = {len(values) // 2: variants for values, variants in RISING}
    remaining = 24
    for start, h, yaw, depth, left, right in _pairs(body.features):
        colors = _channel(body, start, h, yaw, depth, left, right)
        if not colors:
            continue
        variants = by_depth[depth]
        if not (choice := _cover_width(colors, variants, stock, limits)):
            continue
        row, used = choice
        if len(row) > remaining:
            break
        if limits is not None:
            for key, count in used.items():
                limits[key] -= count
        for pid, offset, width, color, shims in row:
            x, z = (start, left + offset) if yaw % 180 else (left + offset, start)
            body._part(pid, x, z, h, color, yaw)
            remaining -= 1
