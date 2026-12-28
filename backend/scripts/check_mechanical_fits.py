"""Offline fixture construction for fixed pin, axle, clip and ball poses (LDraw units)."""

from itertools import permutations, product

import numpy as np

from pip_premium_chatgpt.engine import backfill, contact, ldraw, mechanical, parts
from scripts.backfill_workshop_profiles import cross_section, surrounds

Z = np.array([0, 0, 1])
X = np.array([1, 0, 0])
Y = np.array([0, 1, 0])
ROTATIONS = [
    r
    for axes in permutations(np.eye(3, dtype=int))
    for signs in product((1, -1), repeat=3)
    if np.linalg.det(r := np.array(axes) * signs) > 0
]
# A single exposed end on each reference shaft. Offsets and directions below
# are in the receiver's own frame, never the world frame.
REFERENCE = {
    "3673": ("pin", "6541", [0, 10, 10], X, Z),
    "4274": ("pin", "6541", [0, 10, 10], X, Z),
    "3705": ("axle", "32064a", [0, 10, 10], X, Z),
    "30374": ("clip", "15712", [0, -6, -20], Y, Z),
    "22484": ("clip", "15712", [0, -6, -10], Z, -Z),
}


def pose(kind, host, offset, rotation, pull):
    return {
        "kind": kind,
        "host": host,
        "offset": np.asarray(offset, dtype=int).tolist(),
        "rotation": rotation.flatten().tolist(),
        "pull": pull.tolist(),
    }


def rotations(axis, target):
    return [r for r in ROTATIONS if np.array_equal(r @ axis, target)]


def candidates(number):
    row = backfill.measurements()[number]
    if number in REFERENCE:
        kind, host, offset, axis, pull = REFERENCE[number]
        yield pose(kind, host, offset, rotations(axis, Z)[0], pull)
        return
    for tag, *values in row.get("primitives", []):
        if tag in ("joint8socket1", "joint8socket2"):
            # The socket's open face points along its local -Z toward the stem.
            r = np.diag([-1, 1, -1]) @ np.array(values[3:], int).reshape(3, 3).T
            yield pose("ball", "22484", -10 * Z - r @ values[:3], r, -Z)
            return
    yield from technic_poses(row)
    yield from cylindrical_poses(row)
    yield from stud_poses(row)
    yield from accessory_poses(row)
    yield from small_pins(row)


def small_pins(row):
    """The center bore of 20482 takes a 4 LDU diameter accessory pin."""
    for inside, x, y, z, a, b, c, length, radius in row.get("cylinders", []):
        if inside or radius != 2 or length < 4:
            continue
        axis = np.array([a, b, c])
        for sign in (1, -1):
            pos = np.array([x, y, z]) + (length * axis if sign < 0 else 0)
            for r in rotations(sign * axis, -Y):
                shoulder = pos + sign * axis * min(length, 7)
                if np.allclose(shoulder, shoulder.round(), atol=0.001):
                    yield pose(
                        "small_pin", "20482", -8 * Y - r @ shoulder.round(), r, -Y
                    )


def accessory_poses(row):
    """Round supports clear skirts. Test both ends of handles in a hollow stud."""
    for item in cylindrical_poses(row):
        if item["kind"] == "stud_socket":
            if row["name"].startswith(("Figure, Hair", "Figure, Headgear")):
                yield {**item, "host": "3626b"}
            yield {**item, "host": "3062b"}
    for inside, x, y, z, a, b, c, length, radius in row.get("cylinders", []):
        if inside or radius != 4 or length < 6:
            continue
        axis = np.array([a, b, c])
        for sign in (1, -1):
            start = np.array([x, y, z]) + (length * axis if sign < 0 else 0)
            if not np.array_equal(start, np.rint(start)):
                continue
            for r in rotations(sign * axis, -Y):
                for depth in sorted({min(12, int(length)), 6}, reverse=True):
                    yield pose("bar_stem", "3062b", (depth - 4) * Y - r @ start, r, -Y)
    # Some molded accessories have a recessed head socket around their origin.
    for height in range(-8, 33):
        if row["bounds"][0][1] + 4 <= height <= row["bounds"][1][1]:
            yield pose("stud_socket", "3062b", -height * Y, np.eye(3, dtype=int), -Y)

    yield from recessed_poses(row)


