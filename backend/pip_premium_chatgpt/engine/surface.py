"""Optional chamfers for sloping, stepped upper surfaces. Exact accents take priority."""

from .parts import DIRS, layout_colors, standard


def contours(remaining, grid):
    heights = {}
    for x, z, y in grid:
        heights[x, z] = max(heights.get((x, z), -1), y + 1)
    candidates = []
    for (x, z), y in heights.items():
        if y < 3 or (x, z, y - 1) not in remaining:
            continue
        c, section = remaining[x, z, y - 1]
        for direction, (dx, _, dz) in DIRS.items():
            nx, nz = x + dx, z + dz
            back = heights.get((x - dx, z - dz), 0)
            downhill = heights.get((nx, nz), 0)
            next_h = heights.get((nx + dx, nz + dz), 0)
            # A curved 1x2 meets a step of one plate across two studs.
            if downhill == y - 1 and back >= y and next_h <= downhill and (nx, nz, y - 3) in grid:
                proposal = [(x, z, y - 2), (x, z, y - 1), (nx, nz, y - 2)]
                if c in layout_colors("11477") and all(
                    remaining.get(p, (None,))[0] == c for p in proposal
                ):
                    candidates.append((0, -back, proposal, "11477", c, section, direction))
            # Bevel the ends of deep courses. Avoid touching isolated, thin or level roofs.
            if back >= y + 1 and downhill < y - 1 and (x, z, y - 3) in grid:
                proposal = [(x, z, y - 2), (x, z, y - 1)]
                if c in layout_colors("54200") and remaining.get(proposal[0], (None,))[0] == c:
                    candidates.append((1, -back, proposal, "54200", c, section, direction))
    parts = []
    # Two parallel profiles often fit a single broad molded element. Keep
    # the narrow one where an edge changes height, direction or color.
    available = {(n, c, d, points[0]): points for _, _, points, n, c, _, d in candidates}
    for _, __, points, n, c, section, direction in sorted(candidates):
        if not all(p in remaining for p in points):
            continue
        wide = {"11477": "15068", "54200": "85984"}[n]
        dx, _, dz = DIRS[direction]
        a, b, h = points[0]
        other = available.get((n, c, direction, (a + abs(dz), b + abs(dx), h)))
        if other and c in layout_colors(wide) and all(p in remaining for p in other):
            points = points + other
            n = wide
        x, z, y = map(min, zip(*points))
        parts.append(standard(n, x, z, y, c, direction, section))
        for p in points:
            del remaining[p]
    return parts
