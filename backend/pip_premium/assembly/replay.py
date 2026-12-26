"""Replay the serialized Premium guide in order, without asking the solver for a new order."""

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from src.utils.parts_catalog import flat_model_inventory
from src.utils.pip_source_model import flat_view

from ..geometry import expand, poses, sections
from . import _instruction, _single_stud_mounts
from .fit import DualResolutionBodies, contacts, support_warning
from .order import Move, _compatible

APPROACH = "0 !BRICKBUILDER APPROACH "


@dataclass(frozen=True)
class Step:
    end: int
    outward: tuple | None
    caption: str | None


def _steps(text):
    groups = defaultdict(list)
    name, count, direction, caption = "main.ldr", 0, None, None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("0 FILE ") or line == "0 NOFILE":
            if count or direction or caption:
                raise ValueError("Unfinished step at section boundary")
            name = line[7:].strip().lower().replace("\\", "/")
        elif line.startswith(("1 ", "1\t")):
            count += 1
        elif line.startswith(APPROACH):
            values = tuple(map(float, line[len(APPROACH) :].split()))
            if direction or len(values) != 3 or not abs(np.linalg.norm(values) - 1) < 0.00002:
                raise ValueError("Invalid or duplicate step approach")
            direction = values
        elif line.startswith("0 !BRICKBUILDER DIRECTION "):
            if caption:
                raise ValueError("Duplicate printed direction")
            caption = line
        elif line.startswith(("0 !BRICKBUILDER", "0 ROTSTEP", "0 BFC INVERTNEXT")):
            raise ValueError("Unexpected instruction annotation")
        elif line == "0 STEP":
            if not count:
                raise ValueError("Empty guide step")
            end = groups[name][-1].end if groups[name] else 0
            groups[name].append(Step(end + count, direction, caption))
            count, direction, caption = 0, None, None
    if count or direction or caption:
        raise ValueError("Missing final STEP")
    return groups


def _moves(text):
    groups = sections(text)
    parts = expand(groups)  # Enforces recursion depth and expansion limits before replay.
    steps = _steps(text)
    seen = set()
    cursor = 0

    def visit(name):
        nonlocal cursor
        seen.add(name)
        start = 0
        for step in steps[name]:
            entries = groups[name][start : step.end]
            if len(entries) > 1 and any(e.name in groups for e in entries):
                raise ValueError("Mount each completed build in its own step")
            # The viewer and the printed arrows both use world coordinates.
            outward = step.outward or (0, -1, 0)
            if len(entries) > 4:
                raise ValueError("Too many placements in one step")
            assembly = any(e.name in groups for e in entries)
            if step.caption and step.caption != _instruction(outward, assembly):
                raise ValueError("Printed direction contradicts the approach")
            batch = []
            for entry in entries:
                first = cursor
                if entry.name in groups:
                    nested = tuple(visit(entry.name))
                else:
                    nested = ()
                    cursor += 1
                batch.append(Move(tuple(range(first, cursor)), outward, nested))
            yield tuple(batch)
            start = step.end
        if not start or start != len(groups[name]):
            raise ValueError("Incomplete instructions for " + name)

    sequence = tuple(visit(next(iter(groups))))
    if seen != set(groups) or cursor != len(parts):
        raise ValueError("Unreachable or incomplete guide sections")
    return parts, sequence


def step_member(guide, step):
    """Identify the affected section, using the same nested step numbering as the viewer."""
    parts, sequence = _moves(guide)

    def numbered(scope):
        for batch in scope:
            for move in batch:
                yield from numbered(move.children)
            yield parts[batch[0].members[0]]

    for number, part in enumerate(numbered(sequence), 1):
        if number == step:
            return part
    raise ValueError("Unknown guide step")


def _access(bodies, members, axis, fixed):
    """Conservative press clearance screen. It does not model fingers or clutch force."""
    direction = np.asarray(axis)
    obstacles = np.array(sorted(fixed))
    # Test a straight approach to a trailing face with a 1-stud-wide pad.
    center = bodies.center[obstacles]
    half = bodies.half[obstacles] + 10 * np.sqrt(np.maximum(0, 1 - direction**2))
    for i in members:
        start = bodies.center[i] + direction * (np.abs(direction) @ bodies.half[i])
        lo, hi = np.zeros(len(fixed)), np.full(len(fixed), np.inf)
        for k, speed in enumerate(direction):
            delta = center[:, k] - start[k]
            if abs(speed) < 1e-7:
                hi[np.abs(delta) >= half[:, k] - 1e-6] = -1
            else:
                lo = np.maximum(lo, delta / speed - half[:, k] / abs(speed))
                hi = np.minimum(hi, delta / speed + half[:, k] / abs(speed))
        if not (hi > lo + 1e-6).any():
            return True
    return False