def recessed_poses(row):
    """Test grid-aligned openings behind chamfers and insets on other faces."""
    identity = np.eye(3, dtype=int)
    for inside, x, y, z, a, b, c, length, radius in row.get("cylinders", []):
        axis = np.rint([a, b, c]).astype(int)
        if np.linalg.norm(axis) != 1 or not np.allclose(axis, [a, b, c], atol=0.001):
            continue
        for sign in (1, -1):
            start = np.array([x, y, z]) + (length * axis if sign < 0 else 0)
            if np.linalg.norm(np.cross(axis, start - start.round())) > 0.01:
                continue
            pos = start.round()
            if inside and abs(radius - 6) < 0.01 and length >= 3:
                r = rotations(sign * axis, -Y)[0]
                for h in (0, -1, 1):
                    yield pose("stud_socket", "3062b", h * Y - r @ pos, r, -Y)
            if inside and abs(radius - 4) < 0.01 and length >= 4:
                for r in rotations(sign * axis, Y):
                    yield pose("bar_socket", "30374", 76 * Y - r @ pos, r, Y)
            if not inside and abs(radius - 4) < 0.01 and length >= 4:
                r = rotations(sign * axis, -Y)[0]
                for h in (0, 2, 4, 6, 8, 10, 12):
                    if h + 4 <= length + 0.5:
                        yield pose("bar_stem", "3062b", h * Y - r @ pos, r, -Y)
    # Underside tubes, recessed lips, and narrow sills at integral grid positions.
    lo, hi = np.array(row["bounds"])
    y = round(hi[1])
    if abs(hi[1] - y) > 0.1:
        return
    for x in range(int(np.ceil((lo[0] + 5) / 10)) * 10, int(hi[0] - 5) + 1, 10):
        for z in range(int(np.ceil((lo[2] + 5) / 10)) * 10, int(hi[2] - 5) + 1, 10):
            yield pose("stud_socket", "3062b", [-x, -y, -z], identity, -Y)


def technic_poses(row):
    ports = sorted(row.get("ports", []), key=lambda t: np.linalg.norm(t[1:4]))
    for kind, *data in ports:
        pos, axis, length = np.array(data[:3]), np.array(data[3:6]), data[6]
        if not np.array_equal(pos, np.rint(pos)):
            continue
        if kind == "pin_hole":
            # Require an unbroken full-width Technic bore, including both lips.
            for inside, *c in row.get("cylinders", []):
                if not inside or c[-2:] != [16, 6] or abs(np.dot(c[3:6], axis)) != 1:
                    continue
                # LDraw references either the center of the bore or one of its mouths.
                center = c[:3] + 8 * np.array(c[3:6])
                if not any(
                    np.array_equal(center, pos + delta * axis) for delta in (0, 10, -10)
                ):
                    continue
                for sign in (1, -1):
                    for r in rotations(axis * sign, X):
                        yield pose("pin_hole", "3673", 10 * X - r @ center, r, X)
                        # The outward half of the 3L pin points along local -X.
                        yield pose("pin_hole", "32556", -20 * X - r @ center, r, -X)
        if kind == "axle_hole" and length >= 8:
            for sign in (1, -1):
                start = pos if sign == 1 else pos + length * axis
                if np.array_equal(start, np.rint(start)):
                    for r in rotations(axis * sign, X):
                        for depth in sorted(
                            {min(36, int(length)), min(16, int(length))}, reverse=True
                        ):
                            yield pose(
                                "axle_hole", "3705", (40 - depth) * X - r @ start, r, X
                            )
                    for r in rotations(axis * sign, -X):
                        depth = min(36, int(length))
                        yield pose(
                            "axle_hole", "3706", (depth - 60) * X - r @ start, r, -X
                        )
        if kind == "axle" and length >= 20 and length == round(length):
            for sign in (1, -1):
                start = pos if sign == 1 else pos + length * axis
                for r in rotations(axis * sign, Z):
                    yield pose("axle", "32064a", 10 * Y - 10 * Z - r @ start, r, Z)
        if kind == "pin":
            # A shoulder datum alone does not establish the length of a pin.
            for r in rotations(axis, Z):
                if pin_shaft(row, pos, axis):
                    yield pose("pin", "6541", 10 * Y + 10 * Z - r @ pos, r, Z)


