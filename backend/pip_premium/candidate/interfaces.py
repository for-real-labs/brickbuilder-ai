"""Expose only measured connector candidates. Test reserved seats with a physical probe."""

import json
from collections import Counter
from itertools import chain, islice

import numpy as np

from .. import grid
from ..assembly import modules
from ..assembly.fit import DualResolutionBodies, contacts
from ..assembly.wheels import AXLES, SHORT_AXLES
from ..geometry import Piece, boxes, poses
from .rings import TIPS
from .shapes import SHAPES
from .studies import open_ports


def setup(studio):
    studio.profiles.enable_round_studs()
    stock = json.loads(studio.ws.read("refs/stock.json"))
    ids = list(
        dict.fromkeys(
            [
                *SHAPES,
                *(pid for stack in TIPS.values() for pid, _, _ in stack),
                "3960",
                "4740",
                *map(str, grid.P.values()),
                *map(str, grid.B.values()),
                *map(str, grid.T.values()),
                *grid.S,
            ]
        )
    )
    ids = [pid for pid in ids if pid in stock]
    for i in range(0, len(ids), 32):
        studio.measure_joints(" ".join(ids[i : i + 32]))


def available(studio, tasks, box):
    parts = [p for task in tasks for p in task.parts]
    if not parts:
        return ""
    x, z, w, d, h, _ = box
    center = np.array([(x + w / 2) * 20, -8 * h, (z + d / 2) * 20])
    studs = modules.mounting_studs(studio.profiles, parts, box)
    ports = sorted(open_ports(studio, parts), key=lambda p: np.linalg.norm(p[3] - center))
    candidates, counts, supports = [], Counter(), {}
    for i, kind, idx, xyz, axis in ports:
        category = "top" if kind == "stud" and axis[1] < -0.999 else kind
        if counts[category] >= 6:
            continue
        p = parts[i]
        supports[i] = [p.name, p.xyz.tolist(), p.rotation.ravel().tolist(), "main.ldr"]
        candidates.append([i, kind, idx, *xyz, *axis])
        counts[category] += 1
    shafts = []
    for i, part in enumerate(parts):
        half = AXLES.get(part.name) or SHORT_AXLES.get(part.name)
        if half:
            supports[i] = [part.name, part.xyz.tolist(), part.rotation.ravel().tolist(), "main.ldr"]
            shafts.append([i, part.name, half, *part.xyz, *part.rotation[:, 0]])
            if len(shafts) == 4:
                break
    ids = {v[0] for v in supports.values()}
    for i in range(0, len(ids), 32):
        studio.measure_joints(" ".join(sorted(ids)[i : i + 32]))
    studio.ws.references["refs/interfaces.json"] = json.dumps(supports)
    return (
        f"Free top studs [cellX,cellZ,seatH] {studs}. Other candidate sites "
        "[support index,kind,index,XYZ,axis or span] in LDU. Clearance checked after placement. "
        + json.dumps(candidates, separators=(",", ":"))
        + (
            " Axles [support,part,half-length,centerXYZ,X axis] LDU, test clearance and occupied intervals: "
            + json.dumps(shafts, separators=(",", ":"))
            if shafts
            else ""
        )
    )


def reservations(studio, tasks, plan):
    index = len(tasks) - 1
    required = [
        (i, to, x, z, h)
        for i, module in enumerate(plan.modules[: index + 1])
        for to, x, z, h in module.reserve
        if to >= index
    ]
    if not required:
        return
    parts = [p for t in tasks for p in t.parts]
    starts = np.cumsum([0] + [len(t.parts) for t in tasks])
    used = {}
    contacts(parts, studio.profiles, used)
    free = {
        (i, xyz)
        for i, kind, _, xyz, axis in open_ports(studio, parts)
        if kind == "stud" and axis == (0, -1, 0)
    }
    errors = []
    for src, to, x, z, h in required:
        site = (20 * x + 10, -8 * h, 20 * z + 10)
        owner = range(starts[src], starts[src + 1])
        if to == index:
            if not any(a in owner and b >= starts[index] and site in pts for (a, b), pts in used.items()):
                errors.append(f"Task {to} must engage the reserved stud {x, z, h} on task {src}.")
            continue
        if not any((i, site) in free for i in owner):
            errors.append(f"Leave the planned stud {x, z, h} free on task {src} for task {to}.")
            continue
        # A socket at this location must be able to approach from above. This
        # probe doesn't consume inventory. The actual assembly gets a fresh sweep.
        probe = Piece("3024.dat", 0, np.array(site) - [0, 8, 0], np.eye(3))
        bodies = DualResolutionBodies([*parts, probe], studio.profiles)
        if bodies.blocker(len(parts), (0, -1, 0), set(range(len(parts)))) is not None:
            errors.append(f"Clear the insertion path above {x, z, h} for task {to}.")
    if errors:
        raise ValueError(" ".join(errors[:12]))


