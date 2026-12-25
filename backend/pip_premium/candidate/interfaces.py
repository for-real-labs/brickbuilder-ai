"""Expose only measured connector candidates. Test reserved seats with a physical probe."""

import json
from collections import Counter

import numpy as np

from .. import grid
from ..assembly import modules
from ..assembly.fit import DualResolutionBodies, contacts
from ..assembly.wheels import AXLES, SHORT_AXLES
from ..geometry import Piece
from .shapes import SHAPES
from .studies import open_ports


def setup(studio):
    stock = json.loads(studio.ws.read("refs/stock.json"))
    ids = list(
        dict.fromkeys(
            [
                *SHAPES,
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
                pid = "3005" if gap == 3 else "3024"
                if base.color not in stock.get(pid, ()):
                    break
                for step in range(2 if gap == 2 else 1):
                    pads.append(Piece(pid + ".dat", base.color, np.array(at) + [0, step * 8, 0], np.eye(3)))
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


def tie_seams(studio, groups, *, cuts=()):
    """Bridge adjacent open studs or underside sockets across disconnected seams.

    Add only one two-stud plate per join, using a color already on that seam.
    Try both sides independently. No original placement moves. The proposed
    core still has to pass all geometry, stock, accessibility and review gates.
    """
    from ..assembly.order import components
    from ..kit import I, ry

    pid = grid.P[2, 1]
    colors = json.loads(studio.ws.read("refs/stock.json")).get(str(pid), [])
    if not colors:
        return
    direct = [p for p in groups["main.ldr"] if p.name not in groups]
    links = contacts(direct, studio.profiles)
    for i, j in cuts:
        del links[i][j], links[j][i]
    islands = components(links)
    if not 2 <= len(islands) <= 12:
        return
    ports = list(open_ports(studio, direct))
    for kind, normal in (("stud", (0, -1, 0)), ("socket", (0, 1, 0))):
        sites = {at: i for i, k, _, at, axis in ports if k == kind and axis == normal}
        if cuts and kind == "socket" and sites:
            ground = max(at[1] for at in sites)
            sites = {at: i for at, i in sites.items() if at[1] < ground}
        owner = {index: n for n, part_set in enumerate(islands) for index in part_set}
        plates, used = [], set()
        for at, i in sites.items():
            if at in used:
                continue
            x, y, z = at
            for end, rot in (((x + 20, y, z), I), ((x, y, z + 20), ry(90))):
                if end not in sites or end in used:
                    continue
                j = sites[end]
                if owner[i] == owner[j]:
                    continue
                color = next((c for c in (direct[i].color, direct[j].color) if c in colors), None)
                if color is None:
                    continue
                origin = (np.array(at) + end) / 2
                if kind == "stud":
                    origin[1] -= 8
                plates.append(Piece(f"{pid}.dat", color, origin, np.reshape(rot, (3, 3))))
                used.update([at, end])
                a, b = owner[i], owner[j]
                owner = {key: a if v == b else v for key, v in owner.items()}
                break
        if len(plates) == len(islands) - 1:
            yield {**groups, "main.ldr": [*groups["main.ldr"], *plates]}