def verify(studio, approved, guide, *, standalone=True):
    """Every nested build starts empty. A printed arrow must itself give a legal approach."""
    parts, sequence = _moves(guide)
    expected = poses(approved)
    if poses(parts) != expected:
        raise ValueError("Guide changes approved part IDs, colors or poses")
    flat = flat_view(guide)
    bom = Counter((p.name[:-4], p.color) for p in approved)
    if flat_model_inventory(flat) != bom or poses(expand(sections(flat))) != expected:
        raise ValueError("Exported parts list or flattened placements disagree with the model")
    if studio.validate_parts:
        studio.validate_parts(parts)
    sites = {}
    links = contacts(parts, studio.profiles, sites)
    bodies = DualResolutionBodies(parts, studio.profiles)
    if next(bodies.collisions(), None) is not None:
        raise ValueError("Guide contains a plastic collision")
    if standalone:
        warning = support_warning(bodies)
        if warning:
            raise ValueError(warning)
    stats = {"steps": 0, "parts": len(parts), "lots": len(bom), "mounts": 0, "tight_access": []}

    def replay(steps):
        fixed = set()
        for batch in steps:
            pending = set()
            for move in batch:
                if move.children:
                    replay(move.children)
                    stats["mounts"] += 1
                    warnings = list(_single_stud_mounts(parts, [move], links, sites))
                    if warnings:
                        raise ValueError(warnings[0])
                members = move.members
                if not fixed and len(batch) > 1:
                    raise ValueError("Separate the first placements")
                if fixed:
                    joints = [axes for i in members for j, axes in links[i].items() if j in fixed]
                    if not joints or not all(_compatible(move.outward, axes) for axes in joints):
                        raise ValueError(f"Step {stats['steps'] + 1}: no joint on the printed approach")
                    if (
                        not _access(bodies, members, move.outward, fixed)
                        and stats["steps"] + 1 not in stats["tight_access"]
                    ):
                        stats["tight_access"].append(stats["steps"] + 1)
                others = set().union(*(set(other.members) for other in batch if other is not move))
                for i in members:
                    if others.intersection(links[i]) or bodies.blocker(i, move.outward, fixed | others) is not None:
                        raise ValueError(f"Step {stats['steps'] + 1}: blocked or dependent placements")
                pending.update(members)
            fixed.update(pending)
            stats["steps"] += 1

    replay(sequence)
    return stats


def improve_access(studio, approved, guide):
    """Move independent trim or change the starting piece of a small bench build.

    Input must already have passed replay apart from the press clearance screen.
    Re-evaluate every path and placement in the regenerated guide before accepting it.
    """
    from . import _directions

    parts, sequence = _moves(guide)
    bodies = DualResolutionBodies(parts, studio.profiles)
    links = contacts(parts, studio.profiles)
    trials = 0
    remaining = 384

    def restart(order):
        """Try another connected prefix within this leaf. Never move parts across mounts."""
        nonlocal remaining
        indices = [move.members[0] for move in order]
        visited = set()

        def extend(fixed):
            nonlocal remaining
            if len(fixed) == len(indices):
                return ()
            if remaining <= 0 or fixed in visited:
                return None
            # Feasibility of all subsequent additions depends only on which
            # pieces are present. Do not explore permutations of the same set.
            visited.add(fixed)
            remaining -= 1
            for i in indices:
                if i in fixed:
                    continue
                joints = [axes for j, axes in links[i].items() if j in fixed]
                if fixed and not joints:
                    continue
                directions = sorted(set.intersection(*joints)) if joints else [(0, -1, 0)]
                for direction in directions:
                    if fixed and not _access(bodies, (i,), direction, fixed):
                        continue
                    if bodies.blocker(i, direction, fixed) is not None:
                        continue
                    rest = extend(fixed | {i})
                    if rest is not None:
                        return (Move((i,), direction), *rest)
                    break  # Other approaches lead to the same fixed geometry.
            return None

        return extend(frozenset())

    def schedule(steps):
        nonlocal trials
        ordered = []
        unresolved = False
        fixed = set()
        for batch in steps:
            for move in batch:
                if move.children:
                    ordered.append(Move(move.members, move.outward, schedule(move.children)))
                elif fixed and trials < 128 and not _access(bodies, move.members, move.outward, fixed):
                    (i,) = move.members
                    before = fixed.copy()
                    earliest = len(ordered)
                    for k in range(len(ordered) - 1, max(0, len(ordered) - 33), -1):
                        prev = ordered[k]
                        # Do not change dependencies, mounts or the foundation.
                        if prev.children or prev.members[0] in links[i] or trials >= 128:
                            break
                        trials += 1
                        (j,) = prev.members
                        if bodies.blocker(j, prev.outward, {i}) is not None:
                            break
                        before.remove(j)
                        if not _access(bodies, prev.members, prev.outward, before | {i}):
                            break
                        if _access(bodies, move.members, move.outward, before):
                            earliest = k
                            break
                    unresolved |= earliest == len(ordered)
                    ordered.insert(earliest, move)
                else:
                    ordered.append(move)
                fixed.update(move.members)
        if unresolved and len(ordered) <= 12 and not any(m.children for m in ordered):
            return restart(ordered) or tuple(ordered)
        return tuple(ordered)

    _, revised = _directions(parts, schedule(sequence), links, bodies)
    return revised, verify(studio, approved, revised)
