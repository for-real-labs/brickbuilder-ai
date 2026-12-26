"""Circular walls and end shapes for the confined builder."""

if __package__:
    from .. import grid
    from .shapes import SHAPES

    S = grid.S | SHAPES

# Diameter -> floor plate, wall, tile, yaw of the plate relative to the wall.
# The floor and wall origins differ. Rotating the wrong plate into an arc
# can put its underside through the support even with a correct bounding box.
RING_PARTS = {
    4: (79491, 85080, 27925, -90),
    6: (30357, 5152, 79393, 90),
    8: (30565, 48092, 27507, 0),
}


def _disk(width, diameter):
    return {
        (i, j)
        for i in range(width)
        for j in range(width)
        if (2 * i + 1 - width) ** 2 + (2 * j + 1 - width) ** 2 <= diameter**2
    }


def ring(body, x, z, h, width, color, courses, rim):
    if type(width) is not int or width not in RING_PARTS or type(courses) is not int or not 1 <= courses <= 8:
        raise ValueError("Use an outer diameter of 4, 6 or 8 and 1–8 wall courses.")
    plate, wall, cap, turn = RING_PARTS[width]
    radius = width // 2
    # Leave the center of each higher course untouched. A separately
    # designed spindle, insert or support can still sit on the floor.
    for i, j in sorted(_disk(width, width)):
        body._vacate(x + i, z + j, h, 1, 1, 1)
    for i, j in sorted(_disk(width, width) - _disk(width, width - 2)):
        body._vacate(x + i, z + j, h + 1, 1, 1, 3 * courses + 1)
    for u, v, yaw in ((1, 0, 0), (0, 0, 90), (0, 1, 180), (1, 1, 270)):
        i, j = x + u * radius, z + v * radius
        body.place(plate, i, j, h, color, (yaw + turn) % 360)
        for row in range(courses):
            body.place(wall, i, j, h + 1 + 3 * row, color, yaw)
        body.place(cap, i, j, h + 1 + 3 * courses, color if rim is None else rim, yaw)


def polish_rings(body, palette, limits):
    """Recognize an open cylindrical cut without erasing any other material."""
    for x, z, h, width, courses in sorted(body.recesses):
        plate, wall, cap, _ = RING_PARTS[width]
        color = body.cells.get((x + width // 2, z, h))
        required = {str(plate): 4, str(wall): 4 * courses, str(cap): 4}
        if any(color not in palette.get(pid, ()) for pid in required):
            continue
        if limits is not None and any(limits.get((pid, color), 0) < n for pid, n in required.items()):
            continue
        disk = _disk(width, width)
        border = disk - _disk(width, width - 2)
        target = {(x + i, z + j, h) for i, j in disk}
        for row in range(1, 3 * courses + 2):
            target.update((x + i, z + j, h + row) for i, j in border)
        if any(body.cells.get(pos) != color or pos in body.covered for pos in target):
            continue
        if any((i, j) in body.flat for i, j, _ in target):
            continue
        if any((x + i, z + j, h + 3 * courses + 2) in body.cells for i, j in border):
            continue
        ring(body, x, z, h, width, color, courses, None)
        if limits is not None:
            for pid, n in required.items():
                limits[pid, color] -= n


# Part, local rise in plates, color argument (body, trim, end).
TIPS = {
    "flare": (("18674", 1, 0), ("49309", 6, 0), ("4032a", 1, 1), ("14769", 1, 2)),
    "cup": (("18674", 1, 1), ("24947", 4, 0), ("14769", 1, 2)),
    "point": (("3942c", 6, 0), ("98138", 1, 1)),
    "dome": (("30367c", 3, 0), ("98138", 1, 1)),
}


def tip(body, x, z, h, style, color, trim, end, a, base):
    """Fit a centered terminal on an upright 2x2 seat or two wall studs."""
    if not isinstance(style, str) or style not in TIPS:
        raise ValueError("Use flare, cup, point or dome for a tip.")
    rows = TIPS[style]
    colors = color, trim, color if end is None else end
    if a is None:
        body._vacate(x, z, h, 2, 2, sum(rise for _, rise, _ in rows))
        origin = None
    else:
        origin = body._disc_mount(x, z, h, a, base)
    advance = 0
    for pid, rise, tone in rows:
        advance += rise
        if origin is None:
            body.m.add(pid, colors[tone], 20 * (x + 1), -8 * (h + advance), 20 * (z + 1))
        else:
            body._layer(origin, pid, colors[tone], 0, -8 * advance, 0)


def _loaded_cap(body, x, z, top):
    """A cap can still carry a later course. Check once all details have been declared."""
    if any((i, j, top) in body.cells for i in range(x, x + 4) for j in range(z, z + 4)):
        return True
    for name, args in body.features:
        if name == "part":
            pid, i, j, level, _, angle = args
            w, d = S[str(pid)][:2]
            if angle % 180:
                w, d = d, w
        elif name == "ring":
            i, j, level, w = args[:4]
            d = w
        elif name in ("drum", "tip"):
            i, j, level = args[:3]
            w = d = 4 if name == "drum" else 2
        else:
            continue
        if level == top and i < x + 4 and i + w > x and j < z + 4 and j + d > z:
            return True
    return False


def tapered_end(body, x, z, h, layers, a, base):
    """Offer a narrow lip for a two-wide stem ending in one blunt four-wide cap."""
    if a is not None or not 2 <= len(layers) <= 3 or tuple(layers[-1][:2]) != (4, 3):
        return False
    if not all(w == 2 and type(n) is int and n > 0 for w, n, _ in layers[:-1]):
        return False
    height = sum(n for _, n, _ in layers)
    if not 6 <= height <= 12 or _loaded_cap(body, x, z, h + height):
        return False
    style = "flare" if height >= 9 else "cup"
    shaft = height - sum(rise for _, rise, _ in TIPS[style])
    color, trim, end = layers[0][2], layers[-2][2], layers[-1][2]
    if shaft:
        body._drum(x + 1, z + 1, h, [(2, shaft, color)], None, base)
    tip(body, x + 1, z + 1, h + shaft, style, color, trim, end, None, base)
    return True
