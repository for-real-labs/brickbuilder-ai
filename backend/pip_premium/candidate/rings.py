"""Quarter-circle parts for upright hollow forms in the confined builder."""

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
