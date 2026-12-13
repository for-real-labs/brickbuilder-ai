"""Retain a checked guide for a small edit, then replay every motion on the new parts."""

from collections import Counter, defaultdict
from dataclasses import replace
from math import dist

import numpy as np

from .authored_guide import APPROACH, FINAL, AuthoredGuide
from .kit import IDENTITY, MAX_PLACEMENTS

MAX_CHANGED_PARTS = 24
MAX_REPLACEMENT_DISTANCE = 100  # five studs, for changes within an existing assembly


def _same_orientation(first, second):
    return max(abs(a - b) for a, b in zip(first.matrix, second.matrix)) < .00015


def _match_poses(original, edited):
    by_part = defaultdict(list)
    for i, part in enumerate(original):
        by_part[part.part].append(i)
    matched, added = {}, []
    for i, part in enumerate(edited):
        matches = [j for j in by_part[part.part] if j not in matched and
                   dist(part.position, original[j].position) < .03 and _same_orientation(part, original[j])]
        if len(matches) == 1:
            matched[matches[0]] = i
        else:
            added.append(i)
    return matched, added


def _maps(guide, placements):
    matched, added = _match_poses(guide.placements, placements)
    removed = sorted(set(range(len(guide.placements))) - matched.keys())
    if max(len(added), len(removed)) > MAX_CHANGED_PARTS or not matched:
        return None
    leaf = {op.members[0]: op for op in guide.operations if op.bench is None}
    revised = {before: [after] for before, after in matched.items()}
    for index in added:
        part = placements[index]
        candidates = []
        for old in removed:
            original = guide.placements[old]
            gap = dist(part.position, original.position)
            motion = leaf[old].motion
            if gap <= MAX_REPLACEMENT_DISTANCE and _same_orientation(part, original) and not (
                    motion.held or motion.release or motion.tyre):
                candidates.append((part.part != original.part, gap, old))
        if not candidates:
            return None
        revised.setdefault(min(candidates)[2], []).append(index)
    return revised, leaf


def _values(values):
    return " ".join(format(float(value), ".12g") for value in values)


def _motion_lines(motion, page, name, changed):
    phrase = (f"Keep it supported through motion {page + 1}." if motion.held else "") + (
        " Release them once this connection holds the pieces together." if motion.release else "")
    if not changed and motion.description:
        phrase = motion.description
    elif motion.tyre:
        phrase = "Stretch the tire over the rim"
    lines = [f"0 // Guide page {page} | {name} {motion.step} | {phrase or 'Install the highlighted piece.'}"]
    if motion.approach:
        lines.append(f"{APPROACH}{_values(motion.approach)} to a staging point {motion.distance:g} LDU from the seated position.")
    if motion.direction:
        lines.append(f"{FINAL} {_values(motion.direction)}")
    return lines


def revised_guide(guide, placements):
    """Map small replacements to existing motion slots. Publication still requires full replay."""
    mapping = _maps(guide, placements)
    if mapping is None:
        return None
    revised, _ = mapping
    scopes = defaultdict(list)
    operations = []
    origins = {0: np.zeros(3)}
    source_names = {op.scope: op.name for op in guide.operations}
    name_counts = Counter(name.casefold() for name in source_names.values())
    names = {scope: (name if name_counts[name.casefold()] == 1 else f"Assembly-{scope}-{name}")
             for scope, name in source_names.items()}
    license_lines = list(dict.fromkeys(
        row for row in guide.text.splitlines() if row.startswith(("0 Author: ", "0 !LICENSE "))))
    scope_members = defaultdict(list)
    page = 0
    for op in guide.operations:
        if op.bench is None:
            additions = [((index,), None) for index in revised.get(op.members[0], ())]
        else:
            members = scope_members[op.bench]
            additions = [(tuple(members), op.bench)] if members else []
        if not additions and (op.motion.held or op.motion.release):
            return None
        for members, bench in additions:
            part = placements[members[0]]
            position = origins[bench] if bench is not None else np.asarray(part.position)
            origin = origins.setdefault(op.scope, position)
            matrix = IDENTITY if bench is not None else part.matrix
            color = 16 if bench is not None else part.color
            ref = names[bench] if bench is not None else part.part + ".dat"
            section = scopes[op.scope]
            # Each extra replacement gets its own step and its own motion metadata.
            if section and (section[-1][0] != op.motion.step or len(additions) > 1):
                section.append((None, ["0 STEP"]))
            page += 1
            changed = bench is None and (part.part, part.color) != (
                guide.placements[op.members[0]].part, guide.placements[op.members[0]].color)
            lines = _motion_lines(op.motion, page, names[op.scope], changed)
            lines.append(f"1 {color} {_values(position - origin)} {_values(matrix)} {ref}")
            section.append((op.motion.step, lines))
            scope_members[op.scope].extend(members)
            operations.append(replace(op, members=members))
    if sorted(scope_members[0]) != list(range(len(placements))):
        return None

    text = []
    for scope in [0, *sorted(set(scopes) - {0})]:
        text.extend([f"0 FILE {names[scope]}", f"0 Name: {names[scope]}", *license_lines])
        for _, lines in scopes[scope]:
            text.extend(lines)
        text.append("0 NOFILE")
    # Parse what will actually ship, so serialized steps and world motions are what replay checks.
    from src.utils.pip_source_model import read_source_build

    try:
        candidate = read_source_build("\n".join(text) + "\n", MAX_PLACEMENTS).guide
    except ValueError:
        return None
    if candidate is None:
        return None
    order = [op.members[0] for op in operations if op.bench is None]
    ops = [replace(op, members=tuple(order[i] for i in op.members)) for op in candidate.operations]
    return AuthoredGuide(candidate.text, ops, tuple(placements))


def restore_detached_bench(guide, build, measure):
    """Repair one edited bench whose original assembly step lost all mounting points."""
    if build.links or build.required_joints:
        return None
    mapping = _maps(guide, build.placements)
    if mapping is None:
        return None
    revised, leaf = mapping
    matched, added = _match_poses(guide.placements, build.placements)
    if not added:
        return None
    revised_scopes = {leaf[old].scope for old, new in revised.items()
                      if old not in matched and new and leaf[old].scope}
    if not revised_scopes:
        return None
    attachment_pairs = defaultdict(set)
    for first, second in measure(build.placements):
        attachment_pairs[first].add(second)
        attachment_pairs[second].add(first)
    fixed = defaultdict(set)
    detached = []
    for op in guide.operations:
        members = {i for old in op.members for i in revised.get(old, ())}
        prior = fixed[op.scope]
        if (op.bench in revised_scopes and members and prior and not op.motion.held
                and not any(attachment_pairs[i] & prior for i in members)):
            detached.append(op)
        prior.update(members)
    if len(detached) != 1:
        return None

    mount = detached[0]
    originals = set(mount.members)
    # Preserve the edited paint on everything still in its original pose, and recover only
    # missing hardware that used to mount this bench to the enclosing assembly.
    spare = set()
    for first, second in measure(guide.placements):
        for member, neighbor in ((first, second), (second, first)):
            if member in originals and neighbor not in matched and leaf[neighbor].scope == mount.scope:
                spare.add(neighbor)
    if not spare or len(originals - matched.keys()) + len(spare) > MAX_CHANGED_PARTS:
        return None
    replaced = {i for old in originals for i in revised.get(old, ()) if i in added}
    replacements = [guide.placements[old] for old in sorted((originals | spare) - matched.keys())]
    return replace(build, placements=[p for i, p in enumerate(build.placements) if i not in replaced] + replacements)
