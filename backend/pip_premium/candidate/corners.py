"""Fit quarter-circle walls under matching domed caps in the confined guest."""

import json

if __package__:
    from .laminate import inventory
    from .rings import polish_rings


def _courses(bands, radius, palette):
    """Bands run down from the top. End on a solid seat with two real sockets."""
    cap, wall = (5852, 85080) if radius == 2 else (76797, 5152)
    tone = bands[0]
    if bands[:radius] != [tone] * radius or tone not in palette.get(str(cap), ()):
        return []
    stack = [(cap, radius, tone)]
    offset = radius
    while offset < len(bands):
        tone = bands[offset]
        # 85080 on a rectangular course fouls its inside stud. Reserve
        # one rotated 79491 below it as a transition to the flat base.
        if (radius == 3 or offset + 3 < len(bands)) and (
            bands[offset : offset + 3] == [tone] * 3 and tone in palette.get(str(wall), ())
        ):
            stack.append((wall, 3, tone))
            offset += 3
        elif radius == 2 and tone in palette.get("79491", ()):
            stack.append((79491, 1, tone))
            offset += 1
        else:
            break
    while stack[-1][0] == 85080:
        stack.pop()
    return stack


def _corner(body, tops, inner, sx, sz, radius, palette):
    """Follow an exposed pair of edges. Never round into a reserved opening."""
    i, j = inner
    peak = tops[inner]
    x, z = i - (radius - 1) * sx, j - (radius - 1) * sz
    if tops.get((x - sx, j), peak - 1) >= peak or tops.get((i, z - sz), peak - 1) >= peak:
        return None
    # A full chord keeps a narrow ridge from receiving a single lopsided turn.
    if any(
        (i + k * sx, j, peak) not in body.cells or (i, j + k * sz, peak) not in body.cells
        for k in range(1, radius + 1)
    ):
        return None
    cols = [(x + u * sx, z + v * sz) for u in range(radius) for v in range(radius)]
    if any(pt in body.flat or tops.get(pt, peak) > peak for pt in cols):
        return None
    shoulders = ((i, z), (x, j))
    bands = []
    for h in range(peak, peak - 15, -1):
        color = body.cells.get((i, j, h))
        if color is None or any((u, v, h) not in body.cells for u, v in shoulders):
            break
        if any(
            (x - sx, z + k * sz, h) in body.cells or (x + k * sx, z - sz, h) in body.cells
            for k in range(radius)
        ):
            break
        # The outermost voxel can be absent in a rasterized oval. An
        # explicit cut, detail, support or stripe always takes precedence.
        if any(
            (u, v, h) in body.protected
            or (u, v, h) in body.covered
            or body.cells.get((u, v, h), color if (u, v) == (x, z) else None) != color
            for u, v in cols
        ):
            break
        bands.append(color)
    if len(bands) < radius:
        return None
    stack = _courses(bands, radius, palette)
    base = peak + 1 - sum(n for _, n, _ in stack)
    while stack:
        if all((u, v, base - 1) in body.cells and (u, v, base - 1) not in body.covered for u, v in shoulders):
            return cols, stack, base
        base += stack.pop()[1]
        while stack and stack[-1][0] == 85080:
            base += stack.pop()[1]
    return None


def _reserve(limits, lots):
    """Commit the complete stack or leave the inventory for another corner."""
    if limits is None:
        return True
    required = {}
    for key in lots:
        required[key] = required.get(key, 0) + 1
    if any(limits.get(key, 0) < n for key, n in required.items()):
        return False
    for key, n in required.items():
        limits[key] -= n
    return True


