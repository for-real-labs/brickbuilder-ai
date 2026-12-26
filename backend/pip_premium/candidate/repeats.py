"""Recover unlabelled, repeated details without changing a single physical pose."""

import re
from collections import Counter, defaultdict
from dataclasses import replace

from ..assembly.fit import DualResolutionBodies, contacts
from ..assembly.order import components
from ..geometry import Piece, expand, poses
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


def _sections(links, parts, axis=1):
    """Recover multi-stud repeats on both sides of a construction seam.

    A group has to detach by a common motion, not merely share a bounding
    box with a second group. This inexpensive search only proposes cuts.
    """
    levels = defaultdict(list)
    for i, part in enumerate(parts):
        levels[round(float(part.xyz[axis]), 3)].append(i)
    heights = sorted(levels)
    if len(heights) > 128:
        return
    seen = set()
    for sign in (1, -1):
        outward = tuple(-sign if k == axis else 0 for k in range(3))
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
                if not (5 if axis == 1 else 2) <= len(queue) <= min(240, (len(parts) - 1) // 2):
                    continue
                members = frozenset(queue)
                if members in seen:
                    continue
                seen.add(members)
                if any(
                    outward not in axes for i in members for j, axes in links[i].items() if j not in members
                ):
                    continue
                # Deterministic translation-invariant anchor. Preserve the real
                # rotation of every part, including rotationally symmetric tiles.
                base = min(members, key=lambda i: (parts[i].name, parts[i].color, *parts[i].xyz))
                yield members, base


def _local(parts, indices, base):
    return [
        replace(
            parts[i],
            xyz=base.rotation.T @ (parts[i].xyz - base.xyz),
            rotation=base.rotation.T @ parts[i].rotation,
        )
        for i in sorted(indices)
    ]


def collect_trim(studio, groups):
    """Move detached clusters into their sole owner's frame without changing any pose.

    Two copies of the same assembly must acquire identical trim. Leave shared
    braces and asymmetric mounts alone. A proposal still needs a full build.
    """
    if not (flat := assembly.flat_root(groups)):
        return None
    core, mounts = flat
    parts = expand({**groups, "main.ldr": core + mounts})
    links = contacts(parts, studio.profiles)
    primary, *clusters = components(links, range(len(core)))
    if not clusters:
        return None
    owner = [n for n, mount in enumerate(mounts) for _ in groups[mount.name]]
    additions = [[] for _ in mounts]
    for cluster in clusters:
        neighbors = {owner[j - len(core)] for i in cluster for j in links[i] if j >= len(core)}
        if len(neighbors) != 1:
            return None
        n = neighbors.pop()
        additions[n].extend(_local(core, cluster, mounts[n]))
    result = {**groups, "main.ldr": [core[i] for i in sorted(primary)] + mounts}
    claims = {}
    for mount, trim in zip(mounts, additions):
        signature = poses(trim)
        if claims.setdefault(mount.name, signature) != signature:
            return None
        result[mount.name] = groups[mount.name] + trim
    return result if poses(expand(result)) == poses(parts) else None


def _related(parts, columns):
    """Propose separately built variations on the same footprint and mounting level.

    An internal bond, accent colour or handed part can differ. Never reuse
    geometry or copy counts across variants. The footprint is a search key,
    not a certificate of fit.
    """
    for group in columns.values():
        if len(group) < 2:
            continue
        families = []
        for copy in group:
            counts = Counter(parts[i].name for i in copy[0])
            for template, family in families:
                if 3 * sum((template & counts).values()) >= 2 * max(len(copy[0]), len(family[0][0])):
                    family.append(copy)
                    break
            else:
                families.append((counts, [copy]))
        for _, family in families:
            if len(family) > 1 and len({frozenset(poses(local).items()) for _, _, local in family}) > 1:
                yield family


def _motifs(studio, parts):
    links = contacts(parts, studio.profiles)
    candidates = defaultdict(list)
    columns = defaultdict(list)
    seen = set()

    def record(indices, foot, vertical=False):
        if indices in seen:
            return
        seen.add(indices)
        base = parts[foot]
        if len({parts[i].name for i in indices}) < 2:
            return
        local = _local(parts, indices, base)
        signature = frozenset(poses(local).items())
        copy = indices, base, local
        candidates[signature].append(copy)
        if vertical and len(indices) >= 16:
            xs, ys, zs = zip(*(parts[i].xyz for i in indices))
            if max(ys) - min(ys) >= 48:
                span = sorted((max(xs) - min(xs), max(zs) - min(zs)))
                key = tuple(round(float(v), 3) for v in (min(ys), max(ys), *span))
                columns[key].append(copy)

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
    for axis in (1, 0, 2):
        if axis != 1 and not any(abs(p.rotation[axis, 1]) > 0.9999 for p in parts):
            continue
        for indices, foot in _sections(links, parts, axis):
            record(indices, foot, vertical=axis == 1)
    matches = [v for v in candidates.values() if len(v) > 1]
    matches.extend(_related(parts, columns))
    return sorted(matches, key=lambda v: -sum(len(row[0]) for row in v))


def _label(studio, local):
    """Use the most distinctive element to label the repeated group."""
    ids = {p.name for p in local}
    if ids & {"78443.dat", "78444.dat", "43722.dat", "43723.dat"}:
        return "tapered-panel"
    if "87081.dat" in ids and "4032a.dat" in ids:
        return "drum"
    if "92950.dat" in ids:
        return "arch"
    if "3648.dat" in ids:
        return "gear"
    if ids & {"18977.dat", "92402.dat"}:
        return "wheel"
    if "4740.dat" in ids:
        return "dish"
    titles = [studio.lib.titles[p.name].lower().strip("~ ") for p in local]
    titles = [name for name in titles if not name.startswith(("moved to", "alias of"))] or ["detail"]

    def specificity(title):
        return (title.startswith(("brick ", "plate ", "tile ")), "with" in title, len(title))

    selected = min(titles, key=specificity)
    label = re.split(r"\s+\d", selected, 1)[0]
    return re.sub("[^a-z0-9]+", "-", label).strip("-")[:16] or "detail"


def _remaining_core(links, pending, ids):
    """Carry small captive trim with a large branch, never leave it floating."""
    fixed = pending - ids
    adjacent = {j for i in ids for j in links[i] if j in fixed}
    if not adjacent:
        return None
    # Most cuts leave a single core. Stop as soon as the neighbours meet.
    components = []
    while adjacent:
        queue = [adjacent.pop()]
        reached = set(queue)
        for i in queue:
            if not adjacent and not components:
                return fixed
            for j in links[i]:
                if j in fixed and j not in reached:
                    reached.add(j)
                    adjacent.discard(j)
                    queue.append(j)
        if len(ids) < 16:
            return None
        components.append(reached)
    largest = max(components, key=len)
    if len(largest) * 2 <= len(fixed) or len(fixed) - len(largest) > min(32, len(ids) // 2):
        return None
    return largest


def _removable(studio, parts, motifs):
    """Filter trapped instances before one bad copy can spoil an entire family.

    Remove only units that can leave through the complete model, in reverse
    installation order. Keep a connected core after every cut. This proposes
    an order only. The checked hierarchy still needs the forward installation.
    """
    links = contacts(parts, studio.profiles)
    bodies = DualResolutionBodies(parts, studio.profiles)
    core = set(range(len(parts)))
    selected = []
    total = 0
    for family in motifs:
        pending = core.copy()
        accepted = []
        for copy in family:
            ids = copy[0]
            if not ids < pending:
                continue
            fixed = _remaining_core(links, pending, ids)
            if not fixed:
                continue
            if len(fixed) + len(ids) != len(pending):
                ids = frozenset(pending - fixed)
                copy = ids, copy[1], _local(parts, ids, copy[1])
            joints = [choices for i in ids for j, choices in links[i].items() if j in fixed]
            if not joints or not any(
                all(bodies.blocker(i, axis, fixed) is None for i in ids)
                for axis in sorted(set.intersection(*joints))
            ):
                continue
            accepted.append(copy)
            pending = fixed
        if len(accepted) > 1 and total + len(accepted) < 128:
            selected.append(accepted[::-1])
            core = pending
            total += len(accepted)
    return selected[::-1]


def factor(studio, previous, task, title):
    """Factor a checked loose core without changing the builder's own installations."""
    # The shared clearance graph covers a single level of installations.
    # A nested or externally mounted design keeps its authored sequence.
    if len(task.groups) > 1 and (
        previous
        or any(p.name in task.groups for key, rows in task.groups.items() if key != "main.ldr" for p in rows)
    ):
        return task
    parts = [p for p in task.core_rows if p.name not in task.groups]
    if len(parts) < 7:
        return task
    motifs = _motifs(studio, parts)
    if not motifs:
        return task
    # Prefer the largest number of covered placements. Isolate incompatible
    # motifs before giving up on all the other independently removable details.
    best = _removable(studio, parts, motifs) if not previous else motifs
    for selection in (best, *([group] for group in motifs[:2] if len(motifs) > 1 or not best)):
        result = _try(studio, previous, task, title, parts, selection)
        if result is not task:
            return result
    return task


def _try(studio, previous, task, title, parts, motifs):
    names = {key: rows for key, rows in task.groups.items() if key != "main.ldr"}
    authored = [p for p in task.groups["main.ldr"] if p.name in names]
    remaining = (24 if previous else 127) - len(authored)
    used, mounts = set(), []
    for copies in motifs:
        chosen = []
        pending = used.copy()
        for indices, base, local in copies:
            if not pending.intersection(indices) and len(pending) + len(indices) < len(parts):
                pending.update(indices)
                chosen.append((base, local))
        if len(chosen) < 2 or len(mounts) + len(chosen) > remaining:
            continue
        signatures = [frozenset(poses(local).items()) for _, local in chosen]
        if len(names) + len(set(signatures)) > 63:
            continue
        used = pending
        keys = {}
        for (base, local), signature in zip(chosen, signatures):
            if signature not in keys:
                label = _label(studio, local)
                number = len(names) + 1
                while f"{label}-{number}.ldr" in names:
                    number += 1
                key = f"{label}-{number}.ldr"
                names[key] = local
                keys[signature] = key
            mounts.append(Piece(keys[signature], 16, base.xyz, base.rotation))
    if not mounts:
        return task
    core = [p for i, p in enumerate(parts) if i not in used]
    # Build the whole original core before any named child, just as in
    # check_task. All authored children keep their original relative order.
    groups = {"main.ldr": [*core, *mounts, *authored], **names}
    try:
        checked = assembly.check_task(studio, previous, groups, title, task.code, task.option, repeats=True)
        if task.finishing:
            checked = assembly.close(studio, checked, task.groups["main.ldr"][-task.finishing :])
    except ValueError:
        # Some identical groups must be threaded together piece by piece.
        return task
    if poses(checked.parts) != poses(task.parts):
        return task
    return replace(checked, adjusted_seats=task.adjusted_seats)
