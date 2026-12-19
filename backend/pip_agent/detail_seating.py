"""Re-seat small loose details in an imported draft using measured local stud contacts."""

from collections import Counter
from dataclasses import replace
from itertools import product
from time import monotonic

from .checks import _axis_aligned, colliding_pairs, hash_boxes, stud_contacts, world_boxes
from .detail_support import bridging_plate
from .kit import IDENTITY, _number
from .shape import PLATE, STUD

# Shift by at most one stud in each horizontal direction or one brick vertically.
_SHIFTS = sorted(
    product((0, STUD, -STUD), (0, PLATE, -PLATE, 2 * PLATE, -2 * PLATE, 3 * PLATE, -3 * PLATE), (0, STUD, -STUD)),
    key=lambda shift: sum(value * value for value in shift),
)
_MAX_GROUPS = 48
_MAX_GROUP_SIZE = 4


def _candidate(loose, fixed, obstacles, shapes, checker, deadline):
    if not all(_axis_aligned(part.matrix) for part in loose):
        return None
    original = [world_boxes(shapes.get(part.part), part) for part in loose]
    if not all(original):
        return None
    margin = (3 * PLATE + 2,) * 3
    window = [
        (
            min(box[axis] for boxes in original for box in boxes) - distance,
            max(box[axis + 3] for boxes in original for box in boxes) + distance,
        )
        for axis, distance in enumerate(margin)
    ]

    def nearby_parts(entries):
        return [
            (part, boxes)
            for part, boxes in entries
            if any(
                all(low <= box[axis + 3] and box[axis] <= high for axis, (low, high) in enumerate(window))
                for box in boxes
            )
        ]

    nearby = nearby_parts(fixed)
    if not nearby:
        return None
    anchor_count = len(nearby)
    neighbors, neighbor_boxes = zip(*nearby, *nearby_parts(obstacles))
    size = len(neighbors)
    fixed_boxes = dict(enumerate(neighbor_boxes))
    shifts = _SHIFTS
    m = loose[0].matrix
    if abs(m[4]) < 0.5:
        # A sideways stud seats in plate increments along its own axis.
        local = {
            tuple(sum(m[row * 3 + col] * shift[col] for col in range(3)) for row in range(3)) for shift in _SHIFTS
        }
        shifts = sorted(set(shifts) | local, key=lambda v: (sum(n * n for n in v), v))
    for shift in shifts:
        if monotonic() >= deadline:
            return None
        moved = [replace(part, position=tuple(a + b for a, b in zip(part.position, shift))) for part in loose]
        parts = [*neighbors, *moved]
        boxes = fixed_boxes | {
            size + i: [tuple(value + shift[axis % 3] for axis, value in enumerate(box)) for box in own]
            for i, own in enumerate(original)
        }
        cells = hash_boxes(boxes)
        if any(a < size <= b for a, b in colliding_pairs(parts, boxes, cells)):
            continue
        for contact in stud_contacts(parts, shapes, boxes, cells):
            a, b = sorted((contact.stud, contact.receiver))
            if a < anchor_count and b >= size and checker.measured_joint_pairs([parts[a], parts[b]]):
                return moved
    return None


def _bridge_group(group, entries, loose, bench, bounds, deadline):
    # A bridging plate can often attach the detail in place; try that before shifting it.
    for shift in (
        (0, 0, 0),
        (0, -PLATE, 0),
        (0, PLATE, 0),
        (-STUD, 0, 0),
        (STUD, 0, 0),
        (0, 0, -STUD),
        (0, 0, STUD),
    ):
        if monotonic() >= deadline:
            break
        proposed = entries.copy()
        if any(shift):
            if bench.locked.intersection(group):
                break
            for i in group:
                part, boxes = entries[i]
                moved = replace(part, position=tuple(p + d for p, d in zip(part.position, shift)))
                proposed[i] = moved, [tuple(p + shift[k % 3] for k, p in enumerate(box)) for box in boxes]
            boxes = {i: b for i, (_, b) in enumerate(proposed)}
            parts = [p for p, _ in proposed]
            if any((a in group) != (b in group) for a, b in colliding_pairs(parts, boxes, hash_boxes(boxes))):
                continue
        plate = bridging_plate(group, proposed, loose, bench, bounds, deadline)
        if plate:
            return proposed, replace(plate, step=entries[-1][0].step)
    return None


def reseated_details(build, report, bench, preserved, deadline):
    """Reseat only flagged parts. The complete checker must confirm progress."""
    if not report.errors or any(issue.kind not in {"floating", "overlap", "material", "sequence"} for issue in report.errors):
        return None
    if len(report.floating_groups) > _MAX_GROUPS or len(report.overlap_pairs) > _MAX_GROUPS:
        return None
    shapes, checker = bench.shapes, bench.checker
    parts = list(build.placements)

    def geometry(part):
        return part, world_boxes(shapes.get(part.part), part) if _axis_aligned(part.matrix) else []

    geometry_by_index = list(map(geometry, parts))
    loose = {i for group in report.floating_groups for i in group}

    def move(group):
        cluster = [parts[i] for i in group]
        if len(group) > _MAX_GROUP_SIZE or bench.locked.intersection(group) or any(p.module in preserved for p in cluster):
            return False
        excluded = set(group)
        fixed = [entry for i, entry in enumerate(geometry_by_index) if i not in excluded and i not in loose]
        obstacles = [geometry_by_index[i] for i in loose - excluded]
        moved = _candidate(cluster, fixed, obstacles, shapes, checker, deadline)
        if not moved or moved == cluster:
            return False
        for i, part in zip(group, moved):
            parts[i] = part
            geometry_by_index[i] = geometry(part)
        return True

    # A single misplaced part can account for several reported pairs.
    remaining = report.overlap_pairs.copy()
    for index, _ in Counter(i for pair in sorted(remaining) for i in pair).most_common():
        if index not in loose and any(index in pair for pair in remaining) and move([index]):
            remaining = {pair for pair in remaining if index not in pair}
    for group in report.floating_groups:
        if monotonic() >= deadline:
            break
        if move(group):
            loose.difference_update(group)
        elif len(group) <= _MAX_GROUP_SIZE and not any(parts[i].module in preserved for i in group):
            result = _bridge_group(group, geometry_by_index, loose, bench, report.bounds, deadline)
            if result is not None:
                geometry_by_index, plate = result
                for i in group:
                    parts[i] = geometry_by_index[i][0]
                parts.append(plate)
                geometry_by_index.append(geometry(plate))
                loose.difference_update(group)
    if parts == build.placements:
        return None
    return replace(build, placements=parts)


def draft_script(build):
    """Write the flat imported placements in the same order so later patches can still edit them."""
    lines = []
    module = None
    step = 0
    for part in build.placements:
        if part.step > step:
            gap = part.step - step
            lines.append("step()" if gap == 1 else f"for _ in range({gap}): step()")
            step = part.step
        if part.module != module:
            module = part.module
            lines.append(f"module({module!r})")
        origin = ", ".join(map(_number, part.position))
        rotation = "" if part.matrix == IDENTITY else ", (" + ", ".join(map(_number, part.matrix)) + ")"
        lines.append(f"place_ldu({part.part!r}, {part.color}, ({origin}){rotation})")
    return "\n".join(lines)
