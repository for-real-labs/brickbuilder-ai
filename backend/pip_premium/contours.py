"""Measured construction primitives included only in the feature builder guest."""

from kit import I, apply, mul, rx, ry, rz


def facing(m, x, z, h, c=0, a=0, mount=87087, spacer=None):
    """Return a real support for m.snap. The side face points toward front at a=0."""
    if mount not in (87087, 36840, 36841) or a % 90:
        raise ValueError("Choose a measured side stud or bracket and a quarter turn.")
    top = -8 * (h + (3 if mount == 87087 else 1))
    base = m.add(mount, c, 20 * x + 10, top, 20 * z + 10, ry(a))
    if spacer is None:
        return base
    return skin(m, base, 3024, spacer)


def skin(m, base, part, color, socket=0, twist=0):
    """Apply a skin to the forward stud, including an optional 1x1 spacer."""
    if not hasattr(m, "_joints"):
        import json

        with open("refs/joints.json") as stream:
            m._joints = json.load(stream)
    normal = [0, -1, 0] if base[0] == "3024.dat" else [0, 0, -1]
    for i, site in enumerate(m._joints.get(base[0], {}).get("stud", [])):
        if site[3:] == normal:
            return m.snap(part, color, base, stud=i, socket=socket, twist=twist)
    raise ValueError("Use facing(...) as the base for skin.")


def pivot(m, x, z, h, tilt=0, a=0, c=0, clip=0):
    """Axial insertion, two clips on a 4L bar. This is a posed joint, not a motion guarantee."""
    if a % 90 or tilt not in (-90, -45, 0, 45, 90, 180):
        raise ValueError("Use a measured angle and a quarter turn for yaw.")
    turn = ry(a)
    base = (20 * x + 10, -8 * (h + 1), 20 * z + 10)
    first = m.add(15712, clip, *base, turn)
    start = [u + v for u, v in zip(base, apply(turn, (0, -6, -30)))]
    m.add(30374, c, *start, mul(turn, rx(90)))
    rot = mul(turn, rz(tilt))
    at = [u + v + w for u, v, w in zip(base, apply(turn, (0, -6, 30)), apply(rot, (0, 6, 0)))]
    return first, m.add(15712, clip, *at, rot)


def drum(m, x, y, z, layers, rot=I):
    """Place coaxial rounds from the first seat, LDU. Stack in local -Y."""
    heights = {
        4073: 8,
        98138: 8,
        "3062b": 24,
        "4032a": 8,
        18674: 8,
        3941: 24,
        98100: 24,
        87081: 24,
        60474: 8,
        18897: 24,
        "44375b": 8,
    }
    total = 0
    placements = []
    for part, color in layers:
        total += heights[part]
        dx, dy, dz = apply(rot, (0, -total, 0))
        placements.append(m.add(part, color, x + dx, y + dy, z + dz, rot))
    return placements


def ribs(p, t, q, x, z, h, lengths, colors, frame=0, width=1):
    """Alternating smooth strips with curved tips. Seat across a continuous transverse support."""
    for i, length in enumerate(lengths):
        if length not in (3, 4, 6, 8, 10, 12) or width not in (1, 2):
            raise ValueError("Use 1 or 2 wide plates with a length of 3, 4, 6, 8, 10 or 12.")
        left = x + width * i
        color = colors[i % len(colors)]
        p(left, z, width, length, h, frame)
        if length > 3:
            t(left, z, width, length - 3, h + 1, color)
        q(50950 if width == 1 else 24309, left, z + length - 3, h + 1, color, 180)


def seat(m, part, color, x, z, h, socket=0, a=0):
    """Position any measured downward socket on the stud at a chosen cell."""
    if not hasattr(m, "_joints"):
        import json

        with open("refs/joints.json") as stream:
            m._joints = json.load(stream)
    try:
        site = m._joints[str(part) + ".dat"]["socket"][socket]
    except (KeyError, IndexError) as exc:
        raise ValueError("Choose a measured part and listed socket.") from exc
    if site[3:] != [0, 1, 0]:
        raise ValueError("Use a downward socket for seat or use m.snap for a side face.")
    turn = ry(a)
    dx, dy, dz = apply(turn, site[:3])
    return m.add(part, color, 20 * x + 10 - dx, -8 * h - dy, 20 * z + 10 - dz, turn)
