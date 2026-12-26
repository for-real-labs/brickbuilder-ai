"""Generic stud-grid primitives for the Pip guest. No prefabricated assemblies."""

import json

P = {
    (1, 1): 3024,
    (2, 1): "3023b",
    (3, 1): 3623,
    (4, 1): 3710,
    (6, 1): 3666,
    (8, 1): 3460,
    (10, 1): 4477,
    (12, 1): 60479,
    (2, 2): 3022,
    (3, 2): 3021,
    (4, 2): 3020,
    (6, 2): 3795,
    (8, 2): 3034,
    (10, 2): 3832,
    (12, 2): 2445,
    (4, 4): 3031,
    (6, 4): 3032,
    (8, 4): 3035,
    (10, 4): 3030,
    (12, 4): 3029,
    (8, 6): 3036,
    (10, 6): 3033,
    (12, 6): 3028,
    (16, 6): 3027,
    (8, 8): 41539,
    (16, 8): 92438,
}
B = {
    (1, 1): 3005,
    (2, 1): 3004,
    (3, 1): 3622,
    (4, 1): 3010,
    (6, 1): 3009,
    (8, 1): 3008,
    (2, 2): 3003,
    (3, 2): 3002,
    (4, 2): 3001,
    (6, 2): 2456,
    (8, 2): 3007,
}
T = {
    (1, 1): "3070b",
    (2, 1): "3069b",
    (3, 1): 63864,
    (4, 1): 2431,
    (6, 1): 6636,
    (8, 1): 4162,
    (2, 2): "3068b",
    (4, 2): 87079,
}
# Bounding rectangle (stud units), LDraw origin above the mating surface in plates.
S = {
    "4070": (1, 1, 3),
    "32000": (2, 1, 3),
    "6541": (1, 1, 3),
    "3062b": (1, 1, 3),
    "15332": (4, 1, 6),
    "64644": (1, 1, 5),
    "4073": (1, 1, 1),
    "6141": (1, 1, 1),
    "98138": (1, 1, 1),
    "15573": (2, 1, 1),
    "18674": (2, 2, 1),
    "4032a": (2, 2, 1),
    "3941": (2, 2, 3),
    "92947": (2, 2, 3),
    "59900": (1, 1, 3),
    "98100": (2, 2, 3),
    "90398": (1, 1, 0),
    "11213": (6, 6, 1),
    "60474": (4, 4, 1),
    "44375b": (6, 6, 1),
    "87081": (4, 4, 3),
    "30565": (4, 4, 1),
    "54200": (1, 1, 0),
    "85984": (2, 1, 0),
    "2877": (2, 1, 3),
    "3039": (2, 2, 3, 1, 1.5),
    "3038": (3, 2, 3, 1.5, 1.5),
    "3037": (4, 2, 3, 2, 1.5),
    "4286": (1, 3, 3, 0.5, 2.5),
    "3675": (3, 3, 3, 0.5, 2.5),
    "88293": (3, 3, 6, 0.5, 2.5),
    "21229": (4, 4, 6, 0, 4),
    "48092": (4, 4, 3, 0, 4),
    "30357": (3, 3, 1, 0.5, 0.5),
}


def grid(m, *, panels=None):
    from kit import apply, ry

    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    planner = panels(m) if panels else None

    def emit(part, c, x, z, h, angle):
        m.add(part, c, 20 * x, -8 * h, 20 * z, ry(angle))

    def fill(parts, x, z, w, d, h, c):
        if min(w, d) <= 0 or int(w) != w or int(d) != d:
            raise ValueError("invalid rectangle " + str((x, z, w, d, h, c)))
        choices = [
            (u * v, u, v, a, pid)
            for (l, b), pid in parts.items()
            for u, v, a in [(l, b, 0), (b, l, 90)]
            if u <= w and v <= d and c in stock.get(str(pid), [])
        ]
        if not choices:
            raise ValueError(
                f"No stock to fill {w} x {d} at ({x},{z},{h}) in color {c}. Change shape or color."
            )
        if planner is not None:
            layout = planner.arrange(choices, int(w), int(d), c)
            if layout:
                for dx, dz, u, v, a, pid in layout:
                    emit(pid, c, x + dx + u / 2, z + dz + v / 2, h + (3 if parts is B else 1), a)
                return
        _, u, v, a, pid = max(choices)
        emit(pid, c, x + u / 2, z + v / 2, h + (3 if parts is B else 1), a)
        if w > u:
            fill(parts, x + u, z, w - u, v, h, c)
        if d > v:
            fill(parts, x, z + v, w, d - v, h, c)

    def p(x, z, w, d, h, c=15):
        fill(P, x, z, w, d, h, c)

    def b(x, z, w, d, h, c=15):
        fill(B, x, z, w, d, h, c)

    def t(x, z, w, d, h, c=15):
        fill(T, x, z, w, d, h, c)

    def q(pid, x, z, h, c=15, a=0):
        if a % 90:
            raise ValueError("Use multiples of 90")
        w, d, r, *origin = S[str(pid)]
        ox, oz = origin or (w / 2, d / 2)
        dx, _, dz = apply(ry(a), (ox - w / 2, 0, oz - d / 2))
        if a % 180:
            w, d = d, w
        emit(pid, c, x + w / 2 + round(dx, 5), z + d / 2 + round(dz, 5), h + r, a)

    if planner is not None:

        def planned_base(x, z, w, d, h, c, top):
            layout = planner.base(P, stock, w, d, c, top)
            if not layout:
                return False
            for index, color, dx, dz, u, v, angle, part in layout:
                emit(part, color, x + dx + u / 2, z + dz + v / 2, h + index + 1, angle)
            return True

        p.planned_base = planned_base

    return p, b, t, q


def bond(p, x, z, w, d, h, c=0, top=72):
    """Two layers of offset rectangular plates for a connected base of any size."""

    if hasattr(p, "planned_base") and p.planned_base(x, z, w, d, h, c, top):
        return

    def spans(n, step, first):
        start = 0
        while start < n:
            size = min(n - start, first if not start else step)
            yield start, size
            start += size

    for phase in range(2):
        for i, u in spans(w, 8, (w % 8 or 4) if phase else 8):
            for j, v in spans(d, 8, (d % 8 or 4) if phase else 8):
                p(x + i, z + j, u, v, h + phase, top if phase else c)


def wheel(m, x, z, h, side, rim=71, mount=0):
    """A measured pin brick, matching rim and tyre. x is the brick column, z is the axle line."""
    from kit import ry

    if side not in (-1, 1):
        raise ValueError("Use -1 on the left and +1 on the right.")
    rotation = ry(-90 * side)
    center = 20 * x + 10
    top = -8 * (h + 3)
    m.add(2458, mount, center, top, 20 * z, rotation)
    m.add(66727, rim, center + 20 * side, top + 10, 20 * z, rotation)
    m.add(18977, 0, center + 26 * side, top + 10, 20 * z, rotation)
