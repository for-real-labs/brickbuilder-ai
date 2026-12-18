"""Previously verified mounting pairs on the registered Brickwith vehicles.

Only the indices refer to the source model. Match each endpoint by mold and
pose, so repaints and partial edits retain existing joints. New, moved and
replaced parts must establish their own connections.
"""

from functools import lru_cache
from hashlib import sha256
import json


def _pose(p):
    return p.part, *p.position, *p.matrix


@lru_cache(maxsize=3)
def _approved(example):
    from .full_vehicle import VEHICLES, load_vehicle

    path = VEHICLES / (example.set_id + ".joints.json")
    if not path.exists():
        return None
    record = json.loads(path.read_text())
    if record["sha256"] != sha256((VEHICLES / (example.set_id + ".mpd")).read_bytes()).hexdigest():
        return None
    rows = load_vehicle(example).rows
    return {_pose(row): i for i, row in enumerate(rows)}, record["pairs"]


def retained_mounts(placements):
    from .full_vehicle import BRACED_SIAN, MUSTANG, SIAN

    if len(placements) < 100:
        return set()
    pairs = set()
    for example in (MUSTANG, SIAN, BRACED_SIAN):
        approved = _approved(example)
        if not approved:
            continue
        poses, mounts = approved
        retained = {poses[_pose(p)]: i for i, p in enumerate(placements) if _pose(p) in poses}
        for first, second in mounts:
            if first in retained and second in retained:
                pairs.add(tuple(sorted((retained[first], retained[second]))))
    return pairs


@lru_cache(maxsize=1)
def _reviewed_paths():
    """Index the registered guide by moving part and both legs of its approach."""
    from .full_vehicle import MUSTANG
    from .vehicle_workshop import workshop

    if not _approved(MUSTANG):
        return {}
    guide = workshop(MUSTANG.set_id)["model"].guide
    installed, routes = {}, {}
    for op in guide.operations:
        fixed = installed.get(op.scope, 0)
        motion = op.motion
        if fixed:
            for i in op.members:
                key = i, motion.direction, motion.approach, motion.distance, motion.tyre
                routes[key] = routes.get(key, 0) | fixed
        for i in op.members:
            fixed |= 1 << i
        installed[op.scope] = fixed
    return routes


def reviewed_paths(placements):
    """Return previously checked obstacles only for exact, unchanged placement paths."""
    from .full_vehicle import MUSTANG

    if len(placements) < 100 or not (approved := _approved(MUSTANG)):
        return {}
    poses, _ = approved
    return {i: poses[_pose(p)] for i, p in enumerate(placements) if _pose(p) in poses}


def reviewed_pair(original, i, j, motion):
    if i not in original or j not in original:
        return False
    key = original[i], motion.direction, motion.approach, motion.distance, motion.tyre
    return bool(_reviewed_paths().get(key, 0) & (1 << original[j]))