def round_tops(body):
    """Replace isolated, single-color disc tops with one round plate where stocked."""
    with open("refs/stock.json") as stream:
        colors = json.load(stream).get("32627", ())
    limits = inventory(body.m)
    for x, z, h in sorted(body.round_tops):
        tone = body.cells.get((x + 1, z + 1, h))
        if tone not in colors:
            continue
        # No existing shoulder, deliberate cut, stripe or load above the cap.
        if any(
            (x + i, z + j, h) in body.cells
            for k in range(4)
            for i, j in ((-1, k), (4, k), (k, -1), (k, 4))
        ):
            continue
        if any(
            (i, j, h) in body.protected
            or (i, j, h) in body.covered
            or (i, j, h + 1) in body.cells
            or body.cells.get((i, j, h)) != (None if i in (x, x + 3) and j in (z, z + 3) else tone)
            for i in range(x, x + 4)
            for j in range(z, z + 4)
        ):
            continue
        if not _reserve(limits, [("32627", tone)]):
            continue
        # Only mark the twelve occupied cells. A corner outside the
        # round plate must not force an exposed stud in the layer below.
        body._vacate(x + 1, z, h, 2, 4, 1)
        for i in (x, x + 3):
            body._vacate(i, z + 1, h, 1, 2, 1)
        body.m.add("32627", tone, 20 * x + 40, -8 * (h + 1), 20 * z + 40)


def shape_surfaces(body):
    """Compare a distinct finish. The host checks stock, connections and the complete guide again."""
    with open("refs/stock.json") as stream:
        palette = json.load(stream)
    limits = inventory(body.m)
    polish_rings(body, palette, limits)
    tops = {}
    for i, j, h in body.cells:
        tops[i, j] = max(h, tops.get((i, j), h))
    options = []
    for inner in sorted(tops):
        for radius in (3, 2):
            for yaw, sx, sz in ((0, -1, 1), (90, 1, 1), (180, 1, -1), (270, -1, -1)):
                fit = _corner(body, tops, inner, sx, sz, radius, palette)
                if fit:
                    cols, stack, base = fit
                    height = tops[inner] + 1 - base
                    options.append((radius, height, cols, stack, base, yaw))

    used = set()
    for radius, height, cols, stack, base, yaw in sorted(options, key=lambda row: row[:2], reverse=True):
        if not used.isdisjoint(cols):
            continue
        if not _reserve(limits, ((str(pid), tone) for pid, _, tone in stack)):
            continue
        x, z = map(min, zip(*cols))
        body._vacate(x, z, base, radius, radius, height)
        for pid, n, tone in reversed(stack):
            body.place(pid, x, z, base, tone, (yaw - 90) % 360 if pid == 79491 else yaw)
            base += n
        used.update(cols)
        if len(used) >= 1200:
            break
    bevel_steps(body, tops, palette, limits)


