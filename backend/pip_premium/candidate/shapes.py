"""Guest primitives. Coordinates refer to the grid sockets, not overhanging plastic."""

import json

if __package__:
    # The isolated builder appends this file to grid.py, with no package imports.
    from ..grid import grid
    from ..kit import ry

# Footprint, LDraw origin above the seat, optional origin from the front left.
# The lower end of each single curved slope is at -Z. Its high end overhangs.
OPTION = 0
SHAPES = {
    # These coordinates denote the actual socket, independent of the
    # outline. The palm blade instead seats across two consecutive studs.
    "15070": (1, 1, 1),
    "49668": (1, 1, 1),
    "2417": (1, 1, 1),
    "2423": (1, 1, 1),
    "6255": (1, 1, 2),
    "30176": (1, 1, 3),
    "4728": (1, 1, 3),
    "4727": (1, 1, 3),
    "3565": (1, 2, 1, 0.5, 0.5),
    "15068": (2, 2, 0),
    "11477": (1, 2, 0),
    "24309": (2, 3, 3),
    "50950": (1, 3, 3),
    "61678": (1, 4, 3),
    "88930": (4, 2, 0),
    "42022": (1, 6, 3, 0.5, 5),
    "44126": (2, 6, 3, 1, 5),
    "28192": (1, 2, 3, 0.5, 1.5),
    "93273": (1, 4, 0),
    "6177": (8, 8, 1),
    "3961": (8, 8, 1),
    "3960": (4, 4, 2),
    "67810": (2, 2, 4, 1.5, 1.5),
    "6091": (1, 2, 4, 0.5, 1.5),
    "79491": (2, 2, 1, 0.5, 0.5),
    "5852": (2, 2, 0),
    "3040b": (1, 2, 3, 0.5, 1.5),
    "60481a": (1, 2, 6, 0.5, 1.5),
    "37352": (2, 1, 3),
    "27507": (4, 4, 1, 0, 4),
    "77850": (3, 1, 1),
    "35480": (2, 1, 1),
    "65138": (4, 4, 2),
    "79393": (3, 3, 1, 0, 3),
    "5152": (3, 3, 3, 0, 3),
    "76797": (3, 3, 3, 0.5, 2.5),
    "85080": (2, 2, 3, 0.5, 1.5),
    "25269": (1, 1, 1),
    "27925": (2, 2, 1, 0.5, 1.5),
    "2412b": (2, 1, 1),
    "1126": (2, 1, 1),
    "3700": (2, 1, 3),
    "87087": (1, 1, 3),
    "47905": (1, 1, 3),
    "30414": (4, 1, 3),
    "92950": (6, 1, 3),
    "98282": (4, 2, 3),
    "35789": (4, 2, 4),
    "24201": (1, 2, 2, 0.5, 0.5),
    "32803": (2, 2, 2, 1, 0.5),
    "13547": (1, 4, 3, 0.5, 3.5),
    "42023": (1, 6, 3, 0.5, 5),
    "11203": (2, 2, 1),
    "35459": (3, 1, 1),
    "3747b": (2, 3, 3, 1, 2.5),
    "3665a": (1, 2, 3, 0.5, 1.5),
    "3660": (2, 2, 3, 1, 1.5),
    "36840": (1, 1, 1),
    "36841": (1, 1, 1),
    "44728": (2, 1, 1),
    "3956": (2, 2, 1),
    "43722": (2, 3, 1),
    "43723": (2, 3, 1),
    "78443": (2, 6, 1),
    "78444": (2, 6, 1),
    "65632": (6, 6, 4, 3, 4.5),
    "18972": (4, 5, 4, 2, 3.5),
    "65633": (6, 6, 4, 3, 5.5),
    "18973": (4, 6, 4, 2, 5.5),
    "92583": (6, 3, 6, 3, 2.5),
    "3823": (4, 2, 6, 2, 1.5),
    "62360": (6, 3, 3, 3, 2.5),
    "30363": (2, 4, 3, 1, 3.5),
    "60478": (2, 1, 1),
    "3957b": (1, 1, 1),
    "3680": (2, 2, 1),
    "6191": (4, 1, 4),
}


