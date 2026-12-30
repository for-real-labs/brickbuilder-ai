"""Seat a blocked ornament directly on its pivot by omitting its adapter plate."""

from dataclasses import replace

import numpy as np

from .fit import turn
from .sheet import PLATES
from .surfaces import crossings


def seat(attachment, pivot, parts, groups):
    """Try the nearest end stud of a longer crossbar when a short offset fouls the frame."""
    lengths = {pid: n for n, pid in PLATES.items()}
    if len(attachment) < 3:
        return
    a, b, *others = attachment
    if a.part not in ("3023", "3623") or lengths.get(b.part, 0) <= lengths[a.part]:
        return
    if abs(a.matrix[:, 0] @ b.matrix[:, 0]) > 0.001 or b.matrix[2, 1] < 0.999:
        return
    base = parts[pivot]
    dx = b.matrix[:, 0]
    dist = (lengths[b.part] - 1) * 10
    start = min(
        (b.xyz + sign * dist * dx for sign in (-1, 1)),
        key=lambda x: np.linalg.norm(x - base.xyz),
    )
    offset = base.xyz - start - 8 * b.matrix[:, 1]
    if np.linalg.norm(offset) > 55:
        return
    moved = [replace(p, xyz=p.xyz + offset) for p in [b, *others]]
    yield moved
    # For a small element obscured by two longer projections, also center it
    # between them. Derive a ray through the midpoint of the two visible spans.
    from pip_premium_chatgpt.engine.ldraw import geometry

    ends = []
    for anchor, group in groups.items():
        if anchor == pivot or len(group) != 1:
            continue
        q = parts[next(iter(group))]
        if np.linalg.norm((parts[anchor].xyz - base.xyz)[:2]) > 65:
            continue
        points = (
            geometry(q.part).faces.reshape(-1, 3) @ q.matrix.T + q.xyz - base.xyz
        )[:, :2]
        reach = np.linalg.norm(points, axis=1)
        if reach.max() <= 2 * dist + 30:
            continue
        far = points[reach >= reach.max() - 8].mean(axis=0)
        if far @ ((b.xyz - start)[:2]) > 0:
            ends.append((far + (parts[anchor].xyz - base.xyz)[:2]) * 0.5)
    if len(ends) != 2:
        return
    target = np.mean(ends, axis=0)
    current = (b.xyz - start)[:2]
    angle = np.degrees(
        np.arctan2(target[1], target[0]) - np.arctan2(current[1], current[0])
    )
    angle = (angle + 180) % 360 - 180
    if not 1 < abs(angle) <= 55:
        return
    aligned = turn([base, *moved], 0, range(1, len(moved) + 1), angle)[1:]
    yield aligned
    # Bring a short decoration into view if its end still barely reaches the
    # middle of the gap. Retain all of its trim on the extended face.
    if b.part == "3710" and np.linalg.norm(target) >= dist * 1.8:
        plate, *trim = aligned
        axis = plate.matrix[:, 0]
        if axis @ (plate.xyz - base.xyz) < 0:
            axis = -axis
        yield [
            replace(plate, part="3666", xyz=plate.xyz + 20 * axis),
            *[replace(p, xyz=p.xyz + 40 * axis) for p in trim],
        ]


def adapt(attachment, pivot, parts, groups, rest):
    for option in reversed(list(seat(attachment, pivot, parts, groups))):
        if (
            next(crossings(option), None) is None
            and next(crossings(option + rest, set(range(len(option)))), None) is None
        ):
            return option
    return None
