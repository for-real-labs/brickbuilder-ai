"""Build a stationary open disc in its own frame, then mount it as a unit."""

if __package__:
    from ..grid import grid
    from ..kit import apply, ry


def _slim_cross(q, rim, center):
    """Offset each arm half a stud. Every arc bridges two separate end plates."""
    foot = q(3022, 3, 3, 0, rim)
    for i, j, yaw in ((3, 0, 90), (0, 4, 0), (4, 5, 90), (5, 3, 0)):
        q(77850, i, j, 0, rim, yaw)
    for i, j, yaw in ((3, 0, 0), (0, 3, 90), (3, 7, 0), (7, 3, 90)):
        q(35480, i, j, 1, rim, yaw)
    for i, j, yaw in ((3, 2, 90), (2, 4, 0), (4, 4, 90), (4, 3, 0)):
        q("3023b", i, j, 1, rim, yaw)
    for i, j in ((3, 1), (1, 4), (4, 6), (6, 3)):
        q(98138, i, j, 1, center)
    for i, j in ((3, 2), (2, 4), (4, 5), (5, 3)):
        q(98138, i, j, 2, center)
    return foot


def spokes(body, x, z, h, a, rim, center, base):
    """Brace a static four-spoke disc on two adjacent side-facing studs."""
    ux, _, uz = (round(v) for v in apply(ry(a), (1, 0, 0)))
    x -= min(ux, 0)
    z -= min(uz, 0)
    first, left = body._anchor(x, z, h, a, base)
    second, right = body._anchor(x + ux, z + uz, h, a, base)
    slim = body.slim_spokes
    rounded = not slim and body.profile == "rounded spokes"
    signature = ("disc", rim, center, rounded, slim)
    if signature not in body.plaques:
        child = body.m.child(f"spoked-disc-{len(body.plaques) + 1}")
        q = grid(child)[3]
        if slim:
            foot = _slim_cross(q, rim, center)
        elif rounded:
            # End each radial member with a round stud. The two layers
            # crossing at the hub tie all eight rails to the central foot.
            foot = q(3022, 3, 3, 0, rim)
            for offset in (0, 5):
                for u in (3, 4):
                    q(77850, offset, u, 0, rim)
                    q(77850, u, offset, 0, rim, 90)
            q(3020, 2, 3, 1, rim)
            for row in (2, 5):
                q("3023b", 3, row, 1, rim)
            q(3020, 3, 2, 2, rim, 90)
        else:
            foot = q(3034, 0, 3, 0, rim)
            for row in (0, 5):
                q(3021, 3, row, 0, rim, 90)
            q(3020, 3, 2, 1, rim, 90)
        seat_h = 2 if slim else 1
        for i, j, yaw in ((4, 0, 0), (0, 0, 90), (0, 4, 180), (4, 4, 270)):
            q(48092, i, j, seat_h, rim, yaw)
            q(27507, i, j, seat_h + 3, rim, yaw)
        if not slim:
            for i in (2, 5):
                q("3069b", i, 3, 2 if rounded else 1, rim, 90)
            for j in (2, 5):
                q("3069b", 3, j, 3 if rounded else 2, rim)
        if not rounded:
            q("4032a", 3, 3, 2, center)
        q(18674, 3, 3, 3, center)
        q(98138, 3.5, 3.5, 4, rim)
        sites = body.joints[foot[0]]["socket"]

        def index(offset):
            for i, site in enumerate(sites):
                if site[:3] == [offset, 8, -10]:
                    return i
            raise ValueError("Missing measured sockets on the spoked disc mounting plate.")

        body.plaques[signature] = child.name, foot, index(-10), index(10)
    name, foot, seat, brace = body.plaques[signature]
    body.m.snap(name, 16, first, stud=left, socket=seat, foot=foot, brace=(second, foot, right, brace))


def _open_quadrants(face, width, height):
    """Require exactly four distinct apertures and a complete central cross."""
    mid = width // 2, height // 2
    if not all((i, mid[1]) in face for i in range(width)) or not all(
        (mid[0], j) in face for j in range(height)
    ):
        return False
    empty = {(i, j) for i in range(width) for j in range(height)} - face.keys()
    seen = set()
    while empty:
        seed = empty.pop()
        stack = [seed]
        edge = False
        size = 0
        while stack:
            i, j = stack.pop()
            size += 1
            if i in (0, width - 1) or j in (0, height - 1):
                edge = True
            for adj in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                if adj in empty:
                    stack.append(adj)
                    empty.remove(adj)
        if not edge:
            quadrant = seed[0] < mid[0], seed[1] < mid[1]
            if size < 3 or quadrant in seen:
                return False
            seen.add(quadrant)
    return len(seen) == 4


def try_disc(body, x, z, h, width, height, rim, axis):
    """Compare an upright, two-stud thick painted wheel with a true circular rim."""

    def point(i, j, depth):
        return (x + i, z + depth, h + j) if axis == "z" else (x + depth, z + i, h + j)

    face = {}
    for i in range(width):
        for j in range(height):
            key = point(i, j, 0)
            color = body.cells.get(key)
            if (
                color != body.cells.get(point(i, j, 1))
                or key in body.covered
                or point(i, j, 1) in body.covered
            ):
                return
            if color is not None:
                face[i, j] = color
    if not _open_quadrants(face, width, height):
        return
    mid = width // 2, height // 2
    hub = face[mid]
    if any(
        c != rim and (c != hub or abs(i - mid[0]) > 1 or abs(j - mid[1]) > 4) for (i, j), c in face.items()
    ):
        return
    seat = mid[1] - 3
    for depth, angle in ((2, 0), (-1, 180)) if axis == "z" else ((2, 90), (-1, 270)):
        for i in (mid[0] - 1, mid[0]):
            anchor = point(i, seat, depth)
            base = body.cells.get(anchor)
            if base is None or any(
                body.cells.get(point(u, v, depth)) not in (base, hub)
                for u in (i, i + 1)
                for v in range(seat, seat + 3)
            ):
                continue
            for u, v in face:
                for row in (0, 1):
                    key = point(u, v, row)
                    body.cells.pop(key)
                    body.protected.add(key)
            body.spokes(*anchor, angle, rim, hub, base)
            return
