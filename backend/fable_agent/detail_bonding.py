"""Turn a seam between two plain pieces while keeping the occupied stud cells identical."""

from dataclasses import replace
from time import monotonic

from .checks import _axis_aligned, world_boxes
from .kit import yaw_matrix
from .shape import STUD


def _footprint(part, shapes):
    boxes = world_boxes(shapes.get(part.part), part)
    x, z = (min(box[k] for box in boxes) for k in (0, 2))
    width = round((max(box[3] for box in boxes) - x) / STUD)
    depth = round((max(box[5] for box in boxes) - z) / STUD)
    return {(x + i * STUD, z + j * STUD) for i in range(width) for j in range(depth)}


def _placements(part, area, shapes):
    # These are plain rectangular bricks or plates. Two quarter-turn orientations cover both footprints.
    alternate = yaw_matrix(90) if abs(part.matrix[0]) > 0.5 else yaw_matrix(0)
    for matrix in dict.fromkeys((part.matrix, alternate)):
        turned = replace(part, matrix=matrix)
        cells = _footprint(turned, shapes)
        left, front = min(cells)
        for x, z in sorted(area):
            dx, dz = x - left, z - front
            moved = {(u + dx, v + dz) for u, v in cells}
            if moved <= area:
                px, py, pz = part.position
                yield replace(turned, position=(px + dx, py, pz + dz)), moved


def rebonded_courses(build, report, bench, preserved, deadline):
    """Offer two-piece rearrangements that straddle a loose column's former seam."""
    loose = {i for group in report.floating_groups for i in group}
    kinds = {
        part: kind
        for kind in ("brick", "plate")
        for alternatives in bench.finder.basic_alternatives(kind).values()
        for part in alternatives
    }
    parts = build.placements
    cells = {
        i: _footprint(p, bench.shapes)
        for i, p in enumerate(parts)
        if p.module not in preserved and p.part in kinds and p.matrix[4] == 1 and _axis_aligned(p.matrix)
    }
    for index in sorted(loose.intersection(cells)):
        a = parts[index]
        edge = {
            (x + dx, z + dz) for x, z in cells[index] for dx, dz in ((STUD, 0), (-STUD, 0), (0, STUD), (0, -STUD))
        }
        for neighbor, other in cells.items():
            if monotonic() >= deadline:
                return
            b = parts[neighbor]
            if (
                neighbor in loose
                or a.module != b.module
                or a.color != b.color
                or a.position[1] != b.position[1]
                or kinds[a.part] != kinds[b.part]
                or cells[index] & other
                or not edge & other
            ):
                continue
            area = cells[index] | other
            for first, second in ((neighbor, index), (index, neighbor)):
                for turn, moved in _placements(parts[first], area, bench.shapes):
                    if not (moved & other and moved & cells[index]):
                        continue
                    rest = area - moved
                    for cover, covered in _placements(parts[second], rest, bench.shapes):
                        if covered == rest:
                            candidate = parts.copy()
                            candidate[first], candidate[second] = turn, cover
                            yield replace(build, placements=candidate)
                            break
