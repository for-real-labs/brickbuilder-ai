"""Multi-stud vertical plates with a local grid of inlays for the isolated builder."""

if __package__:
    from ..grid import P, grid
    from ..kit import apply, ry


def plaque(body, x, z, h, a, width, rows, base, details):
    if a not in (0, 90, 180, 270) or width not in (4, 6, 8) or rows not in (2, 4):
        raise ValueError("Use a quarter turn, width 4,6,8 and 2 or 4 rows.")
    if not 1 <= len(details) <= 64:
        raise ValueError("Add one to 64 details to the side plate.")
    # Looking straight at the plate, local X goes right and local Z up.
    dx, _, dz = (round(v) for v in apply(ry(a), (width - 1, 0, 0)))
    left, stud = body._anchor(x - min(dx, 0), z - min(dz, 0), h, a, base)
    right, other = body._anchor(x + max(dx, 0), z + max(dz, 0), h, a, base)
    if rows == 4:
        # Two rows of sockets are exactly five vertical plate heights apart.
        body._anchor(x - min(dx, 0), z - min(dz, 0), h + 5, a, base)
        body._anchor(x + max(dx, 0), z + max(dz, 0), h + 5, a, base)
    signature = (width, rows, base, tuple(tuple(d) for d in details))
    if signature not in body.plaques:
        child = body.m.child(f"panel-{len(body.plaques) + 1}")
        q = grid(child)[3]
        foot = q(P[width, rows], 0, 0, 0, base)
        for pid, i, j, color, *optional in details:
            yaw, level = (optional + [0, 0])[:2]
            if (
                len(optional) > 2
                or any(type(v) is not int for v in (i, j, level, yaw))
                or not (0 <= i < width and 0 <= j < rows and 0 <= level < 12)
            ):
                raise ValueError("Use panel indices from the lower left with a nonnegative layer.")
            q(pid, i, j, 1 + level, color, yaw)
        sockets = body.joints[foot[0]]["socket"]

        def edge(sign):
            target = [sign * (width - 1) * 10, 8, (1 - rows) * 10]
            for k, site in enumerate(sockets):
                if site[:3] == target:
                    return k
            raise ValueError(f"No measured corner socket on {foot[0]}.")

        body.plaques[signature] = child.name, foot, edge(-1), edge(1)
    name, foot, first, last = body.plaques[signature]
    body.m.snap(name, 16, left, stud=stud, socket=first, foot=foot, brace=(right, foot, other, last))
