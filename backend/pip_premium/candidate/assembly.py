"""Keep design tasks, local MPD definitions and checked physical instances distinct."""

import re
from collections import Counter
from dataclasses import dataclass, replace

import numpy as np

from ..assembly import Move, _directions, modules, row
from ..assembly.fit import DualResolutionBodies, contacts
from ..assembly.order import components
from ..geometry import Piece, expand, poses, sections
from . import motion, replay, strength


@dataclass(frozen=True)
class Task:
    groups: dict
    units: tuple
    names: dict
    code: str
    option: int
    adjusted_seats: tuple = ()
    finishing: int = 0

    @property
    def core_rows(self):
        root = self.groups["main.ldr"]
        return root[: -self.finishing] if self.finishing else root

    @property
    def parts(self):
        return [p for u in self.units for p in u.parts]


def _strength(studio, fixed, parts, *, measured=None):
    if not fixed or len(parts) < 8:
        return
    if measured is None:
        sites = {}
        links = contacts(fixed + parts, studio.profiles, sites)
    else:
        links, sites = measured
    anchors = set()
    for i in range(len(fixed), len(fixed) + len(parts)):
        for j in links[i]:
            if j < len(fixed):
                anchors.update(sites.get((j, i), ()))
    # Conservative handling check for a long lever on a single clutch stud.
    # This uses geometric centres, not a simulation of mass or clutch strength.
    if len(anchors) == 1:
        centre = np.mean([p.xyz for p in parts], axis=0)
        offset = centre - next(iter(anchors))
        if np.linalg.norm(offset[[0, 2]]) > 80:
            raise ValueError("Long single-stud cantilever. Add a spaced brace before mounting.")
    if len(parts) >= 20 and not any(
        np.linalg.norm(np.subtract(a, b)) >= 19.9 for a in anchors for b in anchors
    ):
        raise ValueError(
            "Use at least two spaced studs for a heavy assembly or divide it into lighter units."
        )


def _parts(units):
    return [p for u in units for p in u.parts]


def _attach(studio, prefix, parts, name):
    try:
        unit = modules.check(studio, prefix, parts)
        _strength(studio, _parts(prefix), parts)
        return unit
    except ValueError as exc:
        raise ValueError(f"{name}: {exc}") from exc


def _label(name):
    return re.sub("[^A-Za-z0-9]+", "-", name.removesuffix(".ldr")).strip("-")[:22] or "Unit"


def check_task(studio, previous, groups, title, code="", option=0, *, repeats=False):
    """Build each definition in its actual pose. Install siblings in authored order.

    Loose pieces form a connected core built before the referenced children.
    Multiple roots may attach independently to the existing model.
    """
    if next(iter(groups), None) != "main.ldr" or len(groups) > 64:
        raise ValueError("Use main.ldr and at most 63 named definitions.")
    for key, rows in groups.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9 _-]{0,48}\.ldr", key) or not rows:
            raise ValueError("Use nonempty, short alphanumeric section names.")
        for p in rows:
            if (
                not np.allclose(p.rotation.T @ p.rotation, np.eye(3), atol=1e-5, rtol=0)
                or np.linalg.det(p.rotation) < 0
            ):
                raise ValueError("Every local transform must be a rotation without reflection or shear.")
            if p.name in groups and p.color != 16:
                raise ValueError("Put explicit colors on physical pieces and use 16 on child references.")
    expected = expand(groups)  # Enforce recursion and expansion limits before expensive checks.
    if len(expected) > 3000:
        raise ValueError("Reduce the size of this design task.")
    if repeats and not previous:
        return _repeated(studio, groups, expected, code, option)
    prefix = [unit for t in previous for unit in t.units]
    names = {}
    seen = set()
    instances = 0

    def build(key, origin, rot, siblings, start, depth):
        nonlocal instances
        instances += 1
        if depth > 8 or instances > 128:
            raise ValueError("Reduce nesting or group more details in a reusable assembly.")
        seen.add(key)
        initial = len(siblings)
        direct, children = [], []
        for p in groups[key]:
            placed = replace(p, xyz=origin + rot @ p.xyz, rotation=rot @ p.rotation, section=key)
            (children if p.name in groups else direct).append(placed)
        if direct:
            unit = _attach(studio, siblings, direct, key)
            if not depth and siblings:
                offset = len(_parts(siblings))
                names[tuple(range(offset, offset + len(direct)))] = (key, _label(title), rot)
            siblings.append(unit)
        for ref in children:
            offset = len(_parts(siblings))
            nested = build(ref.name, ref.xyz, ref.rotation, [], start + offset, depth + 1)
            pieces = _parts(nested)
            installed = _attach(studio, siblings, pieces, ref.name)
            moves = modules._offset(_sequence(nested), offset)
            if siblings or len(children) > 1:
                members = tuple(range(start + offset, start + offset + len(pieces)))
                names[members] = (ref.name, _label(ref.name), ref.rotation)
                if not siblings:
                    # Several instances with no loose core. Keep the first
                    # bench assembly in the copy count without inventing a joint.
                    moves = (Move(tuple(range(len(pieces))), None, moves),)
            siblings.append(replace(installed, moves=moves))
        return siblings[initial:]

    units = build("main.ldr", np.zeros(3), np.eye(3), list(prefix), 0, 0)
    if set(groups) != seen or poses(_parts(units)) != poses(expected):
        raise ValueError("Unused definition or inconsistent expansion. Place each named assembly.")
    return Task(groups, tuple(units), names, code, option)


