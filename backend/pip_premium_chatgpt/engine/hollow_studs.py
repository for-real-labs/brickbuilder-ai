"""Measured vertical inserts for 35480, as used in Water's Edge steps 38–40."""

from collections import defaultdict

import numpy as np

from . import mechanical, parts
from .ldraw import Instance

MESHES = {
    "4733": "6efc686f4d6d2f6214bf9e378820507cd3759a02cb18e190be6d5dbce92218b4",
    "6039": "18bdc2202208710dd6cdf31d4dad1e5529f913f816f1c3f93c767c6c80800863",
    "2540": "9cc11852ee55a21ba406008ad5237ad1a030bd2059a155d9a52772843adddebe",
    "87087": "971189db9e13747bcbc771796ae0188733ab0954702809e8a1c4ca737f85a391",
    "30374": "5457797ca9fda1bf193c435c7faac1c50930d35feb16daf4b72a10f1505b114b",
    "3942c": "4c7453bb4cfbc0533ef9532c86a278b2ccebb31baeab581c22773eb98c9cb21e",
    "35480": "a9ded96518b8f150487ae3950c472205f9e4e9ba305c003df93b77bdff16ab54",
    "93551": "221cbc319fd7a151582e95eb8aaed9121ebd0e31ea7036f74b860db3bfa48ec8",
    "93552": "f7465cf61ef649bb27b7904a9b1a22c86c77cc237dbfd5f77e0b2604ce7f8ec0",
    "87994": "5eb9a346aa87633864841402837b6d0df45344bf025e4bd597a99f809b928758",
    "37762": "0cf0706c30ba6c004b6885930ff4533a1058001c871b173cf495fd1f3baafead",
}
# Host, offset from the host origin, local rotation. The palette notch
# points at the neighboring stem. Each hollow stud has its own occupancy.
C = 0.5**0.5
FITS = {
    "30374": ("35480", (10, 4, 0), np.diag([1, -1, -1])),
    "93551": ("35480", (10, 4, 0), np.array([[C, 0, C], [0, 1, 0], [-C, 0, C]])),
    "93552": ("35480", (-10, 4, 0), np.eye(3)),
    "87994": ("35480", (10, -56, 0), np.eye(3)),
    "37762": ("87994", (0, -22, 0), np.diag([-1, -1, 1])),
}


def place(host, number, color):
    parent, offset, rotation = FITS[number]
    if host.part != parent:
        raise ValueError("Incorrect insert host")
    return Instance(
        number,
        color,
        host.xyz + host.matrix @ offset,
        host.matrix @ rotation,
        host.section,
    )


def joints(model, issue):
    """Match both positions and frames. A loose bar cannot support a candle."""
    hosts = defaultdict(list)
    for i, p in enumerate(model):
        if p.part in ("35480", "87994", "3942c", "6039"):
            hosts[p.part, tuple(np.rint(p.xyz))].append(i)
    result = {}
    occupied = set()
    # Standalone palettes in steps 38–40 also sit straight or turned 90°.
    # Keep the same seat and normal. The surface check still tests its rim.
    parent, offset, rotation = FITS["93551"]
    turned = ("93551", (parent, offset, parts.rotation("L") @ rotation))
    straight = ("93551", (parent, offset, np.eye(3)))
    # A four-stud bar sits in the open center of the tall cone. The
    # registered flag slips over the other end along the same axis.
    cone = ("30374", ("3942c", (0, 32, 0), np.diag([1, -1, -1])))
    octagon = ("87994", ("6039", (0, 5, 0), np.diag([1, -1, -1])))
    opposite = ("30374", ("35480", (-10, 4, 0), np.diag([1, -1, -1])))
    for number, (parent, offset, rotation) in (*FITS.items(), turned, straight, cone, octagon, opposite):
        for i, p in enumerate(model):
            if p.part != number:
                continue
            frame = p.matrix @ rotation.T
            center = p.xyz - frame @ offset
            for j in hosts.get((parent, tuple(np.rint(center))), ()):
                host = model[j]
                if parent == "87994" and j not in result:
                    continue
                if not any(
                    np.max(abs(host.matrix - parts.rotation(f))) < 1e-7 for f in "FBLR"
                ):
                    continue
                if (
                    np.max(abs(host.xyz - center)) >= 1e-6
                    or np.max(abs(host.matrix - frame)) >= 1e-7
                ):
                    continue
                if any(
                    mechanical.mesh_digest(n) != MESHES[n] for n in (number, parent)
                ):
                    raise ValueError("Changed insert geometry")
                site = (j, offset[0])
                if site in occupied or i in result:
                    issue("occupied_connector", j, i)
                    continue
                occupied.add(site)
                result[i] = j
    return result


def kind(host):
    return "hollow_stud" if host in ("35480", "3942c", "6039") else "bar_socket"


# At 22.5 degrees from vertical the bar facets line up with the two bores.
SHUTTER = parts.tilt_rotation(67.5) @ np.diag([-1, 1, -1])


def suspended_handles(model):
    """Match both flush ends of a 2540 bar to inward-facing open studs."""
    if not any(p.part == "2540" for p in model):
        return {}
    seats = {
        (tuple(p.xyz), tuple(p.matrix[:, 2])): i
        for i, p in enumerate(model)
        if p.part == "87087" and np.array_equal(p.matrix[:, 1], [0, 1, 0])
    }
    result = {}
    for i, p in enumerate(model):
        if p.part != "2540" or not np.allclose(p.matrix, SHUTTER, atol=1e-7, rtol=0):
            continue
        pivot = p.xyz + p.matrix @ [0, 2, -20]
        center = pivot.round()
        if np.max(abs(center - pivot)) > 1e-5:
            continue
        left = seats.get((tuple(center + [-30, -10, 0]), (-1, 0, 0)))
        right = seats.get((tuple(center + [30, -10, 0]), (1, 0, 0)))
        if left is not None and right is not None:
            if any(mechanical.mesh_digest(n) != MESHES[n] for n in ("2540", "87087")):
                raise ValueError("Changed pivot geometry")
            result[i] = (left, right)
    return result
