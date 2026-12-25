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


def _sections(links, parts):
    """Recover multi-stud repeats on both sides of horizontal construction seams.

    A group has to detach by a common motion, not merely share a bounding
    box with a second group. This inexpensive search only proposes cuts.
    """
    levels = defaultdict(list)
    for i, part in enumerate(parts):
        levels[round(float(part.xyz[1]), 3)].append(i)
    heights = sorted(levels)
    if len(heights) > 128:
        return
    seen = set()
    for sign in (1, -1):
        active = set()
        for h in heights[::sign][:-1]:
            active.update(levels[h])
            pending = set(active)
            while pending:
                queue = [pending.pop()]
                for i in queue:
                    for j in links[i]:
                        if j in pending:
                            pending.remove(j)
                            queue.append(j)
                if not 5 <= len(queue) <= min(240, (len(parts) - 1) // 2):
                    continue
                members = frozenset(queue)
                if members in seen:
                    continue
                seen.add(members)
                if any(
                    (0, -sign, 0) not in axes
                    for i in members
                    for j, axes in links[i].items()
                    if j not in members
                ):
                    continue
                # Deterministic translation-invariant anchor. Preserve the real
                # rotation of every part, including rotationally symmetric tiles.
                base = min(members, key=lambda i: (parts[i].name, parts[i].color, *parts[i].xyz))
                yield members, base


def _motifs(studio, parts):
    links = contacts(parts, studio.profiles)
    candidates = defaultdict(list)
    seen = set()

    def record(indices, foot):
        if indices in seen:
            return
        seen.add(indices)
        base = parts[foot]
        if len({parts[i].name for i in indices}) < 2:
            return
        local = [
            replace(
                parts[i],
                xyz=base.rotation.T @ (parts[i].xyz - base.xyz),
                rotation=base.rotation.T @ parts[i].rotation,
            )
            for i in sorted(indices)
        ]
        signature = frozenset(poses(local).items())
        candidates[signature].append((indices, base, local))

    for parent, neighbors in enumerate(links):
        for foot in neighbors:
            indices = _branch(links, parent, foot)
            if not indices or len(indices) > (len(parts) - 1) // 2:
                continue
            # A tyre on a hub is an independently fitted pair even when
            # its carrier is captive in the chassis.
            if len(indices) >= 3 or (
                len(indices) == 2
                and any(studio.lib.titles[parts[i].name].startswith("Tyre ") for i in indices)
            ):
                record(frozenset(indices), foot)
    for indices, foot in _sections(links, parts):
        record(indices, foot)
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
    motifs = _motifs(studio, parts)
    if not motifs:
        return task
    # Prefer the largest number of covered placements. Isolate incompatible
    # motifs before giving up on all the other independently removable details.
    for selection in (motifs, *([group] for group in motifs[:2] if len(motifs) > 1)):
        result = _try(studio, previous, task, title, parts, selection)
        if result is not task:
            return result
    return task


def _try(studio, previous, task, title, parts, motifs):
    used, names, mounts = set(), {}, []
    for copies in motifs:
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
