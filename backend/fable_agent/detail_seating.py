"""Re-seat small loose details in an imported draft using measured local stud contacts."""

from collections import defaultdict
from dataclasses import replace
from itertools import product

from .checks import _axis_aligned, _Groups, colliding_pairs, hash_boxes, stud_contacts, world_boxes
from .kit import IDENTITY, Build, _number
from .shape import PLATE, STUD

# Shift by at most one stud in each horizontal direction or one brick vertically.
_SHIFTS = sorted(product((0, STUD, -STUD), (0, PLATE, -PLATE, 2 * PLATE, -2 * PLATE,
                                          3 * PLATE, -3 * PLATE), (0, STUD, -STUD)),
                 key=lambda shift: sum(value * value for value in shift))
_MAX_GROUPS = 48
_MAX_GROUP_SIZE = 4


def _candidate(loose, fixed, shapes):
    if not all(_axis_aligned(part.matrix) for part in loose):
        return None
    original = [world_boxes(shapes.get(part.part), part) for part in loose]
    if not all(original):
        return None
    margin = (STUD + 2, 3 * PLATE + 2, STUD + 2)
    window = [(min(box[axis] for boxes in original for box in boxes) - distance,
               max(box[axis + 3] for boxes in original for box in boxes) + distance)
              for axis, distance in enumerate(margin)]

    nearby = [(part, boxes) for part, boxes in fixed if any(
        all(low <= box[axis + 3] and box[axis] <= high for axis, (low, high) in enumerate(window))
        for box in boxes)]
    if not nearby:
        return None
    neighbors, neighbor_boxes = zip(*nearby)
    size = len(neighbors)
    fixed_boxes = dict(enumerate(neighbor_boxes))
    for shift in _SHIFTS:
        moved = [replace(part, position=tuple(a + b for a, b in zip(part.position, shift))) for part in loose]
        parts = [*neighbors, *moved]
        boxes = fixed_boxes | {size + i: [tuple(value + shift[axis % 3] for axis, value in enumerate(box))
                                         for box in own] for i, own in enumerate(original)}
        cells = hash_boxes(boxes)
        if any(a < size <= b for a, b in colliding_pairs(parts, boxes, cells)):
            continue
        if any((contact.stud < size) != (contact.receiver < size)
               for contact in stud_contacts(parts, shapes, boxes, cells)):
            return moved
    return None


def seat_draft_details(build, report, checker, shapes, preserved):
    """Return an improved candidate, or leave the complete draft as it was.

    Only start on floating-only drafts. The largest connected component is fixed. The full
    checker, including connector measurements, still decides whether the candidate improved.
    """
    if not report.errors or any(issue.kind != "floating" for issue in report.errors):
        return None
    parts = build.placements
    graph = _Groups(len(parts))
    for a, b in checker.measured_joint_pairs(parts):
        graph.join(a, b)
    islands = defaultdict(list)
    for index in range(len(parts)):
        islands[graph.find(index)].append(index)
    main, *loose = sorted(islands.values(), key=len, reverse=True)
    if not loose or len(loose) > _MAX_GROUPS:
        return None

    def fixed_part(part):
        boxes = world_boxes(shapes.get(part.part), part) if _axis_aligned(part.matrix) else []
        return part, boxes

    fixed = [fixed_part(parts[index]) for index in main]
    updated = list(parts)
    for group in loose:
        cluster = [parts[index] for index in group]
        if len(cluster) > _MAX_GROUP_SIZE or any(part.module in preserved for part in cluster):
            continue
        seat = _candidate(cluster, fixed, shapes)
        if seat:
            for index, part in zip(group, seat):
                updated[index] = part
                fixed.append(fixed_part(part))
    if updated == parts:
        return None

    candidate = Build(updated, build.links, build.required_joints)
    checked = checker.check(candidate)
    if checked.ok or all(issue.kind == "floating" for issue in checked.errors):
        # Compare the graph, since the text report caps the number of listed groups.
        contacts = checker.measured_joint_pairs(updated)
        checked_graph = _Groups(len(updated))
        for a, b in contacts:
            checked_graph.join(a, b)
        if sum(checked_graph.find(i) == checked_graph.find(main[0]) for i in range(len(updated))) > len(main):
            return candidate
    return None


def draft_script(build):
    """Write the flat imported placements in the same order so later patches can still edit them."""
    lines = []
    module = None
    for part in build.placements:
        if part.module != module:
            module = part.module
            lines.append(f"module({module!r})")
        origin = ", ".join(map(_number, part.position))
        rotation = "" if part.matrix == IDENTITY else ", (" + ", ".join(map(_number, part.matrix)) + ")"
        lines.append(f"place_ldu({part.part!r}, {part.color}, ({origin}){rotation})")
    return "\n".join(lines)
