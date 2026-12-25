"""Derive grid placement from an actual mating plane, including overhangs."""

import json
import re
from math import ceil

import numpy as np

from .. import grid
from .shapes import SHAPES


def suggestions(studio, query, limit):
    """Avoid proposing incomplete assembly components without a supported joint."""
    available = {}
    for name, title in studio.search_parts_semantic(query, limit=limit * 2).items():
        try:
            if not studio.profiles.get(name).ports and name not in studio.profiles.wheels.names:
                continue
            studio.lib.bounds(name)
        except (KeyError, ValueError):
            continue
        available[name] = title
        if len(available) == limit:
            break
    return available


def footprint(studio, name):
    """Return grid.q metadata only for level underside sockets on a common stud lattice.

    Socket centres land on stud centres and plastic remains inside the reserved
    bounding box. Hand-measured rules take precedence. Non-level mounts and
    parts which protrude below their seating plane still require snap or add.
    """
    if name[:-4] in grid.S or name[:-4] in SHAPES:
        return None
    sockets = np.array(
        [
            port.point
            for port in studio.profiles.get(name).ports
            if port.kind == "socket" and np.allclose(port.axis, [0, 1, 0])
        ]
    )
    if not len(sockets):
        return None
    lo, hi = studio.lib.bounds(name)
    seat = float(sockets[0, 1])
    if abs(hi[1] - seat) > 0.025 or np.any(abs(sockets[:, 1] - seat) > 0.025):
        return None
    offsets, sizes = [], []
    for axis in (0, 2):
        base = 10 - float(sockets[0, axis])
        offset = base + 20 * ceil((-float(lo[axis]) - base - 0.025) / 20)
        grid_coords = (sockets[:, axis] + offset - 10) / 20
        if np.any(abs(grid_coords - grid_coords.round()) > 0.001):
            return None
        offsets.append(offset / 20)
        sizes.append(ceil((float(hi[axis]) + offset - 0.025) / 20))
    if min(sizes) > 0:
        return (*sizes, seat / 8, *offsets)
    return None


def requested_shapes(studio, code):
    """Measure only part IDs in this script or its task context, without evaluating any code."""
    inventory = json.loads(studio.ws.read("refs/stock.json"))
    requested = dict.fromkeys(re.findall(r"\b[0-9]{3,7}[a-z0-9]{0,5}\b", code))
    names = [pid + ".dat" for pid in requested if pid in inventory and pid + ".dat" not in studio.fittings]
    if names:
        studio.measure_joints(" ".join(names[:32]))
    return {
        name[:-4]: dims
        for name in studio.fittings
        if name[:-4] in inventory and (dims := footprint(studio, name))
    }
