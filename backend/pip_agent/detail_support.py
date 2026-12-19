"""Small stock-checked plates and columns that tie loose parts to the supported model."""

from collections import defaultdict
from dataclasses import replace
from itertools import product
from time import monotonic

from .checks import HASH, _axis_aligned, colliding_pairs, hash_boxes, stud_contacts, world_boxes
from .kit import IDENTITY, yaw_matrix
from .ldraw import LDrawError
from .shape import PLATE, STUD


def _near(box, other, margin):
    return all(box[k] - margin <= other[k + 3] and other[k] <= box[k + 3] + margin for k in range(3))


def _mount_positions(group, geometry):
    # Use the group's own grid. Imported models can be offset from the origin.
    positions = set()
    for index in group:
        part, boxes = geometry[index]
        if not boxes or not _axis_aligned(part.matrix) or part.matrix[4] != 1:
            continue
        lo = tuple(min(box[k] for box in boxes) for k in range(3))
        hi = tuple(max(box[k + 3] for box in boxes) for k in range(3))
        width, depth = (min(4, round((hi[k] - lo[k]) / STUD)) for k in (0, 2))
        for x, z in product(range(width), range(depth)):
            for top in (hi[1], lo[1] - PLATE):
                positions.add((lo[0] + (x + 0.5) * STUD, top, lo[2] + (z + 0.5) * STUD))
    return sorted(positions, key=lambda p: (-p[1], p[0], p[2]))


def _plate_candidates(source, positions, repair):
    catalog = repair.finder.basic_alternatives("plate")
    for size in ((1, 1), (1, 2), (1, 3), (2, 2), (1, 4)):
        part = next((p for p in catalog.get(size, ()) if repair.palette.allows(p, source.color)), None)
        if part is None:
            continue
        try:
            shape = repair.shapes.get(part)
        except LDrawError:
            continue
        for matrix in (IDENTITY,) if size[0] == size[1] else (IDENTITY, yaw_matrix(90)):
            seen = set()
            for x, y, z in positions:
                for sx, _, sz, _, dy, _ in shape.studs:
                    if dy >= -0.99:
                        continue
                    xyz = (
                        x - matrix[0] * sx - matrix[2] * sz,
                        y - shape.lo[1],
                        z - matrix[6] * sx - matrix[8] * sz,
                    )
                    if xyz not in seen:
                        seen.add(xyz)
                        yield replace(source, part=part, matrix=matrix, position=xyz), shape


def bridging_plate(group, geometry, loose, repair, bounds, deadline):
    """A plate must measure a real joint on both sides of the gap."""
    members = set(group)
    anchors = [box for index in group for box in geometry[index][1]]
    nearby = [
        (i, p, boxes)
        for i, (p, boxes) in enumerate(geometry)
        if any(_near(a, b, 3 * STUD) for a in anchors for b in boxes)
    ]
    positions = _mount_positions(group, geometry)
    for plate, shape in _plate_candidates(geometry[group[0]][0], positions, repair):
        if monotonic() >= deadline:
            return None
        own = world_boxes(shape, plate)
        if any(box[k] < bounds[k] - 0.5 or box[k + 3] > bounds[k + 3] + 0.5 for box in own for k in range(3)):
            continue
        close = [(i, p, boxes) for i, p, boxes in nearby if any(_near(a, b, PLATE) for a in own for b in boxes)]
        if not any(i not in loose for i, _, _ in close):
            continue
        index = len(close)
        parts = [p for _, p, _ in close] + [plate]
        boxes = dict(enumerate([boxes for _, _, boxes in close] + [own]))
        cells = hash_boxes(boxes)
        if any(b == index for _, b in colliding_pairs(parts, boxes, cells)):
            continue
        joined = set()
        for contact in stud_contacts(parts, repair.shapes, boxes, cells):
            a, b = sorted((contact.stud, contact.receiver))
            if b == index and repair.checker.measured_joint_pairs([parts[a], plate]):
                joined.add(close[a][0])
        if joined & members and joined - loose:
            return plate
    return None


