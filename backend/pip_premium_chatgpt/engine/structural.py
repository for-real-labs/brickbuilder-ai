"""Rigid catalog chains in the core, before packing or assembly planning."""

from dataclasses import replace

import numpy as np

from . import parts, stock_choices
from .build import color, direction, integer


def anchor(section, number, x, z, y, paint, facing="B", seat=1):
    xyz = np.array([20 * integer(x), -8 * integer(y), 20 * integer(z)])
    return stock_choices.mount(
        str(number), xyz, color(paint), direction(facing), section, integer(seat)
    )


def grow(section, parent, number, stud, paint, facing="B", seat=1):
    """Seat the next kit on the requested element, including tilted and side studs."""
    sites = parts.profile(parent.part).studs
    index = integer(stud) - 1
    if not 0 <= index < len(sites):
        raise ValueError(f"{parent.part} has {len(sites)} studs")
    site = sites[index]
    up = site[3:]
    # Keep local X when possible. The child's negative Y points out of the stud.
    right = np.array([1, 0, 0]) if abs(up[0]) < 0.5 else np.array([0, 0, 1])
    back = np.cross(right, -up)
    back /= np.linalg.norm(back)
    frame = parent.matrix @ np.column_stack((np.cross(-up, back), -up, back))
    origin = parent.xyz + parent.matrix @ site[:3]
    return [
        replace(p, xyz=origin + frame @ p.xyz, matrix=frame @ p.matrix)
        for p in anchor(section, number, 0, 0, 0, paint, facing, seat)
    ]
