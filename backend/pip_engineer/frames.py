"""Rigid assembly coordinates for the restricted Python worker."""

import math

from pip_agent.kit import KitError

from .frond import curved_stem as build_stem
from .frond import frond as build_frond
from .frond import tapered_tip as build_tip
from .loft import build as build_loft
from .podium import podium as build_podium
from .sculpture import tools_for
from .sheet import backing, pack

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


def swivel_geometry(angle, side, reach):
    """Two perpendicular side studs create a rotation about local Z."""
    if side not in (-1, 1) or type(reach) is not int or not 1 <= reach <= 8:
        raise KitError("Use side ±1 and reach 1..8")
    yaw = 0 if side == 1 else 180
    first = frame(y=3, yaw=yaw)
    # The first lateral stud is 10 LDU below the top. The second
    # brick grips that stud with its underside, 24 LDU from its top.
    axis = frame(y=1.75, z=-0.5 * side, roll=angle, yaw=yaw)
    across = ((-1, 0, 0), (0, 0, 1), (0, 1, 0))
    second = compose(axis, (0, 0, -24), across)
    parts = [("87087", first), ("87087", second)]
    for n in range(1, reach + 1):
        origin, _ = compose(second, (0, 10, -10 - 8 * n), IDENTITY)
        tip = (origin, frame(roll=angle)[1])
        parts.append(("85861", tip))
    return parts


def bind(kit):
    def put(pid, color, x, y, z, yaw=0, f=WORLD):
        # Center on body bounds before applying arbitrary rotations about the center.
        info = kit.part(pid)
        _, offset, _ = kit._grid_pose(pid, -info.w / 2, 0, -info.d / 2, 0, None)
        position, matrix = compose(frame(x, y, z, yaw, parent=f), offset, IDENTITY)
        return kit.place_ldu(pid, color, position, matrix)

    def raw(pid, color, f):
        return kit.place_ldu(pid, color, *f)

    def sheet(
        cells,
        color,
        y,
        f=WORLD,
        layers=2,
        vertical=False,
        tile=False,
        short=False,
        spine_width=None,
    ):
        if spine_width is not None:
            return backing(
                put, cells, color, y, f, layers, vertical, tile, short, spine_width
            )
        pack(put, cells, color, y, f, layers, vertical, tile, short=short)

    def loft(profile, color, y=0, f=WORLD, recesses=(), bricks=False, backed=False):
        height = build_loft(put, sheet, profile, color, y, f, recesses, bricks, backed)
        return frame(y=y + height, parent=f)

    def pivot(x, y, z, yaw, color, f=WORLD, lift=1, pid="4073"):
        """Lift the rotating plane clear of studs. Local stud (0,0) clutches the riser."""
        if type(lift) is not int or not 1 <= lift <= 12:
            raise KitError("Use a pivot lift of 1 to 12 plates")
        for n in range(lift):
            put(pid, color, x, y + n, z, 0, f)
        return frame(x, y + lift, z, yaw, parent=f)

    def swivel(x, y, z, yaw, angle, color, f=WORLD, lift=3, side=1, reach=1):
        root = pivot(x, y, z, yaw, color, f=f, lift=lift, pid="85861")
        for pid, (pos, mat) in swivel_geometry(angle, side, reach):
            tip = compose(root, pos, mat)
            raw(pid, color, tip)
        return tip

    def frond(length, color, f=WORLD, edge=379, side=1):
        build_frond(put, raw, frame, length, color, f, edge, side)

    def tapered_tip(color, f=WORLD, edge=379, side=1):
        build_tip(put, raw, frame, color, f, edge, side)

    def curved_stem(x, y, z, links, color, yaw=0, f=WORLD, tip=False):
        return build_stem(raw, frame, x, y, z, links, color, yaw, f, tip)

    def offset_post(x, y, z, rise, lean, color, f=WORLD):
        """Turn a vertical post into a ten-stud laminated rail on a side stud."""
        if type(rise) is not int or not 0 <= rise <= 64:
            raise KitError("Choose a post height between 0 and 64 plates")
        for h in range(rise):
            put("85861", color, x, y + h, z, f=f)
        put("87087", color, x, y + rise, z, f=f)
        side = frame(x, y + rise + 1.75, z - 0.5, pitch=90, parent=f)
        rail = pivot(0, 0, 0, lean, color, f=side, pid="85861")
        for part, h, center in (
            ("3666", 0, 2.5),
            ("3710", 0, 7.5),
            ("3666", 1, 4.5),
            ("3023", 1, 0.5),
            ("3023", 1, 8.5),
            ("63864", 2, 1),
            ("63864", 2, 4),
            ("63864", 2, 7),
        ):
            put(part, color, 0, h, center, 90, f=rail)
        put("87087", color, 0, 2, 9, 180, f=rail)
        return frame(0, 3.75, 9.5, pitch=-90, parent=rail)

    def podium(color, f=WORLD):
        return build_podium(put, raw, sheet, frame, color, f)

    def core(x, y, z, rows, color, f=WORLD, width=4):
        """Tie opposed side-stud banks to one grid. Return both skins and the lid."""
        if (
            type(rows) is not int
            or not 1 <= rows <= 16
            or width not in (2, 4)
            or type(width) is not int
        ):
            raise KitError("Use 1..16 mounting rows and width 2 or 4")
        mid = x + (width - 1) / 2
        for i in range(rows):
            h = y + 5 * i
            for dx in range(0, width, 2):
                put("11211", color, x + dx + 0.5, h, z, 0, f)
                put("11211", color, x + dx + 0.5, h, z + 1, 180, f)
            for level in (3, 4):
                put(
                    "3020" if width == 4 else "3022",
                    color,
                    mid,
                    h + level,
                    z + 0.5,
                    0,
                    f,
                )
        front = frame(x, y + 1.75, z - 0.5, pitch=90, parent=f)
        rear = frame(
            pitch=90, parent=frame(x + width - 1, y + 1.75, z + 1.5, yaw=180, parent=f)
        )
        return front, rear, frame(x, y + 5 * rows, z, parent=f)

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
        "frond": frond,
        "curved_stem": curved_stem,
        "tapered_tip": tapered_tip,
        "offset_post": offset_post,
        "world": WORLD,
        "sheet": sheet,
        "loft": loft,
        "pivot": pivot,
        "swivel": swivel,
        "spine": spine,
        "core": core,
        "podium": podium,
    }