def _post_positions(parts, boxes, pending, preserved, shapes, deadline):
    studs = defaultdict(set)
    for index in boxes.keys() - pending:
        part = parts[index]
        m = part.matrix
        for sx, sy, sz, dx, dy, dz in shapes.get(part.part).studs:
            if m[3] * dx + m[4] * dy + m[5] * dz > -0.99:
                continue
            x, y, z = (
                round(part.position[k] + m[3 * k] * sx + m[3 * k + 1] * sy + m[3 * k + 2] * sz, 3)
                for k in range(3)
            )
            studs[x, z].add(y)
    bins = defaultdict(list)
    for (x, z), levels in studs.items():
        bins[x // HASH, z // HASH].append((x, z, levels))
    options = set()
    for index in pending:
        if monotonic() >= deadline:
            break
        part = parts[index]
        if part.module in preserved or index not in boxes or part.matrix[4] != 1:
            continue
        for x0, _, z0, x1, base, z1 in boxes[index]:
            xs = range(int(x0 // HASH), int(x1 // HASH) + 1)
            zs = range(int(z0 // HASH), int(z1 // HASH) + 1)
            columns = (c for cell in product(xs, zs) for c in bins.get(cell, ()))
            for x, z, levels in columns:
                if x0 < x < x1 and z0 < z < z1:
                    for level in levels:
                        gap = (level - base) / PLATE
                        height = round(gap)
                        if 1 <= height <= 10 and abs(gap - height) < 0.01:
                            options.add((height, -base, index, x, z))
    return sorted(options)


def support_hints(parts, groups, section, shapes):
    """Suggest one short vertical gap per loose group, never anchoring to another loose part."""
    targets = {i: n for n, group in enumerate(groups) for i in group if parts[i].module == section}
    if not targets:
        return ""
    pending = {i for group in groups for i in group}
    deadline = monotonic() + 0.5
    boxes = {}
    for i, part in enumerate(parts):
        if monotonic() >= deadline:
            return ""
        if _axis_aligned(part.matrix):
            try:
                boxes[i] = world_boxes(shapes.get(part.part), part)
            except LDrawError:
                continue
    hints = {}
    for height, neg_base, index, x, z in _post_positions(parts, boxes, pending, (), shapes, deadline):
        if index in targets:
            level = -neg_base + height * PLATE
            hints.setdefault(targets[index], f"#{index} above stud ({x:g}, {level:g}, {z:g}), gap {height} plates")
            if len(hints) == 6:
                break
    if not hints:
        return ""
    return ("Possible supports from grounded studs (LDU): " + "; ".join(hints.values())
            + ". Check clearance and socket alignment before filling each gap.")


def _column(part, x, top, z, height, palette):
    stack = []
    for layers, mold in ((3, "3005"), (1, "3024")):
        if palette.allows(mold, part.color):
            count, height = divmod(height, layers)
            for _ in range(count):
                stack.append(replace(part, part=mold, matrix=IDENTITY, position=(x, top, z)))
                top += layers * PLATE
    return [] if height else stack


def support_columns(build, report, repair, preserved, deadline):
    """Find a short column from an installed stud to a stranded piece, shortest gap first."""
    pending = set(report.unplaced) or {i for group in report.floating_groups for i in group}
    parts = build.placements
    boxes = {i: world_boxes(repair.shapes.get(p.part), p) for i, p in enumerate(parts) if _axis_aligned(p.matrix)}
    for height, neg_base, index, x, z in _post_positions(
        parts, boxes, pending, preserved, repair.shapes, deadline
    ):
        if monotonic() >= deadline:
            return
        stack = _column(replace(parts[index], step=parts[-1].step), x, -neg_base, z, height, repair.palette)
        if not stack:
            continue
        try:
            own = [world_boxes(repair.shapes.get(p.part), p) for p in stack]
        except LDrawError:
            continue
        close = [
            i
            for i, existing in boxes.items()
            if any(_near(a, b, PLATE) for layer in own for a in layer for b in existing)
        ]
        nearby = [parts[i] for i in close] + stack
        local_boxes = dict(enumerate([boxes[i] for i in close] + own))
        top = len(close)
        if any(b >= top for _, b in colliding_pairs(nearby, local_boxes, hash_boxes(local_boxes))):
            continue
        pairs = repair.checker.measured_joint_pairs(nearby)
        bottom = len(nearby) - 1
        if (close.index(index), top) in pairs and any(
            a < top and close[a] not in pending and b == bottom for a, b in pairs
        ):
            yield replace(build, placements=parts + stack)


def studded_supports(build, report, repair, preserved, deadline):
    """Try a matching studded plate where a smooth tile strands a stack above it."""
    tiles = {part: size for size, ids in repair.finder.basic_alternatives("tile").items() for part in ids}
    plates = repair.finder.basic_alternatives("plate")
    parts = build.placements
    pending = set(report.unplaced)
    bottoms = defaultdict(list)
    for i in pending:
        p = parts[i]
        if p.matrix[4] == 1 and _axis_aligned(p.matrix):
            for box in world_boxes(repair.shapes.get(p.part), p):
                bottoms[round(box[4], 3)].append((i, box))
    # Start under the lowest stranded course. One joint can unlock the entire facade.
    for i in sorted(range(len(parts)), key=lambda i: -parts[i].position[1]):
        if monotonic() >= deadline:
            return
        p = parts[i]
        if (i in pending or i in repair.locked or p.part not in tiles or p.module in preserved
                or p.matrix[4] != 1 or not _axis_aligned(p.matrix)):
            continue
        shape = repair.shapes.get(p.part)
        targets = {j for box in world_boxes(shape, p) for j, other in bottoms.get(round(box[1], 3), ())
                   if min(box[3], other[3]) > max(box[0], other[0]) and min(box[5], other[5]) > max(box[2], other[2])}
        if not targets:
            continue
        for mold in plates.get(tiles[p.part], ()):
            if not repair.palette.allows(mold, p.color):
                continue
            try:
                plate = repair.shapes.get(mold)
            except LDrawError:
                continue
            if (plate.lo, plate.hi) != (shape.lo, shape.hi):
                continue
            replacement = replace(p, part=mold)
            if any(repair.checker.measured_joint_pairs([replacement, parts[j]]) for j in targets):
                candidate = parts.copy()
                candidate[i] = replacement
                yield replace(build, placements=candidate)
                break
