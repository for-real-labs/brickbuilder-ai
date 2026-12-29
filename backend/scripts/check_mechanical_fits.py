"""Offline fixture construction for fixed pin, axle, clip and ball poses (LDraw units)."""

from itertools import permutations, product

import numpy as np

from pip_agent.seats import FRAMES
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


# Coaxial pairs in the catalog, with the tire centered on the rim.
TIRES = {
    "56904": ("30699", "56898", "70490"),
    "55982": ("89201", "92402"),
    "55981": ("89201", "92402"),
    "15038": ("44771", "56907", "54120"),
    "88517": ("88516", "11957", "67140"),
    "23800": ("23799",),
    "42610": ("50951", "92409"),
    "74967": ("30028b",),
    "4185": ("2815",),
    "6014b": ("56890", "87697"),
    "50862": ("50861",),
    "66727": ("61254",),
    "3464b": ("87414", "59895"),
}


# Axial centering and test travel depend on the recessed tire bead.
# 6014bc02 and 6014bc03 use the same offset but have different flange clearances.
TIRE_OFFSETS = {"15038": -3, "66727": -3, "6014b": -6}
BEAD_TRAVEL = {"30028b": 1, "50861": 6, "56890": 2, "87697": 5, "50951": 4}


# Host, direction of removal, axis of the retaining tabs, and their projection.
PANES = {
    "57895": ("57894", Z, 1, 1.0),
    "51266": ("51239", Z, 1, 0.75),
    "4034": ("6556", Z, 0, 1.0),
    "60601": ("60592", -Z, 1, 1.0),
    "38320": ("60592", -Z, 1, 0.5),
    "2494": ("2493b", Z, 1, 1.0),
    "60603": ("60598", -Z, 0, 1.0),
}


def recessed_mounts(number):
    """Search from the hub or grip center when the modeled port ends inside the part."""
    # For short pins, use the accessory shoulder instead of the tip.
    if number in {"18853", "96491"}:
        height = -8 if number == "18853" else -9
        yield pose("small_pin", "20482", height * Y, np.eye(3, dtype=int), -Y)
    if number in {"52730", "92906"}:
        yield pose("axle", "32064a", [0, 10, 30], np.eye(3, dtype=int), Z)
    if number == "32494":
        # The spindle bore starts 50 LDU from the joint center.
        for r in rotations(-Z, X):
            yield pose("axle_hole", "3705", 70 * X, r, X)
    if number == "2852":
        # A round bearing on the axle can rotate freely.
        for r in rotations(Z, X):
            yield pose("bearing", "3705", 30 * X, r, X)
    if number == "95344":
        # The raised bucket handle is centered at y=-17.5.
        for r in rotations(X, Z):
            entry = pose("snap_clip", "15712", [0, -6, -2], r, -Y)
            entry["offset"] = (17.5 * (r @ Y) - 6 * Y - 2 * Z).tolist()
            yield entry
    if number == "32209":
        # Stop face x=-27 seats against the near wall z=-10.
        yield pose("axle", "32064a", [0, 10, 17], rotations(X, Z)[0], -Z)
    if number == "2736":
        # The shoulder of this short tow ball axle sits on the outer brick face.
        for r in rotations(X, -Z):
            yield pose("axle", "32064a", 10 * (Y + Z), r, Z)
    if number in {"11302", "32474", "53585", "42610", "6041"}:
        axis = Z if number in {"42610", "6041"} else Y
        for sign in (1, -1):
            for r in rotations(sign * axis, X):
                yield pose("axle_hole", "3705", 30 * X, r, X)
    # Offsets in the bar frame. Some hubs have different recesses on either face.
    bores = {
        "2586": (Y, 79, 0),
        "30261": (-Y, 75, 0),
        "30554b": (Y, 85, 0),
        "6014b": (-Z, 78, 0),
        "3873": (Y, 84, -5),
        "30259a": (Y, 80, 0),
        "4489b": (Z, 79, 0),
        "59230": (-X, 75, 0),
        "93594": (-Z, 84, 0),
        "74967": (-Z, 86, 0),
        "4624": (-Z, 84, 0),
    }
    if number in bores:
        axis, height, depth = bores[number]
        for r in rotations(axis, Y):
            yield pose("bar_socket", "30374", height * Y + depth * Z, r, Y)
    if number == "50862":
        for r in rotations(-Z, Y):
            yield pose("small_pin", "20482", -18 * Y, r, -Y)
    if number in {"30089b", "6936"}:
        # Off-center camera socket and tap spout. Preserve fractional datums.
        if number == "30089b":
            entry = pose("bar_socket", "30374", Y * 83, np.diag([1, -1, -1]), Y)
            entry["offset"] = [-5.8, 83, 7]
        else:
            entry = pose("bar_stem", "3062b", -21 * Y, rotations(-Z, Y)[0], -Y)
            entry["offset"] = [0, -21, 14.2]
        yield entry
    if number == "95673":
        for r in rotations(Y, Z):
            yield pose("snap_clip", "15712", -6 * Y - 5 * Z, r, -Y)
    if number in {"24085", "44359"}:
        height, axis = (40, Y) if number == "24085" else (28, -Y)
        for r in rotations(axis, Y):
            yield pose("stud_socket", "3024", -height * Y, r, -Y)