def _spacers(stock, color, top, height):
    """A column one to three plates high with its top contact at the supplied LDU position."""
    pid = "3005" if height == 3 else "3024"
    if color not in stock.get(pid, ()):
        return []
    return [
        Piece(pid + ".dat", color, np.array(top) + [0, step * 8, 0], np.eye(3))
        for step in range(2 if height == 2 else 1)
    ]


def pad_seats(studio, task, module):
    """Propose same-color spacers on a directly aligned stud, never move an intended seat.

    A spacer is part of the loose core. The caller rebuilds and rechecks it before
    accepting anything, including quantities, all insertion paths and visual review.
    """
    if not module.reserve:
        return None
    stock = json.loads(studio.ws.read("refs/stock.json"))
    parts = task.parts
    free = {
        xyz: parts[i]
        for i, kind, _, xyz, axis in open_ports(studio, parts)
        if kind == "stud" and axis == (0, -1, 0) and parts[i].section == "main.ldr"
    }
    pads = []
    for _, x, z, h in module.reserve:
        at = (20 * x + 10, -8 * h, 20 * z + 10)
        if at in free:
            continue
        for gap in (1, 2, 3):
            if base := free.get((at[0], at[1] + gap * 8, at[2])):
                pads.extend(_spacers(stock, base.color, at, gap))
                break
    if pads:
        return {**task.groups, "main.ldr": [*task.groups["main.ldr"], *pads]}
    return None