def flat_root(groups):
    """Return the core and children for a single level of instance mounts."""
    root = groups["main.ldr"]
    core = [p for p in root if p.name not in groups]
    mounts = [p for p in root if p.name in groups]
    if (
        not core
        or not 1 <= len(mounts) < 128
        or any(p.name in groups for key, rows in groups.items() if key != "main.ldr" for p in rows)
    ):
        return None
    return core, mounts


def defer_covers(studio, groups):
    """Find loose outer pieces to install after a trapped interior, without moving any part.

    Work only on the builder's flat, first task. A suggestion is never an accepted
    order. The caller checks the new core, each intact unit and the full assembly again.
    """
    if not (flat := flat_root(groups)):
        return None
    core, mounts = flat
    parts = expand({**groups, "main.ldr": core + mounts})
    links = contacts(parts, studio.profiles)
    bodies = DualResolutionBodies(parts, studio.profiles)
    waiting = set(range(len(core)))
    split = len(core)
    later = set()
    for mount in mounts:
        end = split + len(groups[mount.name])
        moving = range(split, end)
        joints = [(j, allowed) for i in moving for j, allowed in links[i].items() if j in waiting]
        if not joints:
            return None
        anchors = {j for j, _ in joints}
        axes = set.intersection(*(allowed for _, allowed in joints))
        if len(axes) != 1:
            return None
        axis = axes.pop()
        queue = list(moving)
        for i in queue:
            while (j := bodies.blocker(i, axis, waiting)) is not None:
                # Earlier named units and the new unit's own mounts stay fixed.
                if j >= len(core) or j in anchors or len(later) >= 48:
                    return None
                waiting.remove(j)
                later.add(j)
                queue.append(j)
        waiting.update(moving)
        split = end
    if not later or len(later) == len(core):
        return None
    pending = components(links, later)
    if len(pending) > 8:
        return None
    new_root = [p for i, p in enumerate(core) if i not in later] + mounts
    result = {**groups, "main.ldr": new_root}
    loose = []
    for i, ids in enumerate(pending, 1):
        if len(ids) == 1:
            loose.append(core[ids[0]])
            continue
        name = f"cover-{i}.ldr"
        if name in groups:
            return None
        result[name] = [core[j] for j in sorted(ids)]
        new_root.append(Piece(name, 16, np.zeros(3), np.eye(3)))
    return result, loose


def close(studio, task, loose):
    """Install loose finishing parts after the interior without inventing one-piece builds."""
    if not loose:
        return task
    units = list(task.units)
    for piece in loose:
        unit = _attach(studio, units, [piece], "Finish")
        units.append(replace(unit, moves=()))
    groups = {**task.groups, "main.ldr": [*task.groups["main.ldr"], *loose]}
    return replace(task, groups=groups, units=tuple(units), finishing=len(loose))


