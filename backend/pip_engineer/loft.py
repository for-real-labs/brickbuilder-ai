"""Elliptical plate courses for volumes with a changing profile."""

from pip_agent.kit import KitError


def courses(profile, recesses):
    """Keep all layers on the same stud grid, including at changes in radius."""
    if not isinstance(profile, (list, tuple)) or not 1 <= len(profile) <= 24:
        raise KitError("Use 1..24 cross sections")
    if not isinstance(recesses, (list, tuple)) or len(recesses) > 256:
        raise KitError("Use a list of up to 256 recessed studs")
    wells = {}
    for x, z, first, stop in recesses:
        if (
            not all(type(n) is int for n in (x, z, first, stop))
            or not 0 <= first < stop <= 48
        ):
            raise KitError(
                "Recesses need integer x,z,start,stop within the layer range"
            )
        for layer in range(first, stop):
            wells.setdefault(layer, set()).add((x, z))
    y = 0
    for width, depth, count in profile:
        if (
            not all(type(n) is int and 1 <= n <= 32 for n in (width, depth, count))
            or y + count > 48
        ):
            raise KitError("Use integer diameters 1..32 and at most 48 plate layers")
        cells = {
            (x, z)
            for x in range(-(width // 2), (width + 1) // 2)
            for z in range(-(depth // 2), (depth + 1) // 2)
            if ((2 * x + 1 - width % 2) / width) ** 2
            + ((2 * z + 1 - depth % 2) / depth) ** 2
            <= 1
        }
        for _ in range(count):
            layer = cells - wells.get(y, set())
            if not layer:
                raise KitError("A cross section cannot be empty")
            yield y, sorted(layer)
            y += 1


def brick_course(cells):
    """Seat a central 2x4, then put pairs along the perimeter. Leave singles for plates."""
    remaining = set(cells)
    xs, zs = zip(*cells, strict=True)
    x = (min(xs) + max(xs)) // 2
    z = (min(zs) + max(zs) - 3) // 2

    def fill(a, b, w, d):
        footprint = {(a + i, b + j) for i in range(w) for j in range(d)}
        if footprint <= remaining:
            remaining.difference_update(footprint)
            return True
        return False

    if fill(x, z, 2, 4):
        yield "3001", x + 0.5, z + 1.5, 90
    for b in sorted(set(zs)):
        if fill(x, b, 2, 1):
            yield "3004", x + 0.5, b, 0
    for a, b in sorted(remaining):
        if fill(a, b, 1, 2):
            yield "3004", a, b + 0.5, 90
        elif fill(a, b, 2, 1):
            yield "3004", a + 0.5, b, 0
    for a, b in sorted(remaining):
        yield "3024", a, b, 0


def build(put, sheet, profile, color, y, f, recesses, bricks, backed):
    layers = list(courses(profile, recesses))
    i = 0
    while i < len(layers):
        _, cells = layers[i]
        if (
            bricks
            and (backed or i >= 2)
            and i + 2 < len(layers)
            and layers[i + 1][1] == cells == layers[i + 2][1]
        ):
            for pid, x, z, yaw in brick_course(cells):
                for j in range(3 if pid == "3024" else 1):
                    put(pid, color, x, y + i + j, z, yaw, f)
            i += 3
        else:
            sheet(cells, color, y + i, f=f, layers=1, vertical=i % 2 == 0, short=True)
            i += 1
    return i
