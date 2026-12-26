"""Static joint poses in the confined designer. The host proves axial access."""

if __package__:
    from ..kit import apply, mul, rx, ry, rz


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
