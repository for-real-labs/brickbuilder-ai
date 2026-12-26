"""Multi-stud vertical plates with a local grid of inlays for the isolated builder."""

if __package__:
    from ..grid import P, grid
    from ..kit import apply, ry


def wall_anchors(body, x, z, h, a, width, rows, base):
    # Looking straight at the plate, local X goes right and local Z up.
    dx, _, dz = (round(v) for v in apply(ry(a), (width - 1, 0, 0)))
    left, stud = body._anchor(x - min(dx, 0), z - min(dz, 0), h, a, base)
    right, other = body._anchor(x + max(dx, 0), z + max(dz, 0), h, a, base)
    if rows >= 4:
        # Two rows of sockets are exactly five vertical plate heights apart.
        upper = h + ((rows - 1) // 2) * 5
        body._anchor(x - min(dx, 0), z - min(dz, 0), upper, a, base)
        body._anchor(x + max(dx, 0), z + max(dz, 0), upper, a, base)
    return left, stud, right, other


def corner_sockets(body, foot, width, rows):
    sockets = body.joints[foot[0]]["socket"]

    def edge(sign):
        target = [sign * (width - 1) * 10, 8, (1 - rows) * 10]
        for k, site in enumerate(sockets):
            if [round(v, 5) for v in apply(foot[2], site[:3])] == target:
                return k
        raise ValueError(f"No measured corner socket on {foot[0]}.")

    return edge(-1), edge(1)


def mount_panel(body, anchors, name, foot, first, last):
    left, stud, right, other = anchors
    body.m.snap(
        name,
        16,
        left,
        stud=stud,
        socket=first,
        foot=foot,
        brace=(right, foot, other, last),
    )


def plaque(body, x, z, h, a, width, rows, base, details, glazing=None):
    if (
        a not in (0, 90, 180, 270)
        or width not in (4, 6, 8)
        or rows not in (1, 2, 4, 6, 8)
        or (rows > 4 and width != 4)
    ):
        raise ValueError("Use a quarter turn. Width 4 supports 1,2,4,6,8 rows. Widths 6 and 8 support 1,2,4.")
    if glazing is None and not 1 <= len(details) <= 64:
        raise ValueError("Add one to 64 details to the side plate.")
    anchors = wall_anchors(body, x, z, h, a, width, rows, base)
    signature = (width, rows, base, glazing, tuple(tuple(d) for d in details))
    if signature not in body.plaques:
        child = body._child(f"panel-{len(body.plaques) + 1}")
        q = grid(child)[3]
        yaw_base = 90 if rows > width else 0
        if glazing is None:
            foot = q(P[max(width, rows), min(width, rows)], 0, 0, 0, base, yaw_base)
        else:
            diameter, glass, rim = glazing
            foot = porthole(q, diameter, glass) if rim is None else flat_window(q, glass, rim)

        for pid, i, j, color, *optional in details:
            yaw, level = (optional + [0, 0])[:2]
            if (
                len(optional) > 2
                or any(type(v) is not int for v in (level, yaw))
                or any(type(v) not in (int, float) or v % 0.5 for v in (i, j))
                or not (0 <= i < width and 0 <= j < rows and 0 <= level < 12)
            ):
                raise ValueError("Use panel indices from the lower left with a nonnegative layer.")
            q(pid, i, j, 1 + level, color, yaw)
        body.plaques[signature] = child.name, foot, *corner_sockets(body, foot, width, rows)
    mount_panel(body, anchors, *body.plaques[signature])


def inlaid_band(body, x, z, h, a, colors, base, grille):
    """Keep paired circular ends on a plate spanning two side studs."""
    width = len(colors)
    if width not in (4, 6, 8) or type(grille) is not int:
        raise ValueError("Use a 4, 6 or 8 stud band with a grille color.")
    # Bands advance in model coordinates. Plates read from the viewer's
    # left, so turn the artwork as well for the two opposing faces.
    dx, _, dz = apply(ry(a), (1, 0, 0))
    if dx + dz < 0:
        colors = colors[::-1]
    end = 1 if width == 4 else 2
    details = [(98138, i, 0, color) for i, color in enumerate(colors) if i < end or i >= width - end]
    details.extend(("2412b", i, 0, grille) for i in range(end, width - end, 2))
    plaque(body, x, z, h, a, width, 1, base, details)


def shell(body, x, z, h, a, width, rows, color, center, base, finish):
    """A continuous curved rim on a side plate, with replaceable 2x2 inserts."""
    if min(width, rows) != 4 or max(width, rows) not in (4, 6, 8):
        raise ValueError("Choose 4x4, 4x6 or 4x8, including rotated sizes.")
    if finish not in ("smooth", "vent", "lens"):
        raise ValueError("Use smooth, lens or vent.")
    # Each rounded quarter has an inside stud three plates from its seat.
    # Straight pieces share that elevation. Bridge across the joins.
    details = [
        (67810, 0, 0, color, 0),
        (67810, 0, rows - 2, color, 90),
        (67810, width - 2, rows - 2, color, 180),
        (67810, width - 2, 0, color, 270),
    ]
    for i in range(2, width - 2):
        details.extend([(6091, i, 0, color, 0), (6091, i, 2, color, 180)])
    for j in range(2, rows - 2):
        details.extend([(6091, 0, j, color, 90), (6091, 2, j, color, 270)])
    for i in range(1, width - 1, 2):
        for j in range(1, rows - 1, 2):
            if finish == "vent":
                details.extend([("2412b", i, j + k, center, 0, 3) for k in (0, 1)])
            elif finish == "lens":
                details.extend(
                    [
                        ("18674", i, j, center, 0, 3),
                        ("98138", i + 0.5, j + 0.5, base, 0, 4),
                    ]
                )
            else:
                details.append(("3068b", i, j, center, 0, 3))
    plaque(body, x, z, h, a, width, rows, base, details)


def porthole(q, diameter, glass):
    """A clear dish carried from its centre. Rim and support struts clear the wall."""
    if diameter not in (4, 6, 8):
        raise ValueError("Porthole diameter must be 4, 6 or 8.")
    if diameter == 8:
        foot = q(6177, 0, 0, 0, glass)
        q(3022, 3, 3, 1, glass)
        q(3022, 3, 3, 2, glass)
        q(3961, 0, 0, 3, glass)
        return foot
    foot = q(3031, 0, 0, 0, glass)
    q(3022, 1, 1, 1, glass)
    if diameter == 4:
        q(18674, 1, 1, 2, glass)
        q(3960, 0, 0, 3, glass)
    else:
        q(3022, 1, 1, 2, glass)
        q("44375b", -1, -1, 3, glass)
    return foot


def flat_window(q, glass, rim):
    """A 6-wide flush face on the same four side studs as the clear dish."""
    foot = q(3031, 1, 1, 0, glass)
    # The 3x3 corner plates extend beyond a radius-three arc. Two
    # perpendicular supports grip the ends of each rim tile instead.
    q(3795, 0, 2, 1, glass)
    for j in (0, 4):
        q(3022, 2, j, 1, glass)
    for u, v, yaw in ((1, 0, 0), (0, 0, 90), (0, 1, 180), (1, 1, 270)):
        q(79393, 3 * u, 3 * v, 2, rim, yaw)
        # A square tile or a full round stud here clips the inner arc.
        # Two tiles with one rounded corner follow its tangent instead.
        q(25269, 2 + u, 1 + 3 * v, 2, glass, yaw)
        q(25269, 1 + 3 * u, 2 + v, 2, glass, yaw)
    q("3068b", 2, 2, 2, glass)
    return foot


def window_seat(body, x, z, h, depth, axis, glass, rim):
    """Fit concentric painted glazing on a single exposed plane. Keep bars and the original wall."""

    def column(i, j):
        return (x + i, z + j) if axis == "z" else (x + j, z + i)

    candidates = []
    for j, sign, yaw in ((0, -1, 0), (depth - 1, 1, 180)):
        if any(
            (*column(i, j + sign * k), y) in body.cells
            for k in (1, 2)
            for i in range(-1, 5)
            for y in range(h - 3, h + 13)
        ):
            continue
        if any(
            (*column(i, j), y) not in body.cells or (*column(i, j), y) in body.covered
            for i in (0, 3)
            for y in range(h - 1, h + 8)
        ):
            continue
        if any(
            body.cells.get((*column(i, j), y)) != rim
            for i in (-1, 4)
            for y in range(h + 3, h + 6)
        ):
            continue
        if sum(
            body.cells.get((*column(i, j), y)) == glass
            for i in (1, 2)
            for y in range(h, h + 10)
        ) < 16:
            continue
        candidates.append((*column(0, j), h, yaw + (90 if axis == "x" else 0)))
    if len(candidates) == 1:
        body.porthole(*candidates[0], glass=glass, base=rim, rim=rim)