# Host, sphere center, radius, installed radial allowance (LDU).
# Only these measured pairs use the flexible socket check.
SNAP_SOCKETS = {
    "2739a": ("2736", -12 * X, 8, 0.1),
    "32293": ("2736", -12 * X, 8, 0.1),
    "90609": ("53585", 0 * X, 12.81, 0.5),
    "90611": ("53585", 0 * X, 12.81, 0.5),
    "90612": ("53585", 0 * X, 12.81, 0.5),
}


def socket_poses(number):
    host, center, _, _ = SNAP_SOCKETS[number]
    if host == "2736":
        for rotation in rotations(Y, X):
            yield pose("snap_socket", host, center, rotation, -X)
    else:
        depth = 30 if number == "90611" else 40
        yield pose("snap_socket", host, -depth * Z, np.eye(3, dtype=int), -Z)


def socket_envelope(number, host, inserting=False):
    """Approximate jaw flex as radial clearance on the mating shell only."""
    _, center, radius, seated = SNAP_SOCKETS[number]
    clearance = 0.8 if inserting else seated
    result = host.copy()
    distances = np.linalg.norm(host - center, axis=2)
    shell = (distances >= radius - 0.65) & (distances <= radius + 0.01)
    result[shell] -= (result[shell] - center) * (clearance / radius)
    return result


def friction_pins(number):
    if number == "30647":
        # Both pins align with the outer bores on the same 1 x 4 brick.
        for r in rotations(Y, -Z):
            if abs(r[0, 2]) == 1:
                yield pose("dual_pin", "3701", [0, 10, 10], r, Z)
    if number == "24204":
        for r in rotations(Z, Z):
            yield pose("ribbed_pin", "6541", [0, 10, -10], r, Z)
    if number == "24375":
        for z in (0, 20, -20):
            for normal in (Y, -Y):
                for r in rotations(Y, normal):
                    yield pose("tread_pin", "32017", z * Z - 5 * normal, r, -normal)