def pitched_steps(body):
    """Try full brick slopes under the next higher row of matching small wedges."""
    ramps = {}
    for index, (kind, args) in enumerate(body.features):
        if kind != "part" or str(args[0]) not in ("85984", "54200"):
            continue
        pid, x, z, h, tone, yaw = args
        if any(type(n) is not int for n in (x, z, h, yaw, tone)) or yaw % 90:
            continue
        width = 2 if str(pid) == "85984" else 1
        ramps[x, z, h, tone, yaw % 360, width] = index
    if len(ramps) < 2:
        return
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    limits = inventory(body.m)
    for (x, z, h, tone, yaw, width), index in ramps.items():
        dx, dz = ((0, 1), (1, 0), (0, -1), (-1, 0))[yaw // 90]
        i, j = x + dx, z + dz
        if not any((i, j, h + rise, tone, yaw, width) in ramps for rise in (3, 4)):
            continue
        pid = "3039" if width == 2 else "3040b"
        if tone not in stock.get(pid, ()):
            continue
        # The rear studs carry the next step or a one-plate shim. Require
        # solid, matching paint in the entire volume the new heel displaces.
        heel = [
            (i + u * abs(dz), j + u * abs(dx), k)
            for u in range(width)
            for k in range(h, h + 3)
        ]
        if any(body.cells.get(p) != tone or p in body.covered for p in heel):
            continue
        if not _reserve(limits, [(pid, tone)]):
            continue
        body.features[index] = ("part", (pid, min(x, i), min(z, j), h, tone, yaw))


def bevel_steps(body, tops, palette, limits):
    """Straight ramps can step up on their own rear studs, unlike a studless curved slope."""
    ramps = (("60481a", 1, 6), ("3039", 2, 3), ("3040b", 1, 3), ("85984", 2, 2), ("54200", 1, 2))
    seats = set()
    crests = {}
    for (x, z), peak in sorted(tops.items(), key=lambda item: item[1]):
        if (x, z, peak) not in body.cells or (x, z, peak) in body.covered:
            continue
        color = body.cells[x, z, peak]
        for yaw, dx, dz in ((0, 0, 1), (180, 0, -1), (90, 1, 0), (270, -1, 0)):
            crest = crests.get((x, z)) == yaw and tops.get((x + dx, z + dz), peak) <= peak
            if not crest and tops.get((x + dx, z + dz), peak) < peak + 2:
                continue
            if tops.get((x - dx, z - dz), peak - 6) > peak - 2:
                continue
            for pid, width, rise in (("37352", 2, 3),) if crest else ramps:
                if limits is not None and limits.get((pid, color), 0) < 1:
                    continue
                if color not in palette.get(pid, ()):
                    continue
                low = peak + 1 - rise
                face = [(x + j * abs(dz), z + j * abs(dx)) for j in range(width)]
                if any(
                    tops.get((i, j)) != peak
                    or tops.get((i - dx, j - dz), low - 1) >= low
                    or (
                        crests.get((i, j)) != yaw
                        if crest
                        else tops.get((i + dx, j + dz), peak) - peak < max(2, rise - 1)
                    )
                    for i, j in face
                ):
                    continue
                cols = face + ([(i + dx, j + dz) for i, j in face] if rise > 2 and not crest else [])
                if any(
                    (i, j) in body.flat
                    or ((i, j, low - 1) not in body.cells and (i, j, low - 1) not in seats)
                    or any(
                        body.cells.get((i, j, h)) != color or (i, j, h) in body.covered
                        for h in range(low, peak + 1)
                    )
                    for i, j in cols
                ):
                    continue
                left, front = map(min, zip(*cols))
                body._part(pid, left, front, low, color, yaw)
                if limits is not None:
                    limits[pid, color] -= 1
                for i, j in cols[width:]:
                    seats.add((i, j, peak))
                    crests[i, j] = yaw
                break
            if (x, z, peak) not in body.cells:
                break


def _turns(body):
    """Collect three filled cells around one missing pixel of a convex outline."""
    cells = body.cells
    runs = {}
    for (x, j, h), color in cells.items():
        for yaw, sx, sz in ((0, -1, 1), (90, 1, 1), (180, 1, -1), (270, -1, -1)):
            i, z = x + sx, j - sz
            outside = x, z, h
            if outside in cells or outside in body.protected:
                continue
            if cells.get((i, j, h)) != color or cells.get((i, z, h)) != color:
                continue
            # Follow a stair in the outer wall. Avoid inside corners, narrow
            # tips, square corners, explicit holes and seats for other parts.
            if (i + sx, j, h) not in cells or (i, j + sz, h) not in cells:
                continue
            if any(
                (u, v, h) in cells
                for u, v in ((x - sx, j), (x - sx, z), (x, z - sz), (i, z - sz))
            ):
                continue
            if any(
                (u, v) in body.flat or (u, v, h) in body.covered
                for u in (x, i)
                for v in (z, j)
            ):
                continue
            runs.setdefault((x, z, yaw, i, j), []).append(h)
    for key, levels in runs.items():
        start = prev = min(levels)
        for h in sorted(levels) + [max(levels) + 2]:
            if h > prev + 1:
                if prev - start >= 3:
                    yield key, start, prev + 1
                start = h
            prev = h


def _wall(body, palette, key, start, stop):
    """A rotated starter plate keeps a notched brick clear of the inner stud."""
    x, z, _, i, j = key
    for base in range(start, min(start + 4, stop - 3)):
        seats = ((x, j, base - 1), (i, z, base - 1))
        if any(p not in body.cells or p in body.covered for p in seats):
            continue
        stack = []
        h = base
        while h < stop:
            color = body.cells[i, j, h]
            if (
                stack
                and h + 3 <= stop
                and color in palette.get("85080", ())
                and body.cells[i, j, h + 1] == body.cells[i, j, h + 2] == color
            ):
                stack.append((85080, color, h))
                h += 3
            elif (
                h + 1 == stop
                and color in palette.get("27925", ())
                and all((u, v, stop) not in body.cells for u in (x, i) for v in (z, j))
            ):
                stack.append((27925, color, h))
                h += 1
            elif color in palette.get("79491", ()):
                stack.append((79491, color, h))
                h += 1
            else:
                break
        if any(pid == 85080 for pid, _, _ in stack):
            return base, h, stack
    return None


def round_walls(body):
    """Test continuous curved edges without changing the rectangular envelope."""
    with open("refs/stock.json") as stream:
        palette = json.load(stream)
    if not palette.get("79491") or not palette.get("85080"):
        return
    limits = inventory(body.m)
    options = []
    # The second bond keeps an uninterrupted course at both ends.
    collar = int(body.phase == 5)
    for key, start, stop in _turns(body):
        if wall := _wall(body, palette, key, start + collar, stop - collar):
            low, high, stack = wall
            options.append((high - low, key, low, high, stack))
    taken = set()
    for height, (x, z, yaw, i, j), low, high, stack in sorted(options, reverse=True):
        span = {
            (u, v, h) for u in (x, i) for v in (z, j) for h in range(low - 1, high + 1)
        }
        if not taken.isdisjoint(span):
            continue
        if not _reserve(limits, ((str(pid), color) for pid, color, _ in stack)):
            continue
        left, front = min(x, i), min(z, j)
        body._vacate(left, front, low, 2, 2, height)
        for pid, color, h in stack:
            body.place(
                pid, left, front, h, color, (yaw - 90) % 360 if pid == 79491 else yaw
            )
        taken.update(span)
        if len(taken) >= 3200:
            break


def _rib_colors(body, x, z, h):
    """Match a one-plate band under a two-plate shoulder, with open corners."""
    tones = (body.cells.get((x + 1, z + 1, h)), body.cells.get((x + 1, z + 1, h + 1)))
    if None in tones:
        return None
    band, shoulder = tones
    for i in range(4):
        for j in range(4):
            corner = i in (0, 3) and j in (0, 3)
            for k, color in enumerate((band, shoulder, shoulder)):
                pos = x + i, z + j, h + k
                if pos in body.protected or pos in body.covered:
                    return None
                if body.cells.get(pos) != (None if corner else color):
                    return None
    return tones


def ribbed_sections(body):
    """Round adjacent 4x4 cylindrical courses. A lateral step leaves two center grips."""
    if body.ribbed not in ("open", "banded"):
        raise ValueError("Use open or banded ribs.")
    with open("refs/stock.json") as stream:
        palette = json.load(stream)
    limits = inventory(body.m)
    offsets = ((1, 0, 0), (1, 3, 0), (0, 1, 90), (3, 1, 90)) if body.ribbed == "banded" else ()
    for x, z, h in sorted(body.courses, key=lambda p: (p[2], p[0], p[1])):
        if not any(
            (x + i, z + j, h + dh) in body.courses
            for i, j in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
            for dh in (-3, 3)
        ):
            continue
        tones = _rib_colors(body, x, z, h)
        if not tones:
            continue
        band, shoulder = tones
        lots = [("4032a", band), ("65138", shoulder)] + [("35480", band)] * len(offsets)
        if any(color not in palette.get(pid, ()) for pid, color in lots) or not _reserve(limits, lots):
            continue
        for i in range(4):
            for j in range(4):
                if i in (1, 2) or j in (1, 2):
                    body._vacate(x + i, z + j, h, 1, 1, 3)
        body.place("4032a", x + 1, z + 1, h, band)
        for i, j, angle in offsets:
            body.place(35480, x + i, z + j, h, band, angle)
        body.place(65138, x, z, h + 1, shoulder)
