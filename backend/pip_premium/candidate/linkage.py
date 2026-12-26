"""Static joint poses in the confined designer. The host proves axial access."""

import json

if __package__:
    from ..kit import apply, mul, rx, ry, rz
    from .laminate import inventory


def rail_lengths(length, color, base, stock, limits):
    """Find the fewest stocked bars that exactly fill a straight run."""
    if type(length) is not int or not 3 <= length <= 96:
        raise ValueError("Use a whole rail span of 3 to 96 studs, except 5.")

    def available(pid, tone):
        if tone not in stock.get(pid, ()):
            return 0
        return length if limits is None else limits.get((pid, tone), 0)

    clips = available("61252", base)
    for fours in range(min(length // 4, available("30374", color)), -1, -1):
        threes, remainder = divmod(length - 4 * fours, 3)
        if remainder or threes > available("87994", color) or 2 * (threes + fours) > clips:
            continue
        ends = threes // 2
        return [3] * ends + [4] * fours + [3] * (threes - ends)
    raise ValueError(f"No stocked 3L and 4L bars with two clips per bar span {length} studs.")


def _rail_run(body, x, z, h, a, length, color, base):
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    # Split in grid order even on the opposite face. Each grip belongs
    # to a single physical shaft. Never count abutting bar ends as a join.
    for size in rail_lengths(length, color, base, stock, inventory(body.m)):
        for offset in (0, size - 1):
            site = (x, z + offset, h) if a % 180 else (x + offset, z, h)
            if site in body.protected:
                raise ValueError(f"Rail clip would occupy an explicit cut at {site}.")
        clip_bar(body, x, z, h, a, size, color, base, None)
        if a % 180:
            z += size
        else:
            x += size


def clip_bar(body, x, z, h, a, length, color, base, drop):
    """Center a bar in the measured grip. Leave its axial path for the host to check."""
    if any(type(v) is not int for v in (x, z, h, a, length, color, base)):
        raise ValueError("Give a grid seat, a quarter turn, whole bar length and two colors.")
    if a not in (0, 90, 180, 270):
        raise ValueError("Use a quarter turn for the clips.")
    if drop is None and length > 4:
        return _rail_run(body, x, z, h, a, length, color, base)
    if length not in (3, 4):
        raise ValueError("Use a straight 3L or 4L bar.")
    frame = ry(a)
    pid = 87994 if length == 3 else 30374
    horizontal = drop is None
    w, d = (1, 1)
    if horizontal:
        w, d = (1, length) if a % 180 else (length, 1)
    origin = (20 * x + 10 * w, -8 * (h + 1), 20 * z + 10 * d)

    def offset(dx, dy, dz):
        return [u + v for u, v in zip(origin, apply(frame, (dx, dy, dz)))]

    if horizontal:
        # 61252 centers at Y +2, with 10 LDU of rod beyond each clip.
        for end in (-1, 1):
            pos = offset(end * 10 * (length - 1), 0, 0)
            i, j = (round((pos[k] - 10) / 20) for k in (0, 2))
            body._vacate(i, j, h, 1, 1, 1)
            body.m.add(61252, base, *pos, frame)
        body.m.add(pid, color, *offset(-10 * length, 2, -20), mul(frame, rz(-90)))
    else:
        # 60897 centers at Y +4. Leave at least 8 LDU from that
        # center to either end. A half plate is four LDU.
        if type(drop) not in (int, float) or not 0.5 <= drop <= 2.5 * length - 1.5 or drop % 0.5:
            raise ValueError("Use half-plate drops from 0.5 to 6 for a 3L rod or 8.5 for 4L.")
        body._vacate(x, z, h, 1, 1, 1)
        body.m.add(60897, base, *origin, frame)
        body.m.add(pid, color, *offset(0, 8 * (drop + 1) - 20 * length, -20), frame)


def jointed(body, x, z, h, a, angles, color, accent, pin):
    """Seat a two-clip leaf between two outer clips on a straight 4L bar.

    Each clip is 8 LDU wide. Their centers are 10, 30, 50 and 70 LDU
    from the end of the 80 LDU shaft. Pivots are exactly 60 LDU apart.
    """
    if a not in (0, 90, 180, 270) or not 1 <= len(angles) <= 4:
        raise ValueError("Use a quarter turn and one to four jointed panels.")
    previous = 0
    for angle in angles:
        if type(angle) is not int or angle % 45 or abs(angle) > 135 or abs(angle - previous) > 45:
            raise ValueError("Provide absolute angles in 45 degree steps, first within 45 of level.")
        previous = angle
    w, d = (1, 4) if a % 180 else (4, 1)
    body._vacate(x, z, h, w, d, 2)
    frame = ry(a)
    origin = (20 * x + 10 * w, -8 * (h + 1), 20 * z + 10 * d)

    def add(pid, tone, dx, dy, dz, turn=0):
        pos = [p + v for p, v in zip(origin, apply(frame, (dx, dy, dz)))]
        return body.m.add(pid, tone, *pos, mul(frame, ry(turn)))

    for dx in (-30, 30):
        add(61252, color, dx, 0, 0)
    add("3023b", color, 0, 0, 0)
    add(2431, accent, 0, -8, 0)
    origin = [p + v for p, v in zip(origin, apply(frame, (0, 2, -20)))]
    for i, angle in enumerate(angles):
        start = [p + v for p, v in zip(origin, apply(ry(a), (-40, 0, 0)))]
        body.m.add(30374, pin, *start, mul(ry(a), rz(-90)))
        frame = mul(ry(a), rx(angle))
        add("60470a", color, 0, -2, -20, 180)
        add(3020, color, 0, 6, -30)
        for dx in (-30, 30):
            add(3024 if i == len(angles) - 1 else 61252, color, dx, -2, -40)
            add(3024, color, dx, -2, -20)
        add("3023b", color, 0, -2, -40)
        add(2431, accent, 0, -10, -20)
        add(2431, color, 0, -10, -40)
        origin = [p + v for p, v in zip(origin, apply(frame, (0, 0, -60)))]


def wall_seat(body, x, z, h, a, pitch, color):
    """Choose an outward installation when a high backing blocks the vertical drop."""
    if pitch != 45:
        return False
    along = (0, 1) if a % 180 else (1, 0)
    row = [(x + i * along[0], z + i * along[1]) for i in range(3)]
    if not any((i, j, h + 2) in body.cells for i, j in row):
        return False
    if not all((i, j, h - 1) in body.cells for i, j in row):
        return False
    if not all((i, j, h - 2) in body.cells for i, j in row):
        return False
    for i, j in row:
        body._anchor(i, j, h - 1, a, color)
    return True


def _cover(add, index, color, accent):
    """Flare the root to four studs, closing the first two gaps with overhanging bows."""
    if index == 0:
        add(3020, accent, 0, -10, -30)
        add(3710, color, 0, -18, -20)
        for dx in (-20, 20):
            add(24309, color, dx, -34, -40)
    elif index == 1:
        add(3021, accent, 0, -10, -30)
        add(3623, color, 0, -18, -20)
        for dx in (-20, 0, 20):
            add(50950, color, dx, -34, -40)
    elif index % 2:
        for dx in (-20, 20):
            add(54200, color, dx, -2, -20, 90 if dx < 0 else 270)
            add(98138, accent, dx, -10, -40)
        add("2412b", color, 0, -10, -30, 90)
    else:
        add("3023b", accent, 0, -10, -20)
        add(15068, color, 0, -2, -30)


def _transition(add, color, accent, index, angles):
    """Reduce the depth of a tapered arm over two extra links."""
    if index == 2:
        add(3022, accent, 0, -10, -30)
        if angles[2] == angles[3]:
            # The long bows extend across the third pin. A bend here
            # needs the shorter two-stud cover inside its own leaf.
            add("3023b", color, 0, -18, -20)
            for dx in (-10, 10):
                add(50950, color, dx, -34, -40)
        else:
            add(3022, color, 0, -18, -30)
            add(15068, color, 0, -18, -30)
    else:
        add(3021, accent, 0, -10, -30)
        for dx in (-20, 20):
            add(54200, color, dx, -10, -20, 90 if dx < 0 else 270)
            add(98138, accent, dx, -18, -40)
        add("2412b", color, 0, -18, -30, 90)


def links(body, angles, color, accent, pin, taper=None, wall=False, graduated=False):
    """Alternating 3- and 2-stud leaves on separate 3L cross pins.

    The inner pair of clips holds the pin at ±10 LDU and the outer pair
    at ±20. The 8 LDU clips clear each other and both ends of the pin.
    Every leaf bridges its two rows of clips with one plate underneath.
    """
    if not 1 <= len(angles) <= 6:
        raise ValueError("Use one to six links.")
    previous = 0
    for angle in angles:
        if type(angle) is not int or angle % 45 or abs(angle) > 180 or abs(angle - previous) > 45:
            raise ValueError(
                "Use absolute 45 degree pitches up to 180, changing at most 45 from the previous link or level."
            )
        previous = angle
    frame = rx(90) if wall else ry(0)
    pivot = (30, -6, -16) if wall else (30, -8, 10)

    def add(pid, tone, dx, dy, dz, turn=0):
        pos = [p + v for p, v in zip(pivot, apply(frame, (dx, dy, dz)))]
        body.m.add(pid, tone, *pos, mul(frame, ry(turn)))

    if wall:
        # Three side studs at h+0.75 plates carry a 1x3 transverse plate.
        # The clips sit one more plate out. The first 3L pin is 14 LDU from the wall.
        add(3623, color, 0, 8, 0)
    for dx in (-20, 20):
        add(61252, color, dx, 0, 0)
    add(3024, color, 0, 0, 0)
    add(63864, accent, 0, -8, 0)
    pivot = [p + v for p, v in zip(pivot, apply(frame, (0, 2, -20)))]
    for i, angle in enumerate(angles):
        start = [p + v for p, v in zip(pivot, (-30, 0, 0))]
        body.m.add(87994, pin, *start, rz(-90))
        frame = rx(angle)
        last = i + 1 == len(angles)
        if i % 2:
            add(3021, color, 0, 6, -30)
            for dx in (-20, 20):
                add(61252, color, dx, -2, -20, 180)
                add(3024 if last else 61252, color, dx, -2, -40)
            add("3023b", color, 0, -2, -30, 90)
            if taper is None:
                add(63864, color, 0, -10, -20)
                add(63864, accent, 0, -10, -40)
        else:
            add(3022, color, 0, 6, -30)
            add("60470a", color, 0, -2, -20, 180)
            add("3023b" if last else "60470a", color, 0, -2, -40)
            if taper is None:
                add("2412b", accent, 0, -10, -20)
                add("3069b", color, 0, -10, -40)
        if taper is not None:
            if graduated and len(angles) >= 5 and i in (2, 3):
                _transition(add, taper, accent, i, angles)
            else:
                _cover(add, i, taper, accent)
        pivot = [p + v for p, v in zip(pivot, apply(frame, (0, 0, -60)))]


def coupling_rods(model, x, y, side, stations, color):
    """Link collinear crank and crosshead bores in a fixed display pose.

    Stations are Z coordinates in studs. On each span, bring the two
    facing grips three studs apart. The 4L bar extends 10 LDU beyond
    each grip. Adjacent bars never rely on each other for retention.
    """
    left = [0] * len(stations)
    right = [0] * len(stations)
    for i, start in enumerate(stations[:-1]):
        space = stations[i + 1] - start - 3
        if space not in (2, 3, 4):
            raise ValueError("Use grip spacing for crank centers 5 to 7 studs apart.")
        # Alternate the extra stud on a six-stud span to share long plates.
        right[i] = (space + (len(stations) - i + 1) % 2) // 2
        left[i + 1] = space - right[i]

    face = rz(90 * side)
    for z, before, after in zip(stations, left, right):
        center = 20 * z
        model.add(4274, 0, x, y, center, ry(180 if side < 0 else 0))
        plate = {1: 35480, 2: 3623, 3: 3710, 4: 78329}[before + after]
        model.add(plate, color, x + 8 * side, y, center + (after - before) * 10, mul(face, ry(90)))
        # The clip is six LDU proud of the tile at depth 16. Both
        # bearings and the shaft share this measured centerline.
        for slot in range(-before, after + 1):
            if slot == 0:
                model.add(98138, 0, x + 16 * side, y, center, face)
            else:
                pid = 15712 if slot in (-before, after) else "3070b"
                model.add(pid, color, x + 16 * side, y, center + slot * 20, face)
        if after:
            model.add(30374, color, x + 22 * side, y, center + after * 20 - 10, rx(90))


def bearing(body, height, color, rod, band, cap):
    """A static shaft with stays and four side-stud bearings between round flanges."""
    # The two-stud discs extend above the stud brick. Add one course between
    # them and the mounting surface so a deck can sit flush on the flange.
    head = height - (9 if cap == 2 else 6)
    if cap == 2:
        body.part(87081, 0, 0, head + 6, color)
    body.part(87081, 0, 0, head - 3, color)
    body.part(87081, 0, 0, head + 3, band if cap == 2 else color)
    body.part(3003, 1, 1, head, rod)
    for i, j, angle in ((1, 0, 0), (0, 1, 90), (1, 3, 180), (3, 1, 270)):
        if cap == 2:
            body.optic(i, j, head, angle, 2, band, rod, color)
        else:
            body.face(i, j, head, angle, band, base=color)
    body.part(87081, 0, 0, 0, color)
    body.part(87081, 0, 0, 3, band)
    span = head - 9
    for i, j in ((1, 0), (2, 3)):
        for k in range(0, span, 3):
            body.part("3062b", i, j, 6 + k, rod)
    body.drum(1, 1, 6, [(2, 1, band), (2, span - 2, color), (2, 1, band)])
    body.finish()


def column(body, height, color, metal, accent, foot, style, cap):
    """Flanged column with a studded top and a ring of four two-stud lateral ports."""
    if type(height) is not int or not 24 <= height <= 42 or height % 3:
        raise ValueError("Use a column height of 24 to 42 plates in steps of three.")
    if (
        type(foot) is not int
        or type(cap) is not int
        or foot not in (4, 6)
        or style not in ("cone", "stays", "plain")
        or cap not in (2, 3)
    ):
        raise ValueError("Use foot 4 or 6, style cone, stays or plain, cap 2 or 3.")
    over = foot == 6
    cx, cz = 40, 40
    body.m.add(18897 if over else 87081, metal, cx, -24, cz)
    if over:
        for a in (0, 90, 180, 270):
            u, _, v = apply(ry(a), (0, 0, -50))
            body.m.add("3069b", accent, cx + u, -32, cz + v, ry(a))
    if style == "cone":
        body.m.add("3943b", color, cx, -72, cz)
    else:
        body._drum(0, 0, 3, [(4, 6, color)], None, 0)
    # A 3-wide dish extends 6 LDU past the first 4x4 top drum.
    # Keep another full course above it so a bridging plate can span the top.
    stem = min(height - (21 if cap == 3 else 18), 12)
    body._drum(
        1,
        1,
        9,
        [(2, 1, accent), (2, stem - 2, metal), (2, 1, accent)],
        None,
        0,
    )
    if style == "stays":
        for i, j in ((0, 1), (3, 2)):
            for level in range(0, stem, 3):
                body._part("3062b", i, j, 9 + level, accent, 0)
    level = 12 + stem
    body._drum(0, 0, level - 3, [(4, 3, metal)], None, 0)
    body.m.add(3003, metal, cx, -8 * (level + 3), cz)
    for i, j, a in ((1, 0, 0), (0, 1, 90), (1, 3, 180), (3, 1, 270)):
        body._optic(i, j, level, a, cap, accent, metal, metal, projecting=True)
    body._drum(0, 0, level + 3, [(4, height - stem - 15, color)], None, 0)


def seat(body, depth, high, color, base):
    """A curved back on two forward studs with a separate transverse headrest."""
    add = body.m.add
    rear = 20 * (depth - 1)
    add(3021 if depth == 3 else 3020, base, 20, -8, depth * 10, ry(90))
    if depth == 3:
        add(85984, color, 20, -8, 10)
    else:
        add(15068, color, 20, -8, 20)
    add("3069b", base, 20, -16, rear - 10)
    add(3004, base, 20, -32, rear + 10)
    for x in (10, 30):
        add(87087, color, x, -56, rear + 10)
    # Both low sockets on 15068 align with the side studs at y=-46.
    # The curved lower lip meets the smooth tile at y=-16.
    add(15068, color, 20, -36, rear, mul(rx(90), ry(180)))
    if high:
        add(32028, base, 20, -64, rear + 10)
        add(85984, color, 20, -64, rear + 10, ry(180))
    else:
        add("3069b", color, 20, -64, rear + 10)


def control(body, rim, base):
    """Fixed steering wheel on a round jumper, operator at positive Z."""
    add = body.m.add
    add("3023b", base, 20, -8, 10)
    for x in (10, 30):
        add(87087, rim, x, -32, 10, ry(180))
    add("3069b", base, 20, -40, 10)
    add(18674, base, 20, -32, 28, rx(-90))
    add(16091, rim, 20, -32, 36, rx(-90))


def fairing(body, color, flush):
    """Pair opposite 62361 lips and bridge the end studs in a local 2×6 frame."""
    for x, yaw in ((10, 180), (30, 0)):
        body.m.add(62361, color, x, -24, 60, ry(yaw))
        if flush:
            body.m.add(93273, color, x, -16, 60)
    for z, yaw in ((10, 0), (110, 180)):
        if flush:
            body.m.add(85984, color, 20, -8, z, ry(yaw))
        else:
            body.m.add("3023b", color, 20, -16, z)
            body.m.add(24309, color, 20, -40, 30 if z == 10 else 90, ry(yaw))