def pair(m, key, x, z, h, a=0, colors=None):
    """Seat a measured joint by the front-left corner of its rotated footprint."""
    if any(type(v) is not int for v in (key, x, z, h, a)) or a % 90:
        raise ValueError("Use a listed integer key, integer X/Z/H and a quarter-turn yaw for pair.")
    try:
        with open("refs/recipes.json") as stream:
            recipe = json.load(stream)[str(key)]
    except (FileNotFoundError, KeyError) as exc:
        raise ValueError(f"Use a measured pair with an available mount key, missing {key}.") from exc
    if colors is None:
        colors = [p[1] for p in recipe["parts"]]
    mount = recipe["mount"]
    w, d, _ = mount["WDH"]

    def turn(i, j):
        u, v = ((i, j), (j, w - 1 - i), (w - 1 - i, d - 1 - j), (d - 1 - j, i))[a % 360 // 90]
        return x + u, z + v, h - 1

    seats = tuple(turn(*mount[name]) for name in ("studXZ", "braceXZ") if name in mount)
    u, v, _ = seats[0]
    m.recipe(key, colors, 20 * u + 10, -8 * h, 20 * v + 10, ry(a), group=m.name)
    return seats


def curve(q, pid, x, z, h, color, face="front"):
    return q(pid, x, z, h, color, {"front": 0, "left": 90, "back": 180, "right": -90}[face])


def fender(m, x, z, h, color, reverse=False):
    """Two raised arches and a continuous crown, seated on the first and last rows."""
    q = grid(m)[3]
    for i in range(2):
        q(92950, x + i, z, h, color, 90)
    for i in range(2):
        q(24309, x, z + 3 * i, h + 3, color, 180 * (i ^ reverse))


def sidewall(m, x, z, h, w, color, a=0):
    """Bond the vertical seam above and below a run of front studs."""
    p, _, _, q = grid(m)
    if a % 180 or w < 2:
        raise ValueError("Use a front/back wall at least two wide. Rotate its parent for other sides.")
    for y in (h, h + 4):
        p(x, z, w, 1, y, color)
    for i in range(w // 4):
        q(30414, x + 4 * i, z, h + 1, color, a)
    for i in range(w - w % 4, w):
        q(87087, x + i, z, h + 1, color, a)


def feather(m, x, z, h, length, hand, color, tip):
    """An asymmetric tapered plate with a contrasting curved spine."""
    pid = {(3, -1): 43723, (3, 1): 43722, (6, -1): 78443, (6, 1): 78444}[length, hand]
    q = grid(m)[3]
    q(pid, x, z, h, color)
    q(50950 if length == 3 else 61678, x + (hand > 0), z, h + 1, tip)


def stripes(t, x, z, d, h, bands):
    """Parallel tiled bands of (width, color), using the largest stocked spans."""
    for width, color in bands:
        t(x, z, width, d, h, color)
        x += width


def on_axle(m, shaft, gear, color, along=0):
    """Slide a keyed gear onto the shaft along local X. Keep the key aligned."""
    from kit import apply, mul, ry

    if gear not in (3648, 3649, 32123):
        raise ValueError("Use a measured 24 or 40 tooth gear or half bush")
    _, origin, axes, group = shaft
    point = [v + d for v, d in zip(origin, apply(axes, (along, 0, 0)))]
    return m.add(gear, color, *point, mul(axes, ry(90)), group=group)


def panel_mount(m, x, z, h, color, rows=2, a=0):
    """Build a bonded 2x1 core. Two rows stand 4 LDU proud of the underlying wall."""
    p, b, _, q = grid(m)
    if a % 180 or rows not in (1, 2):
        raise ValueError("Use one or two rows facing the front or back.")
    p(x, z, 2, 1, h, color)
    if rows == 1:
        left, right = [q(87087, x + i, z, h + 1, color, a) for i in range(2)]
        p(x, z, 2, 1, h + 4, color)
        return (right, left) if a % 360 else (left, right)
    b(x, z, 2, 1, h + 1, color)
    top = q(44728, x, z, h + 4, color, a)
    return top, top


def panel(m, supports, color, rows=2, pattern=None):
    """Seat a 2-wide finish on two side studs, using an actual measured brace."""
    if pattern is None:
        pattern = OPTION % 2
    left, right = supports
    with open("refs/joints.json") as stream:
        joints = json.load(stream)

    def first_side(support):
        return next(i for i, site in enumerate(joints[support[0]]["stud"]) if site[-1] == -1)

    i, j = first_side(left), first_side(right)
    if left == right:
        i, j = i + 1, i
    if rows == 1:
        return m.snap("2412b" if pattern else "3069b", color, left, stud=i)
    if rows != 2 or left != right:
        raise ValueError("Use the matching two-row bracket.")
    name = "panel" + str(len(m.groups))
    plate = m.child(name)
    base = plate.add(3022, color, 0, 0, 0)
    for z in (-10, 10):
        plate.add("2412b" if pattern else "3069b", color, 0, -8, z)
    return m.snap(plate.name, 16, left, stud=i, foot=base, brace=(right, base, j, 1))


def contour(m, x, z, h, runs, color, top=None):
    """Laminate an irregular footprint across the grain. Each row is (depth, offset, width).

    Rows progress along Z. Adjacent runs may taper, widen or drift sideways.
    Use the exact same footprint for both courses so no plate is left floating.
    """
    p = grid(m)[0]
    rows, cols = {}, {}
    front = 0
    for depth, offset, width in runs:
        if (
            any(type(v) is not int for v in (depth, offset, width))
            or min(width, depth) < 1
            or max(width, front + depth) > 128
        ):
            raise ValueError("Use integer runs within 128 studs, with positive depth and width.")
        for row in range(front, front + depth):
            rows[row] = range(offset, offset + width)
            for col in rows[row]:
                cols.setdefault(col, []).append(row)
        front += depth
    if not rows:
        raise ValueError("Use at least one profile run.")

    def strips(lines):
        for line, cells in lines.items():
            start = last = cells[0]
            for cell in cells[1:]:
                # Stagger seams in long runs. Stop at each gap on a concave edge.
                limit = 6 if line % 2 and start == cells[0] and cells[-1] - start >= 12 else 12
                if cell != last + 1 or cell - start == limit:
                    yield line, start, last - start + 1
                    start = cell
                last = cell
            yield line, start, last - start + 1

    for row, start, width in strips(rows):
        p(x + start, z + row, width, 1, h, color)
    for col, start, depth in strips(cols):
        p(x + col, z + start, 1, depth, h + 1, color if top is None else top)