def nearby_seats(studio, tasks, plan):
    """Offer adjacent mounting studs before a builder freezes an internal interface.

    Keep height and explicit constraints unchanged. Use only opt-in movable
    internal seats. The whole model must still pass the same probe and engagement
    checks, and all subsequent builders see the resolved coordinates.
    """
    current = len(tasks) - 1
    module = plan.modules[current]
    if not module.flexible_seats or not module.reserve:
        return None
    parts = [p for task in tasks for p in task.parts]
    start = len(parts) - len(tasks[-1].parts)
    free = {
        (x / 20 - 0.5, z / 20 - 0.5, -y / 8)
        for i, kind, _, (x, y, z), axis in open_ports(studio, parts)
        if i >= start and kind == "stud" and axis == (0, -1, 0)
    }
    occupied = {(x, z, h) for task in plan.modules for _, x, z, h in task.reserve}
    result = []
    for to, x, z, h in module.reserve:
        if (x, z, h) in free:
            result.append((to, x, z, h))
            continue
        optional = [(x + dx, z + dz, h) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        if seat := next((s for s in optional if s in free and s not in occupied), None):
            occupied.add(seat)
            result.append((to, *seat))
        else:
            return None
    if result == module.reserve:
        return None
    trial = plan.model_copy(deep=True)
    trial.modules[current].reserve = result
    reservations(studio, tasks, trial)
    return result


def _vertical_joins(parts, stock, studs, sockets, owner):
    for at, i in studs.items():
        x, y, z = at
        for gap in (1, 2, 3):
            end = x, y - gap * 8, z
            j = sockets.get(end)
            if j is not None and owner[i] != owner[j]:
                if pads := _spacers(stock, parts[i].color, end, gap):
                    yield i, j, at, end, pads
                break


def _straps(parts, stock, sites, owner, above, step=0):
    """Span neighboring like-facing ports. Level the recessed side with matching plates."""
    from ..kit import I, ry

    pid = str(grid.P[2, 1])
    colors = stock.get(pid, ())
    if not colors:
        return
    for at, i in sites.items():
        x, y, z = at
        other = y + step * 8
        for end, rot in (((x + 20, other, z), I), ((x, other, z + 20), ry(90))):
            j = sites.get(end)
            if j is None or owner[i] == owner[j]:
                continue
            color = next((c for c in (parts[i].color, parts[j].color) if c in colors), None)
            if color is None:
                continue
            top, bottom = sorted((y, other))
            origin = (np.array(at) + end) / 2
            origin[1] = top - 8 if above else bottom
            strap = Piece(pid + ".dat", color, origin, np.reshape(rot, (3, 3)))
            pads = []
            if step:
                level = top if above else bottom
                point, index = (at, i) if y != level else (end, j)
                pads = _spacers(stock, parts[index].color, (point[0], top, point[2]), abs(step))
                if not pads:
                    continue
            yield i, j, at, end, [strap, *pads]


def _clearance(studio, direct):
    """Screen small supports against the original floor and nearby solid geometry."""
    bounds = boxes(studio.lib, direct)
    floor = bounds[:, 1, 1].max()

    def clear(pieces, installed):
        low, high = boxes(studio.lib, pieces).transpose(1, 0, 2)
        if high[:, 1].max() > floor:
            return False
        near = (bounds[:, 0] < high.max(axis=0)) & (bounds[:, 1] > low.min(axis=0))
        local = [*pieces, *installed, *(direct[i] for i in np.flatnonzero(near.all(axis=1)))]
        bodies = DualResolutionBodies(local, studio.profiles)
        return not any(i < len(pieces) or j < len(pieces) for i, j in bodies.collisions())

    return clear


def _span(owner, joins, *, clear=None):
    """Use each free site once and stop as soon as every component is tied in."""
    used, additions = set(), []
    parent = list(range(max(owner.values()) + 1))
    for i, j, at, end, pieces in joins:
        a, b = parent[owner[i]], parent[owner[j]]
        if a == b or at in used or end in used:
            continue
        if clear is not None and not clear(pieces, additions):
            continue
        additions.extend(pieces)
        used.update((at, end))
        parent = [a if v == b else v for v in parent]
        if len(set(parent)) == 1:
            return additions
    return []


def tie_seams(studio, groups, *, cuts=()):
    """Propose stocked, pose-preserving supports inside a loose core.

    Try a single level first. A stepped joint can also use a short column
    or a strap at different seat heights. The entire proposal must pass
    the normal collision, installation, inventory and load checks.
    """
    from ..assembly.order import components

    direct = [p for p in groups["main.ldr"] if p.name not in groups]
    links = contacts(direct, studio.profiles)
    for i, j in cuts:
        del links[i][j], links[j][i]
    islands = components(links)
    if not 2 <= len(islands) <= 12:
        return
    owner = {i: n for n, island in enumerate(islands) for i in island}
    stock = json.loads(studio.ws.read("refs/stock.json"))
    ports = list(open_ports(studio, direct))
    studs = {at: i for i, k, _, at, axis in ports if k == "stud" and axis == (0, -1, 0)}
    sockets = {at: i for i, k, _, at, axis in ports if k == "socket" and axis == (0, 1, 0)}
    if cuts and sockets:
        ground = max(at[1] for at in sockets)
        sockets = {at: i for at, i in sockets.items() if at[1] < ground}
    levels = [(studs, True), (sockets, False)]
    offered = []
    # A level underside strap can become the only point of contact with
    # the table. Apply the same clearance and floor test as for stepped ties.
    clear = _clearance(studio, direct)
    for sites, above in levels:
        if plates := _span(owner, _straps(direct, stock, sites, owner, above), clear=clear):
            offered.append(plates)
            yield {**groups, "main.ldr": [*groups["main.ldr"], *plates]}
    if cuts:
        return
    joins = chain(
        _vertical_joins(direct, stock, studs, sockets, owner),
        *(
            _straps(direct, stock, sites, owner, above, step)
            for step in (0, 1, -1, 2, -2)
            for sites, above in levels
        ),
    )
    pieces = _span(owner, islice(joins, 128), clear=clear)
    if pieces and not any(poses(pieces) == poses(old) for old in offered):
        yield {**groups, "main.ldr": [*groups["main.ldr"], *pieces]}
