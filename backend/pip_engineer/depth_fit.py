"""Replace parallel stud pivots with depth-bearing assemblies on compatible models."""

import json
from dataclasses import dataclass, replace
from functools import lru_cache

import networkx as nx
import numpy as np

from .fanfit import hits, make_pose, neighbors
from .fit import pivot_groups, verify
from .frames import frame, swivel_geometry
from .infill import bounds
from .layout import column, seats
from .surfaces import crossings
from .twin_tips import TEETH
from .workshop import instances


@dataclass
class Branch:
    anchor: int
    members: list
    remove: list
    origin: np.ndarray
    basis: np.ndarray
    lane: int


def branches(parts, pairs):
    """Recognize an opposed fan and a separate paired projection by geometry."""
    graph = nx.Graph(pairs)
    groups, _ = neighbors(parts, pairs)
    for anchor, group in pivot_groups(parts, pairs):
        tips = [parts[i] for i in group if parts[i].part in TEETH]
        if len(tips) == 2 and all(abs(q.matrix[2, 2]) < 0.01 for q in tips):
            groups[anchor] = sorted(group)
    for a, g in groups.items():
        if parts[a].part != "85861":
            continue
        shaft = column(parts, graph, a, g)
        if not shaft:
            continue
        indices, origin = shaft
        tips = [parts[i] for i in g if parts[i].part in TEETH]
        if len(tips) == 2:
            m = tips[0].matrix @ np.array(frame(yaw=90)[1])
            lane = 0
        elif parts[g[-1]].part == "3565" and parts[g[0]].part in {"3710", "3666"}:
            m = parts[g[0]].matrix
            lane = int(np.sign(m[:, 2] @ (parts[g[-1]].xyz - parts[a].xyz)))
            if not lane:
                continue
        else:
            continue
        if m[2, 1] < 0.999 or abs(m[2, 0]) > 0.01:
            continue
        yield Branch(a, g, indices, origin, m, lane)


@lru_cache(maxsize=128)
def joint(angle, side, reach):
    return [
        (pid, np.array(pos), np.array(mat))
        for pid, (pos, mat) in swivel_geometry(angle, side, reach)
    ]


def profile(parts, arm, angle, side, lift, reach, offset):
    """Assemble the angled stud and seat a real underside socket on it."""
    m = arm.basis
    anchor = parts[arm.anchor]
    turn = m @ frame(roll=angle)[1] @ m.T
    row = [replace(anchor, xyz=-8 * j * m[:, 1]) for j in range(1, lift + 1)]
    origin = row[-1].xyz
    row.extend(
        replace(anchor, part=pid, xyz=origin + m @ xyz, matrix=m @ matrix)
        for pid, xyz, matrix in joint(angle, side, reach)
    )
    mount = row[-1].xyz + 20 * offset * m[:, 2]
    for i in arm.members:
        q = parts[i]
        row.append(
            replace(q, xyz=mount + turn @ (q.xyz - anchor.xyz), matrix=turn @ q.matrix)
        )
    return row


def choose(parts, arm, scene, relocate):
    fixed = [q for i, q in enumerate(scene) if q is not None and i not in arm.remove]
    lo, hi = bounds(fixed)
    sites = [arm.origin]
    if relocate:
        sites = [
            np.array(x)
            for x in sorted(seats(fixed))
            if abs(x[2] - arm.origin[2]) <= 8 and np.linalg.norm(arm.origin - x) < 47
        ]
    lane = arm.lane
    lifts = [
        (1, 1),
        (2, 2),
        (3, 1),
        (4, 2),
        (1, 3),
        (2, 4),
        (3, 4),
        (1, 5),
        (6, 4),
        (7, 3),
    ]
    if relocate:
        lifts = [(2, 1), (3, 1), (4, 2), (3, 4), (6, 4), (7, 3), (5, 1), (9, 3)]
    options = []
    old = np.stack([parts[i].xyz for i in arm.members])
    for angle in [28, 20, 36, 15] if lane else [-38, -30, -24, -45]:
        for side in (lane, -lane) if lane else (-1, 1):
            for offset in [-lane, 0] if lane else [-1, 0, 1]:
                for lift, reach in lifts:
                    key = (angle, side, lift, reach, offset)
                    row = profile(parts, arm, *key)
                    delta = np.stack([q.xyz for q in row[-len(old) :]]) - old
                    # Keep the projected footprint while gaining sweep. Prefer short supports.
                    for site in sites:
                        displacement = delta + site
                        cost = (
                            np.linalg.norm(displacement[:, :2], axis=1).mean()
                            + abs(abs(angle) - (28 if lane else 36)) * 0.7
                            + abs(displacement[:, 2].mean())
                            * (0.08 if relocate else 0.1)
                            + reach * 0.25
                        )
                        options.append((cost, key, site, row))
    for _, key, site, row in sorted(options, key=lambda x: x[0]):
        moved = [replace(q, xyz=q.xyz + site) for q in row]
        if (
            hits(make_pose(moved), fixed, lo, hi)
            or next(crossings(moved), None) is not None
        ):
            continue
        return key, site, moved


def fit(parts, pairs):
    arms = list(branches(parts, pairs))
    fans = [arm for arm in arms if arm.lane]
    if not 4 <= len(fans) <= 16 or len({np.sign(arm.basis[0, 0]) for arm in fans}) != 2:
        return
    if len(set().union(*(a.remove for a in arms))) != sum(len(a.remove) for a in arms):
        return
    scene = parts.copy()
    changes = []
    failed = []
    for relocate in [False, True]:
        order = (
            failed
            if relocate
            else sorted(arms, key=lambda a: (bool(a.lane), a.origin[1]))
        )
        for arm in order:
            result = choose(parts, arm, scene, relocate)
            if result is None:
                if not relocate and arm.lane:
                    failed.append(arm)
                continue
            (angle, side, lift, reach, offset), site, moved = result
            for i in arm.remove:
                scene[i] = None
            scene.extend(moved)
            changes.append(
                {
                    "anchor": arm.anchor,
                    "section": parts[arm.anchor].section,
                    "sweep": angle,
                    "site": site.tolist(),
                    "side": side,
                    "lift": lift,
                    "reach": reach,
                    "offset": offset,
                }
            )
    if changes:
        return [q for q in scene if q is not None], {"swivels": changes}


def candidate(workshop, source, dest):
    if not {"87087", "85861", "3565"} <= (
        getattr(workshop, "allowed_ids", None) or set()
    ):
        return
    info = json.loads((source / "parts.json").read_text())
    if info["counts"].get("3565", 0) < 4:
        return
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(path.read_text())
    if result.error or not result.build:
        return
    proposed = fit(instances(result.build), info["joints"])
    if proposed and verify(workshop, dest, *proposed):
        return dest
