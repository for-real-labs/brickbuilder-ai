"""Rigid assembly coordinates for the restricted Python worker."""

import math

from pip_agent.kit import KitError

from .sculpture import tools_for
from .sheet import pack

IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
WORLD = ((0, 0, 0), IDENTITY)


def rotate(matrix, vector):
    return tuple(sum(a * b for a, b in zip(row, vector, strict=True)) for row in matrix)


def compose(parent, offset, rotation):
    origin, basis = parent
    position = tuple(a + b for a, b in zip(origin, rotate(basis, offset), strict=True))
    axes = tuple(
        zip(*(rotate(basis, col) for col in zip(*rotation, strict=True)), strict=True)
    )
    return position, axes


def frame(x=0, y=0, z=0, yaw=0, pitch=0, roll=0, parent=WORLD):
    def cs(angle):
        return math.cos(math.radians(angle)), math.sin(math.radians(angle))

    c, s = cs(roll)
    result = compose(
        parent, (20 * x, -8 * y, 20 * z), ((c, -s, 0), (s, c, 0), (0, 0, 1))
    )
    c, s = cs(pitch)
    result = compose(result, (0, 0, 0), ((1, 0, 0), (0, c, -s), (0, s, c)))
    c, s = cs(yaw)
    return compose(result, (0, 0, 0), ((c, 0, s), (0, 1, 0), (-s, 0, c)))


def bind(kit):
    def put(pid, color, x, y, z, yaw=0, f=WORLD):
        # Center on body bounds before applying arbitrary rotations about the center.
        info = kit.part(pid)
        _, offset, _ = kit._grid_pose(pid, -info.w / 2, 0, -info.d / 2, 0, None)
        position, matrix = compose(frame(x, y, z, yaw, parent=f), offset, IDENTITY)
        return kit.place_ldu(pid, color, position, matrix)

    def raw(pid, color, f):
        return kit.place_ldu(pid, color, *f)

    def sheet(cells, color, y, f=WORLD, layers=2, vertical=False, tile=False):
        pack(put, cells, color, y, f, layers, vertical, tile)

    def pivot(x, y, z, yaw, color, f=WORLD, lift=1):
        """Lift the rotating plane clear of studs. Local stud (0,0) clutches the riser."""
        if type(lift) is not int or not 1 <= lift <= 12:
            raise KitError("Use a pivot lift of 1 to 12 plates")
        for n in range(lift):
            put("4073", color, x, y + n, z, 0, f)
        return frame(x, y + lift, z, yaw, parent=f)

    def spine(x, y, z, color, rows, f=WORLD):
        """Two studs wide. Side studs recur on 5-plate centers, exactly 2 studs apart."""
        if type(rows) is not int or not 1 <= rows <= 64:
            raise KitError("Use 1 to 64 mounting rows")
        for n in range(rows):
            height = y + 5 * n
            put("11211", color, x + 0.5, height, z, 0, f)
            put("3023", color, x + 0.5, height + 3, z, 0, f)
            put("3023", color, x + 0.5, height + 4, z, 0, f)
        return frame(x, y + 1.75, z - 0.5, pitch=90, parent=f)

    return {
        "frame": frame,
        **tools_for(put, frame, WORLD, sheet, raw),
        "put": put,
        "world": WORLD,
        "sheet": sheet,
        "pivot": pivot,
        "spine": spine,
    }
