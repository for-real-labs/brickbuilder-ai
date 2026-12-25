"""Recover unlabelled, repeated details without changing a single physical pose."""

import re
from collections import defaultdict
from dataclasses import replace

from ..assembly.fit import contacts
from ..geometry import Piece, poses
from . import assembly


def _branch(links, mount, foot):
    """A detachable branch has only one pair of parts crossing its cut.

    That pair can share many studs. Bound each search even in a solid lattice.
    """
    found = {foot}
    queue = [foot]
    for i in queue:
        for j in links[i]:
            if j == mount:
                if i != foot:
                    return None
                continue
            if j not in found:
                if len(found) >= 48:
                    return None
                found.add(j)
                queue.append(j)
    return queue


def _motifs(studio, parts):
    links = contacts(parts, studio.profiles)
    candidates = defaultdict(list)
    for parent, neighbors in enumerate(links):
        for foot in neighbors:
            indices = _branch(links, parent, foot)
            if not indices or not 3 <= len(indices) <= (len(parts) - 1) // 2:
                continue
            base = parts[foot]
            local = [
                replace(
                    parts[i],
                    xyz=base.rotation.T @ (parts[i].xyz - base.xyz),
                    rotation=base.rotation.T @ parts[i].rotation,
                )
                for i in indices
            ]
            if len({p.name for p in local}) < 2:
                continue
            signature = frozenset(poses(local).items())
            candidates[signature].append((set(indices), base, local))
    return sorted((v for v in candidates.values() if len(v) > 1), key=lambda v: -len(v) * len(v[0][0]))


def _label(studio, local):
    """Use the most distinctive element to label the repeated group."""
    titles = [studio.lib.titles[p.name].lower() for p in local]

    def specificity(title):
        return (title.startswith(("brick ", "plate ", "tile ")), "with" in title, len(title))

    selected = min(titles, key=specificity)
    label = re.split(r"\s+\d", selected, 1)[0]
    return re.sub("[^a-z0-9]+", "-", label).strip("-")[:16] or "detail"


def factor(studio, previous, task, title):
    """Prefer authored hierarchy. A flat task is already checked before this optional pass."""
    if len(task.groups) != 1 or len(task.parts) < 7:
        return task
    parts = task.groups["main.ldr"]
    used, names, mounts = set(), {}, []
    for copies in _motifs(studio, parts):
        chosen = []
        pending = used.copy()
        for indices, base, local in copies:
            if not pending.intersection(indices) and len(pending) + len(indices) < len(parts):
                pending.update(indices)
                chosen.append((base, local))
        if len(chosen) < 2 or len(mounts) + len(chosen) > 24:
            continue
        used = pending
        _, local = chosen[0]
        key = f"{_label(studio, local)}-{len(names) + 1}.ldr"
        names[key] = local
        mounts.extend(Piece(key, 16, base.xyz, base.rotation) for base, _ in chosen)
    if not mounts:
        return task
    core = [p for i, p in enumerate(parts) if i not in used]
    groups = {"main.ldr": [*core, *mounts], **names}
    try:
        checked = assembly.check_task(studio, previous, groups, title, task.code, task.option)
    except ValueError:
        # Some identical groups must be threaded together piece by piece.
        return task
    if poses(checked.parts) != poses(task.parts):
        return task
    return replace(checked, adjusted_seats=task.adjusted_seats)