def _repeated(studio, groups, parts, code, option):
    """Install a flat core and named copies using the same measured collision graph.

    A full dual-resolution clearance check covers every pair in every prefix.
    Prove each prefix buildable by installing its independently checked next unit,
    then replay the actual steps. No alternative dismantling order is assumed.
    """
    root = groups["main.ldr"]
    mounts = [p for p in root if p.name in groups]
    split = len(root) - len(mounts)
    if (
        not split
        or not 1 <= len(mounts) < 128
        or any(p.name not in groups for p in root[split:])
        or {p.name for p in mounts} != set(groups) - {"main.ldr"}
        or any(p.name in groups for k, rows in groups.items() if k != "main.ldr" for p in rows)
    ):
        raise ValueError("Expected one core followed by flat repeat instances.")
    units = [_attach(studio, [], parts[:split], "main.ldr")]
    sites = {}
    links = contacts(parts, studio.profiles, sites)
    bodies = DualResolutionBodies(parts, studio.profiles)
    if next(bodies.collisions(), None) is not None:
        raise ValueError("Repeated installation has plastic conflicts.")
    names = {}
    for mount in mounts:
        end = split + len(groups[mount.name])
        moving = parts[split:end]
        solo = _attach(studio, [], moving, mount.name)
        if studio.validate_parts:
            studio.validate_parts(parts[:end])
        direction = modules._mount(studio.profiles, parts[:end], split, links=links, bodies=bodies)
        _strength(studio, parts[:split], moving, measured=(links, sites))
        names[tuple(range(split, end))] = (mount.name, _label(mount.name), mount.rotation)
        units.append(replace(solo, outward=direction, moves=modules._offset(solo.moves, split)))
        split = end
    result = Task(groups, tuple(units), names, code, option)
    source, steps = final(studio, [result])
    replay.verify(studio.profiles, source, steps)
    return result


def _sequence(units):
    first = 0
    for unit in units:
        if first:
            yield Move(tuple(range(first, first + len(unit.parts))), unit.outward, unit.moves)
        else:
            yield from unit.moves
        first += len(unit.parts)


def model(tasks, lift=False):
    """Namespace local names between fresh guests. Keep the actual rigid transforms."""

    def ref(name):
        return row(Piece(name, 16, np.zeros(3), np.eye(3)))

    names = [f"task-{i + 1}.ldr" for i in range(len(tasks))]
    lines = ["0 FILE premium.ldr"]
    if lift:
        lines.extend(
            [ref("stand.ldr"), ref("object.ldr"), "0 FILE stand.ldr", ref(names[0]), "0 FILE object.ldr"]
        )
        lines.extend(map(ref, names[1:]))
    else:
        lines.extend(map(ref, names))
    for i, task in enumerate(tasks):
        mapped = {key: (names[i] if key == "main.ldr" else f"t{i + 1}-{key}") for key in task.groups}
        for key, parts in task.groups.items():
            lines.append(f"0 FILE {mapped[key]}")
            lines.extend(row(replace(p, name=mapped.get(p.name, p.name))) for p in parts)
    return "\r\n".join([*lines, "0 NOFILE", ""])


def guide(studio, tasks, source):
    units = [unit for task in tasks for unit in task.units]
    parts = _parts(units)
    labels = {}
    for task in tasks:
        counts = Counter(key for key, _, _ in task.names.values())
        copies = Counter()
        for members, (key, label, frame) in task.names.items():
            copies[key] += 1
            meta = []
            if counts[key] > 1:
                meta.append(f"0 !BRICKBUILDER COPY {copies[key]} {counts[key]}")
            if not np.allclose(frame, np.eye(3)):
                meta.append("0 !BRICKBUILDER ORIENTATION " + " ".join(f"{v:.6g}" for v in frame.flat))
            labels[members] = label, meta
    _, text = _directions(
        parts,
        _sequence(units),
        contacts(parts, studio.profiles),
        DualResolutionBodies(parts, studio.profiles),
        labels=labels,
    )
    if poses(expand(sections(text))) != poses(expand(sections(source))):
        raise ValueError("Instruction replay does not match the verified hierarchy.")
    return text


def final(studio, tasks, lift=False):
    parts = [part for task in tasks for part in task.parts]
    strength.require_braces(studio, parts)
    motion.require_rotor_clearance(studio, parts)
    source = model(tasks, lift)
    result = studio._review(source)
    if not result.instructions:
        raise ValueError(result.report["error"])
    if result.report.get("mount_warnings") or result.report.get("display_warning"):
        raise ValueError(str(result.report.get("mount_warnings") or result.report["display_warning"]))
    return source, guide(studio, tasks, source)
