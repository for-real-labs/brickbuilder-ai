"""Rasterize interpolated elliptical sections in a guest's stud and plate grid."""


def loft(body, stations, color, axis="h", wall=0):
    """Draw a vertical or longitudinal shell, retaining any separate internal ribs."""
    if axis not in ("h", "z", "x") or type(wall) is not int or not 0 <= wall <= 8:
        raise ValueError("Use axis h, z or x and a wall thickness of 0..8 studs.")
    if not 2 <= len(stations) <= 48:
        raise ValueError("Provide two to 48 increasing section stations.")
    for row in stations:
        if len(row) != 5 or any(type(v) is not int for v in row) or min(row[3:]) < 1:
            raise ValueError("A station is (level, left, front, width, depth) with positive sizes.")
    # In a longitudinal section the second coordinate is measured in plates.
    ratio = 1 if axis == "h" else 2.5
    extent = 0
    for index, last in enumerate(stations[1:]):
        first = stations[index]
        start, end = first[0], last[0]
        extent += (end - start) * max(first[3], last[3]) * max(first[4], last[4])
        if end <= start or extent > 240000:
            raise ValueError("Use increasing station levels and a smaller envelope.")
        for level in range(start, end):
            t = (level - start + 0.5) / (end - start)
            u, v, w, d = (a + (b - a) * t for a, b in zip(first[1:], last[1:]))
            cu, cv = u + w / 2, v + d / 2
            inner_w, inner_d = w / 2 - wall, d / 2 - wall * ratio
            rim = 2 if axis == "h" else 1
            hollow = (
                wall and inner_w > 0 and inner_d > 0 and stations[0][0] + rim <= level < stations[-1][0] - rim
            )
            for j in range(round(v), round(v + d)):
                dy = j + 0.5 - cv
                radius = w / 2 * max(0, 1 - (dy / (d / 2)) ** 2) ** 0.5
                lo, hi = round(cu - radius), round(cu + radius)
                spans = [(lo, hi)]
                if hollow and abs(dy) < inner_d:
                    inside = inner_w * (1 - (dy / inner_d) ** 2) ** 0.5
                    spans = [(lo, round(cu - inside)), (round(cu + inside), hi)]
                for a, b in spans:
                    if b <= a:
                        continue
                    if axis == "h":
                        body.box(a, j, level, b - a, 1, 1, color)
                    elif axis == "z":
                        body.box(a, level, j, b - a, 1, 1, color)
                    else:
                        body.box(level, a, j, 1, b - a, 1, color)
