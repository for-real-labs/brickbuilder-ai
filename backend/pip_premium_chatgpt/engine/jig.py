"""Rigid plate murals and rotating 2x2 turntables mounted on a level or vertical face."""

import math

import numpy as np

from .ldraw import Instance
from .parts import BALLS, DIRS, HINGE_PITCHES, SOCKET_CENTER, locking_leaf, match, standard


def panel(x, z, y, direction, base, degrees, assembly, section):
    if direction == "T":
        # Yaw a complete foliage spray around its stem socket. Only the root
        # occupies the grid. All rotated geometry goes through the ordinary
        # oriented-body, stud, strength and assembly checks.
        if len(assembly) > 5 or any(p.part not in {"2417", "2423", "32607"} for p in assembly):
            raise ValueError("Only a small leaf spray can turn on a branch tip")
        a = math.radians(degrees)
        c, s = math.cos(a), math.sin(a)
        spin = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
        origin = np.array([20 * x, -8 * y, 20 * z])
        return (
            [
                Instance(p.part, p.color, origin + spin @ p.xyz, spin @ p.matrix, section)
                for p in assembly
            ],
            1,
            1,
            1,
        )
    if direction == "C":
        from .parts import CLIP_ROTATIONS, clipped_leaf

        if degrees not in CLIP_ROTATIONS:
            raise ValueError("Use a registered clip hinge angle")
        # A ten-stud wide lid, with two spaced bearings sharing one axis.
        out = []
        for dx in (0, 8):
            handle = standard("48336", x + dx, z, y, base, "F", section)
            out.extend([handle, clipped_leaf(handle, degrees)])
        leaf = out[1]
        for p in assembly:
            pos = leaf.xyz + leaf.matrix @ (p.xyz - [10, 0, 0])
            out.append(
                Instance(p.part, p.color, pos, leaf.matrix @ p.matrix, section + " / " + p.section)
            )
        return out, 10, 1, 1
    if direction == "H":
        from .parts import TILT_ROTATIONS, pivot_lid, rotation

        if degrees not in TILT_ROTATIONS:
            raise ValueError("Use a registered hinge brick angle")
        # Turn the high stop away from the slope. The drawing retains
        # its own x axis, including when the support faces the other way.
        pivot = Instance(
            "3937",
            match("3937", base),
            np.array([x * 20 + 10, -8 * (y + 3), z * 20]),
            rotation("B" if degrees > 0 else "F"),
            section,
        )
        lid = pivot_lid(pivot, degrees)
        out = [pivot, lid]
        for p in assembly:
            pos = lid.xyz + lid.matrix @ (p.xyz - [10, 0, 0])
            out.append(
                Instance(p.part, p.color, pos, lid.matrix @ p.matrix, section + " / " + p.section)
            )
        return out, 2, 1, 3
    if direction in ("P", "Q"):
        # Rotate the complete side-ball fixture about its pin, preserving the
        # local socket frame and insertion axis for either side of a limb.
        from .parts import rotation

        right = direction == "P"
        frame = rotation("R" if right else "L")
        pieces, _, _, _ = panel(0, 0, 0, "S", base, 180 - degrees if right else degrees - 180, assembly, section)
        origin = np.array([20 * x, -8 * y, 20 * z + 10])
        return [
            Instance(p.part, p.color, origin + frame @ (p.xyz - [10, 0, 0]), frame @ p.matrix, p.section)
            for p in pieces
        ], 1, 2, 1
    if direction in ("S", "E"):
        # Rear-facing ball on the side (S) or end (E) of a horizontal 1x2.
        # Locate the pivot from the actual socket in the drawing. Rotation
        # stays about the ball stem, with zero socket deflection.
        side = direction == "S"
        pin = standard("14417" if side else "22890", x, z, y, base, "B" if side else "L", section)
        seats = [p for p in assembly if p.part == "14418"]
        if len(seats) != 1:
            raise ValueError("Ball panel requires exactly one socket")
        sock = seats[0]
        center = pin.xyz + pin.matrix @ BALLS[pin.part]
        local = sock.xyz + sock.matrix @ SOCKET_CENTER
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        turn = np.array([[c, 0, -s], [s, 0, c], [0, -1, 0]])
        parts = [pin] + [
            Instance(
                p.part,
                p.color,
                center + turn @ (p.xyz - local),
                turn @ p.matrix,
                section + " / " + p.section,
            )
            for p in assembly
        ]
        return parts, (2 if side else 1), (1 if side else 2), 1
    if direction == "J":
        # A pair of 1x2 jumper plates. The sixth argument is the panel's
        # local contact height, allowing the far end to hook below the base.
        if not 0 <= degrees <= 20:
            raise ValueError("Jumper contact height must be 0 to 20 plates")
        pieces = [standard("15573", x, z + i, y, base, "B", section) for i in range(2)]
        anchor = pieces[0].xyz + [0, 8 * degrees, 0]
        for p in assembly:
            pieces.append(
                Instance(p.part, p.color, anchor + p.xyz, p.matrix, section + " / " + p.section)
            )
        return pieces, 2, 2, 1
    if direction == "D":
        if degrees not in HINGE_PITCHES:
            raise ValueError("Rear locking hinges require a 22.5 or 45 degree detent")
        pitch = HINGE_PITCHES[degrees]
        pieces = []
        for offset in (10, 50):
            center = np.array([20 * x + offset, -8 * (y + 1), 20 * z])
            fixed = Instance("60471", match("60471", base), center, np.eye(3), section)
            pieces.extend([fixed, locking_leaf(fixed, degrees)])
        # First four studs at local z=0. Negative z runs down and back.
        anchor = pieces[1].xyz - [10, 0, 0]
        for p in assembly:
            pieces.append(
                Instance(
                    p.part,
                    p.color,
                    anchor + pitch @ p.xyz,
                    pitch @ p.matrix,
                    section + " / " + p.section,
                )
            )
        return pieces, 4, 1, 1
    # Each little panel has its own x,z,height grid. Its pivot is the
    # intersection of the four studs at (0,0), (1,0), (0,1), (1,1).
    pieces = []
    if direction == "U":
        if not degrees:
            raise ValueError("Use a nonzero angle for an upright turntable")
        u = np.array([0, -1, 0])
        frame = np.eye(3)
        anchor = np.array([20 * x + 10, -8 * y, 20 * z + 10])
        w, d, h = 2, 2, 1
    else:
        u = np.asarray(DIRS[direction], float)
        across = np.array([u[2], 0, -u[0]])
        frame = np.array([across, -u, [0, 1, 0]]).T
        w, d, h = (2, 1, 5) if direction in ("F", "B") else (1, 2, 5)
        pieces = [
            standard("32952", x + i * (w - 1), z + i * (d - 1), y, base, direction, section)
            for i in (0, 1)
        ]
        anchor = np.mean([p.xyz for p in pieces], axis=0) + 10 * u + [0, 20, 0]
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    turn = frame @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    if degrees:
        anchor = anchor + 8 * u
        pieces.append(Instance("3680", match("3680", base), anchor, frame, section))
        pieces.append(Instance("3679", 71, anchor, turn, section))
    for p in assembly:
        o = anchor + turn @ (p.xyz - [10, 0, 10])
        pieces.append(Instance(p.part, p.color, o, turn @ p.matrix, section + " / " + p.section))
    return pieces, w, d, h
