"""Part preferences that require an assembly or an exposed underside."""

from dataclasses import replace

import numpy as np

from . import ldraw, parts

WHEELS = {"3700": 0, "15413": 48, "41897": 56, "18976": 0, "18977": 0, "24308a": 0}
INVERTED = {"35459", "13547", "24201", "32803"}
ROOTS = {
    "3938": "3937",
    "3679": "3680",
    "60607": "60594",
    "60470a": "48336",
    "44567b": "60471",
    "14418": "14417",
}
FIXED = {"60470a": "F", "60471": "B", "44567b": "B"}
GUIDANCE = {
    "43898": "side dish with 4073 on 87087, leave a free side",
    "87747": "side blade with 24866 and 87087, leave a free side",
    "3937": "paired with hinge lid 3938 at 30 degrees",
    "3680": "complete 2x2 turntable with top 3679",
    "60594": "frame with both lattice panes 60607",
    "60470a": "twin clips with 48336 handle, F only, leave clearance under the leaf",
    "60471": "locking hinge with 44567b leaf, B only",
    "44567b": "locking leaf with 60471 base, B only",
    "14418": "socket with 14417 ball, leave room beyond the edge",
    "14417": "side ball with 14418 socket, leave room beyond the edge",
    "22890": "end ball with 14418 socket, leave room beyond the edge",
    **dict.fromkeys(
        WHEELS,
        "complete wheel on a raised 3700 bearing, L or R only, allow side and ground clearance",
    ),
    **dict.fromkeys(INVERTED, "hang under an exposed socket at x,z,y using a top stud"),
    "3938": "via hinge base 3937 at 30 degrees",
    "3679": "via turntable base 3680",
    "60607": "paired panes with 60594 frame",
}


def build(number, xyz, color, facing, section, seat):
    if number in FIXED and facing != FIXED[number]:
        raise ValueError(f"Mount {number} requires {FIXED[number]}")
    if number in {"87747", "43898"}:
        if seat != 1:
            raise ValueError("No such side accessory seat")
        layer = parts.facade(
            0,
            0,
            0,
            facing,
            parts.match("87087", color),
            "claw" if number == "87747" else "lens",
            color,
            color,
            color,
            section,
        )
        return [replace(p, xyz=p.xyz + xyz) for p in layer]
    rot = parts.rotation(facing)
    if number in INVERTED:
        studs = sorted(parts.profile(number).studs, key=lambda s: s[1])
        if not 1 <= seat <= len(studs):
            raise ValueError("No such upper stud")
        return [
            ldraw.Instance(number, color, xyz - rot @ studs[seat - 1][:3], rot, section)
        ]
    if number in WHEELS:
        if facing not in ("L", "R"):
            raise ValueError("Wheel direction must be L or R")
        root = "3700"
    else:
        root = ROOTS.get(number, number)
    sockets = parts.profile(root).sockets
    if not 1 <= seat <= len(sockets):
        raise ValueError("No such adapter seat")
    base = ldraw.Instance(
        root, parts.match(root, color), xyz - rot @ sockets[seat - 1], rot, section
    )
    if number in WHEELS:
        pieces = parts.wheel_parts(base, facing, color, WHEELS[number])
    elif root == "60594":
        pieces = parts.lattice_panes(base, color)
    elif root == "3680":
        pieces = [replace(base, part="3679", color=parts.match("3679", color))]
    elif root == "60471":
        pieces = [parts.locking_leaf(base)]
    elif root == "48336":
        pieces = [parts.clipped_leaf(base, 30)]
    elif root in parts.BALLS:
        pivot = base.xyz + rot @ parts.BALLS[root]
        # Match the panel jig with a straight socket, extending upwards.
        turn = rot @ parts.rotation("L" if root == "14417" else "B")
        # Local Y points along the ball stem. Local X points down.
        frame = np.column_stack((np.array([0, 1, 0]), turn[:, 0], -turn[:, 2]))
        pieces = [
            ldraw.Instance(
                "14418",
                parts.match("14418", color),
                pivot - frame @ parts.SOCKET_CENTER,
                frame,
                section,
            )
        ]
    else:
        lid = (
            parts.roof_lid(base, facing, 30)
            if facing in ("L", "R")
            else parts.pivot_lid(base, 30 if facing == "B" else -30)
        )
        pieces = [lid]
    # Keep the requested piece last for preference reporting. The planner
    # independently determines insertion order, including the axle and tire.
    if root == number:
        return [*pieces, base]
    target = next(p for p in pieces if p.part == number)
    return [base, *[p for p in pieces if p is not target], replace(target, color=color)]


def host(number, additions):
    """Return the mating part, which need not be the preceding item in a kit."""
    if number in INVERTED:
        return "socket"
    if number == "87747":
        return "24866"
    if number == "43898":
        return "4073"
    if number in {"3937", "3680", "60594", "3700", "60471", *parts.BALLS}:
        return "stud"
    if number in WHEELS:
        return {
            "15413": "56145",
            "41897": "56908",
            "18976": "3749",
            "18977": "18976",
            "24308a": "18976",
        }[number]
    if number == "60607":
        return "60594"
    return additions[-2].part if len(additions) > 1 else "stud"