def cylindrical_poses(row):
    for inside, x, y, z, a, b, c, length, radius in row.get("cylinders", []):
        if radius not in (4, 6) or length < (4 if inside else 8):
            continue
        pos = np.array([x, y, z])
        axis = np.array([a, b, c])
        if not np.array_equal(pos, np.rint(pos)):
            continue
        for sign in (1, -1):
            start = pos if sign == 1 else pos + axis * length
            if not np.array_equal(start, np.rint(start)):
                continue
            if inside and radius == 6:
                for r in rotations(axis * sign, -Y):
                    yield pose("stud_socket", "3024", -r @ start, r, -Y)
            elif radius == 6:
                continue
            elif inside:
                for r in rotations(axis * sign, Y):
                    yield pose(
                        "bar_socket",
                        "30374",
                        (80 - min(10, int(length))) * Y - r @ start,
                        r,
                        Y,
                    )
            else:
                for r in rotations(axis * sign, Z):
                    for inset in sorted({4, int(length / 2)}):
                        yield pose(
                            "clip", "15712", -6 * Y - inset * Z - r @ start, r, Z
                        )


def stud_poses(row):
    for x, y, z in row["socket_candidates"]:
        if all(v == round(v) for v in (x, y, z)):
            yield pose(
                "stud_socket", "3024", -np.array([x, y, z]), np.eye(3, dtype=int), -Y
            )
    # Some LDraw parts have a lower lip than their stud seat. Probe the plate
    # levels below each measured upright stud, then check the full approach.
    for x, y, z, dx, dy, dz in row["studs"]:
        if dy != -1 or (x, y, z) != tuple(np.rint([x, y, z])):
            continue
        for height in range(8, min(192, int(row["bounds"][1][1] - y + 0.01)) + 1, 8):
            yield pose(
                "stud_socket",
                "3024",
                -np.array([x, y + height, z]),
                np.eye(3, dtype=int),
                -Y,
            )
    # A part with an exposed stud can also hang from the far end of a plate.
    for x, y, z, dx, dy, dz in row["studs"]:
        if (x, y, z) != tuple(np.rint([x, y, z])):
            continue
        for r in rotations([dx, dy, dz], -Y):
            yield pose("top_stud", "3710", 30 * X + 8 * Y - r @ [x, y, z], r, Y)


def pin_shaft(row, origin, axis):
    bands = [
        (np.dot(np.array(t[1:4]) - origin, axis), t[-2], np.dot(t[4:7], axis), t[-1])
        for t in row.get("cylinders", [])
        if not t[0]
        and abs(np.dot(t[4:7], axis)) == 1
        and np.linalg.norm(np.cross(t[1:4] - origin, axis)) < 0.01
    ]
    return any(
        min(z, z + l * d) <= -17 and max(z, z + l * d) >= -12 and radius == 6
        for z, l, d, radius in bands
    )


def fixture(number):
    chain = []
    while number in mechanical.registry():
        if number in chain:
            raise ValueError("Cyclic fixture")
        chain.append(number)
        number = mechanical.registry()[number]["host"]
    top = ldraw.Instance(number, min(parts.colors(number)), ldraw.ZERO, ldraw.IDENTITY)
    model = [top]
    for n in reversed(chain):
        model.append(mechanical.place(model[-1], n, min(parts.colors(n))))
    base = (
        parts.profile(number)
        if number in parts.APPROVED
        else backfill.supported(number)
    ).sockets[0]
    for step in range(4):
        model.append(ldraw.Instance("3005", 0, base + 24 * step * Y, ldraw.IDENTITY))
    # Orient a long, stocked support under the insertion axis.
    model.append(
        ldraw.Instance("92438", 0, base + 96 * Y + 10 * X + 50 * Z, parts.rotation("R"))
    )
    return model