def candidates(number):
    yield from friction_pins(number)
    if number == "3742":
        # This hollow flower stud is built from cylinders, without a stud primitive.
        yield pose("top_stud", "3710", [30, 8, 0], np.eye(3, dtype=int), Y)
    if number == "92590":
        yield pose("collar", "3062b", [0, 0, 0], np.eye(3, dtype=int), -Y)
    if number == "18948":
        yield pose("axle_hole", "3705", 52 * X, rotations(Z, X)[0], X)
    if number in {"18947", "6539"}:
        host = "18948" if number == "18947" else "26287"
        for d in (Z, -Z):
            offset = -11 * Z if number == "18947" else 0 * Z
            yield pose("sleeve", host, offset, np.eye(3, dtype=int), d)
    if number == "2851":
        yield pose("piston", "2850b", 24 * Y, np.eye(3, dtype=int), -Y)
    if number == "2854":
        yield pose("axle_hole", "3705", [40, 10, 0], rotations(Z, X)[0], X)
    if number == "50923":
        for r in rotations(Y, X):
            yield pose("axle_hole", "3705", 30 * X, r, X)
    if number == "4593":
        yield pose("lever", "4592", -2 * Y, np.eye(3, dtype=int), -Y)
    if number in SNAP_SOCKETS:
        yield from socket_poses(number)
    # Guided translation in rails, with no flex allowed during insertion.
    if number == "3429":  # Raised forks in LDraw assembly 3430c02-f1
        yield pose("slide", "3430", [0, -104, -56], np.eye(3, dtype=int), Y)
    if number == "4536":  # Upper drawer
        yield pose("slide", "92410", [0, 4, 0], np.eye(3, dtype=int), -Z)
    yield from recessed_mounts(number)
    if number in PANES:
        host, pull, _, _ = PANES[number]
        entry = pose("pane", host, [0, 0, 0], np.eye(3, dtype=int), pull)
        # Opening panes use the shared frame datum. Fixed inserts are
        # centered at the frame origin in the assembled LDraw geometry.
        if number in {"57895", "51266", "60603"}:
            entry["offset"] = list(FRAMES[host][number])
        yield entry
    if number == "gds-90100":
        # Slightly uneven paws extend past the stud datum.
        entry = pose("stud_socket", "3024", [0, 0, 0], np.eye(3, dtype=int), -Y)
        entry["offset"] = [0, -0.125, 0]
        yield entry
    for rim, tires in TIRES.items():
        if number in tires:
            for direction in (Z, -Z):
                offset = TIRE_OFFSETS.get(rim, 0)
                yield pose("tire", rim, Z * offset, np.eye(3, dtype=int), direction)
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
    # Several gear hubs are modeled directly without an axle-hole primitive.
    if number in {"3648", "32198", "4019", "32269", "6589", "55981"}:
        for r in rotations(Z, X):
            yield pose("axle_hole", "3705", X * 28, r, X)
    if number == "65414":
        yield pose("axle_hole", "3705", X * 30, rotations(Z, X)[0], X)
    if number == "gds-m235":
        yield pose("axle_hole", "3705", X * 28, rotations(-Y, X)[0], X)
    yield from cylindrical_poses(row)
    yield from stud_poses(row)
    yield from accessory_poses(row)
    yield from small_pins(row)
    yield from snap_poses(row)
    # Sculpted handles whose LDraw meshes omit the cylinder primitive.
    if number in {"93559", "gds-m182"}:
        z = 24 if number == "93559" else 1
        yield pose("snap_clip", "15712", -6 * Y + z * Z, rotations(Y, Z)[0], -Y)
    if number == "88704":
        yield pose("bar_stem", "3062b", Y * 0, np.eye(3, dtype=int), -Y)


def snap_poses(row):
    """Side-load a handle when the sculpted ends block sliding through a clip."""
    for inside, x, y, z, a, b, c, length, radius in row.get("cylinders", []):
        if inside or abs(radius - 4) > 0.02 or length < 8:
            continue
        axis = np.array([a, b, c])
        for r in rotations(axis, Z):
            center = r @ [x, y, z] + Z * length / 2
            if np.max(abs(center[:2] - center[:2].round())) < 0.01:
                yield pose("snap_clip", "15712", -6 * Y - center.round(), r, -Y)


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
            # Require an unbroken full or half-width Technic bore, including both lips.
            for inside, *c in row.get("cylinders", []):
                if not inside or c[-2:] not in ([16, 6], [6, 6]) or abs(np.dot(c[3:6], axis)) != 1:
                    continue
                # LDraw references either the center of the bore or one of its mouths.
                half = int(c[-2] / 2) + 2
                center = c[:3] + (half - 2) * np.array(c[3:6])
                if not any(
                    np.array_equal(center, pos + delta * axis) for delta in (0, half, -half)
                ):
                    continue
                for sign in (1, -1):
                    for r in rotations(axis * sign, X):
                        yield pose("pin_hole", "3673", half * X - r @ center, r, X)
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
    target = chain[0] if chain else None
    height = 6 if target and mechanical.registry()[target]["kind"] == "tire" else 4
    footing = base + 24 * height * Y + 10 * X + 50 * Z
    pillar = "3005"
    if target in {"54120", "67140"}:
        # Offset a two-stud pier behind the wide tire. A centered pier
        # intersects the tread and a single-stud cantilever is too weak.
        base = base + 10 * X - 10 * Z
        model.append(ldraw.Instance("3022", 0, base, ldraw.IDENTITY))
        base = base + 8 * Y - 10 * Z
        footing = footing + 8 * Y - 20 * Z
        pillar = "3004"
    for step in range(height):
        # A round neck clears the braid extending below the head.
        support = "3062b" if target == "59363" and step == 0 else pillar
        model.append(ldraw.Instance(support, 0, base + 24 * step * Y, ldraw.IDENTITY))
    # The curved gear rack needs the long axis across its overhang.
    if target == "24121":
        footing = footing - 40 * Z
    rotation = parts.rotation("F" if target == "24121" else "R")
    model.append(ldraw.Instance("92438", 0, footing, rotation))
    return model


