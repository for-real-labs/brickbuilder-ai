"""Build an octagonal display base with side-mounted curved slopes."""


def deck():
    for x in range(-10, 10):
        for z in range(-10, 10):
            a, b = sorted((abs(x + 0.5), abs(z + 0.5)))
            if a < 6 or (a < 8 and b < 9):
                yield x, z


def podium(put, raw, sheet, frame, color, f):
    # The brackets take the top plate layer. Their vertical flanges extend
    # down to the ground and support two stud rows, 1.25 and 3.75 plates up.
    grid = frame(0.5, 0, 0.5, parent=f)
    for z in range(-10, 10, 2):
        half = 10 if abs(z + 1) <= 5 else 8 if abs(z + 1) == 7 else 6
        for x in range(-half, half, 4):
            put("3001", color, x + 2, 0, z + 1, f=f)
    cells = list(deck())
    sheet(cells, color, 3, f=grid, layers=1, vertical=True, short=True)
    used = set()
    for angle in (0, 90, 180, 270):
        side = frame(yaw=angle, parent=f)
        for sign in (-1, 1):
            for x, r in ((3, 10), (5, 10), (1, 10), (7, 9)):
                raw("44728", color, frame(sign * x, 5, 0.5 - r, parent=side))
                for delta in (-0.5, 0.5):
                    pos, _ = frame(
                        sign * x + delta, 0, 0.5 - r, parent=frame(yaw=angle)
                    )
                    used.add((round(pos[0] / 20 - 0.5), round(pos[2] / 20 - 0.5)))
            # Side studs lie 0.2 studs beyond the edge of the upright plates.
            wall = frame(sign, 2.5, -10.2, pitch=90, parent=side)
            for level, pid in enumerate(("3022", "3022", "3068b"), 1):
                raw(pid, color, frame(y=level, parent=wall))
            corner = frame(7 * sign, 2.5, -9.2, pitch=90, parent=side)
            raw("3039", color, frame(-sign * 0.5, 3, 0, -90 * sign, parent=corner))
            curve = frame(4 * sign, 2.5, -10.2, pitch=90, parent=side)
            raw("93606", color, frame(0, 3, 0, -90 * sign, parent=curve))
    sheet([c for c in cells if c not in used], color, 4, f=grid, layers=1, short=True)
    return frame(y=5, parent=grid)