def clear(number, entry):
    """Sweep rigid mounts. Allow compression only of a matched pin lip or Joint-8 ball."""
    r = np.reshape(entry["rotation"], (3, 3))
    a = ldraw.geometry(number).faces @ r.T + entry["offset"]
    b = ldraw.geometry(entry["host"]).faces.astype(float)
    d = np.array(entry["pull"], float)
    kind = entry["kind"]
    if kind == "top_stud":
        # All material entering the underside must fit a real socket.
        # Additional studs outside the plate may overhang its far end.
        host = parts.profile(entry["host"])
        pts = a.reshape(-1, 3)
        within = np.all((pts[:, ::2] >= host.low[::2]) & (pts[:, ::2] <= host.high[::2]), axis=1)
        tips = pts[(pts[:, 1] < 7.995) & within]
        if not len(tips) or tips[:, 1].min() < 3.995:
            return False
        offsets = tips[:, None, ::2] - host.sockets[:, ::2]
        if np.linalg.norm(offsets, axis=2).min(axis=1).max() > 6.01:
            return False
    if kind in ("stud_socket", "bar_socket", "clip", "bar_stem"):
        # A lone decorative arc cannot establish clutch. Require distributed
        # contacts in two sections of the actual mating span.
        if kind == "stud_socket":
            sections, levels, center, scale = a, (-1.37, -3.13), [0, 0], 1
        elif kind == "bar_stem":
            sections, levels, center, scale = a, (-1.37, -3.13), [0, 0], 1.5
        elif kind == "bar_socket":
            sections, levels, center, scale = a, (78.63, 76.87), [0, 0], 1.5
        else:
            sections, levels, center, scale = (
                a[:, :, [0, 2, 1]],
                (-3.13, 3.13),
                [0, -6],
                1.5,
            )
        if not all(
            surrounds((cross_section(sections, y) - center) * scale, (0, 0))
            for y in levels
        ):
            return False
    if kind == "pin":
        # The protruding collar contracts through the standard 12 LDU bore.
        inside = (np.linalg.norm(a[:, :, :2] - [0, 10], axis=2) <= 6.6) & (
            a[:, :, 2] <= -7.99
        )
        a = a[~inside.all(1)]
    elif kind == "pin_hole":
        end = b[:, :, 0] >= 17.99 if entry["host"] == "3673" else b[:, :, 0] <= -27.99
        b = b[~end.all(1)]
    elif kind == "ball":
        b = b[~(np.linalg.norm(b + 10 * Z, axis=2) <= 8.01).all(1)]
    a = np.ascontiguousarray(a, dtype=float)
    b = np.ascontiguousarray(b, dtype=float)
    check = contact._checker()
    return all(
        check(a.ctypes.data, len(a), b.ctypes.data, len(b), 0, 0, ray) != 2
        for ray in (None, d.ctypes.data)
    )


def engaged(number, entry):
    """A floating or oversized opening also clears a sweep. Require transverse resistance."""
    r = np.reshape(entry["rotation"], (3, 3))
    mesh = ldraw.geometry(number).faces @ r.T + entry["offset"]
    host = np.ascontiguousarray(ldraw.geometry(entry["host"]).faces, dtype=float)
    check = contact._checker()
    for axis in np.eye(3):
        if axis @ entry["pull"]:
            continue
        for sign in (-1, 1):
            shifted = np.ascontiguousarray(mesh + sign * axis * 0.75, dtype=float)
            if (
                check(
                    shifted.ctypes.data,
                    len(shifted),
                    host.ctypes.data,
                    len(host),
                    0,
                    0,
                    None,
                )
                != 2
            ):
                return False
    return True