def seated_tire(number, mesh):
    """Keep the outer tread fixed while allowing slight radial bead preload."""
    # Concentric references 4185ac01, 88517c01 and 88517c02.
    allowance = {"2815": 0.3, "11957": 0.1, "67140": 0.25, "30028b": 0.05}.get(number, 0)
    if allowance:
        radius = np.linalg.norm(mesh[:, :, :2], axis=2)
        bead = 30 if number == "2815" else radius.min()
        weight = np.clip((radius.max() - radius) / (radius.max() - bead), 0, 1)
        mesh[:, :, :2] *= (1 + allowance * weight / radius)[:, :, None]


def bearing_surfaces(number, entry, moving, host):
    """Bound radial interference at measured sliding interfaces, in LDU."""
    if number == "2851" and entry["host"] == "2850b":
        # The piston and cylinder both have nominal radius 12.
        moving[:, :, ::2] *= 0.999
    if number in {"2854", "50923"} and entry["host"] == "3705":
        # The crank and liftarm use the older axlehol4 primitive. Limit
        # the allowance to 0.03 and 0.18 on the 6 LDU shaft respectively.
        host[:, :, 1:] *= 0.995 if number == "2854" else 0.97


def clear(number, entry):
    """Sweep rigid mounts. Model flex only for specific matched interfaces."""
    r = np.reshape(entry["rotation"], (3, 3))
    a = ldraw.geometry(number).faces @ r.T + entry["offset"]
    b = ldraw.geometry(entry["host"]).faces.astype(float)
    d = np.array(entry["pull"], float)
    kind = entry["kind"]
    bearing_surfaces(number, entry, a, b)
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
    if kind in ("stud_socket", "bar_socket", "clip", "snap_clip", "bar_stem"):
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
        for y in levels:
            segments = (cross_section(sections, y) - center) * scale
            if kind in ("bar_stem", "clip", "snap_clip"):
                # An internal bore in a male shaft does not touch the receiver.
                # Keep the complete mesh for both sweep and resistance tests.
                segments = segments[~(np.linalg.norm(segments, axis=2) < 5.5).all(1)]
            if not surrounds(segments, (0, 0)):
                return False
    if kind in {"dual_pin", "ribbed_pin", "tread_pin"}:
        if not any(
            all(entry[key] == value for key, value in expected.items())
            for expected in friction_pins(number)
        ):
            return False
        # Express the three split-pin profiles in their own shaft frame.
        # Keep all shell material outside the pin unchanged.
        if kind == "tread_pin":
            local = (a - entry["offset"]) @ r
            xy = local[:, :, ::2]
            inside = local[:, :, 1] > 0.01
            centers, limit = [(0, 0)], 5.85
        else:
            xy = a[:, :, :2]
            inside = a[:, :, 2] < 9.99
            centers = [(-20, 10), (20, 10)] if kind == "dual_pin" else [(0, 10)]
            limit = 5.95 if kind == "dual_pin" else 5.6
        for origin in centers:
            radial = xy - origin
            radius = np.linalg.norm(radial, axis=2)
            mask = inside & (radius < 7) & (radius > limit)
            xy[mask] = origin + radial[mask] * (limit / radius[mask, None])
        if kind == "tread_pin":
            a = local @ r.T + entry["offset"]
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
    if kind == "lever":
        # 4592 jaw pivots are at y=-2. Allow each jaw to spread by
        # one LDU at entry, leaving the stud and relaxed seat unchanged.
        if number != "4593" or entry["host"] != "4592":
            return False
        if check(a.ctypes.data, len(a), b.ctypes.data, len(b), 0, 0, None) == 2:
            return False
        b[:, :, 0] += np.sign(b[:, :, 0]) * np.clip((2 - b[:, :, 1]) / 2, 0, 1)
    if kind == "snap_socket":
        if number not in SNAP_SOCKETS or not any(
            all(entry[key] == value for key, value in expected.items())
            for expected in socket_poses(number)
        ):
            return False
        seated = socket_envelope(number, b)
        if check(a.ctypes.data, len(a), seated.ctypes.data, len(seated), 0, 0, None) == 2:
            return False
        b = socket_envelope(number, b, inserting=True)
    if kind == "pane":
        # Check installed clearance before flexing the protruding tabs.
        host, pull, axis, projection = PANES[number]
        if host != entry["host"] or not np.array_equal(d, pull):
            return False
        if host == "60592":
            # The 5 LDU circular receivers meet square-ended pivot tabs.
            # Model 0.2 LDU edge compression at those two tabs only.
            tabs = ((a[:, :, 1] < 4.01) | (a[:, :, 1] > 38.99)) & (abs(a[:, :, 0]) <= 2.01)
            a[:, :, 2][tabs] += 0.2 * np.sign(-5 - a[:, :, 2][tabs])
        if check(a.ctypes.data, len(a), b.ctypes.data, len(b), 0, 0, None) == 2:
            return False
        edge = a[:, :, axis]
        np.clip(edge, edge.min() + projection, edge.max() - projection, out=edge)
    if kind == "tire":
        if number not in TIRES.get(entry["host"], ()):
            return False
        # Require installed clearance, axial stops and transverse engagement.
        seated_tire(number, a)
        if check(a.ctypes.data, len(a), b.ctypes.data, len(b), 0, 0, None) == 2:
            return False
        stop = BEAD_TRAVEL.get(number, 4 if entry["host"] == "15038" else 3)
        for shift in (-stop, stop):
            moved = np.ascontiguousarray(a + shift * Z)
            if check(moved.ctypes.data, len(moved), b.ctypes.data, len(b), 0, 0, None) != 2:
                return False
        radius = np.linalg.norm(a[:, :, :2], axis=2)
        flange = np.linalg.norm(b[:, :, :2], axis=2).max()
        # Small 42610c02 assembly has a 12 LDU bore and a 14 LDU flange.
        # Scale the insertion gap with the rim. Keep the same 18% flex limit.
        gap = {"42610": 0.1, "4185": 0.3}.get(entry["host"], 0.25)
        stretch = max(1, (flange + gap) / radius.min())
        if stretch > 1.18:
            # On these small grooved rims the inner rib rides over a flange.
            # Limit global expansion to 18% and compress only the rib during
            # entry. Preserve radial ordering and at least 75% wall thickness.
            if number not in {"59895", "92409", "30028b"}:
                return False
            depth = flange + gap - radius.min() * 1.18
            if depth > 0.25 * (radius.max() - radius.min()):
                return False
            weight = (radius.max() - radius) / (radius.max() - radius.min())
            a[:, :, :2] *= (1.18 + depth * weight / radius)[:, :, None]
        else:
            a[:, :, :2] *= stretch
    if kind == "snap_clip":
        # Require an unmodified static fit. The 15712 mouth narrows to
        # +/-3.696. Flex each jaw by at most 0.32 LDU during entry only.
        if check(a.ctypes.data, len(a), b.ctypes.data, len(b), 0, 0, None) == 2:
            return False
        b[:, :, 0] += np.sign(b[:, :, 0]) * (b[:, :, 1] < -6.01) * 0.32
    return all(
        check(a.ctypes.data, len(a), b.ctypes.data, len(b), 0, 0, ray) != 2
        for ray in (None, d.ctypes.data)
    )


def engaged(number, entry):
    """A floating or oversized opening also clears a sweep. Require transverse resistance."""
    r = np.reshape(entry["rotation"], (3, 3))
    mesh = ldraw.geometry(number).faces @ r.T + entry["offset"]
    host = ldraw.geometry(entry["host"]).faces.astype(float, order="C")
    check = contact._checker()
    bearing_surfaces(number, entry, mesh, host)
    if entry["kind"] == "snap_socket":
        host = socket_envelope(number, host)
    if entry["kind"] == "tire":
        seated_tire(number, mesh)
    for axis in np.eye(3):
        # A side-loaded bar resists displacement across its shaft, not along it.
        if axis @ (Z if entry["kind"] == "snap_clip" else entry["pull"]):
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
