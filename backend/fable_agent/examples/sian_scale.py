"""Rebrick the measured Sián shell at two-fifths scale with standard, stocked pieces."""
from dataclasses import replace
from functools import lru_cache

import numpy as np
from scipy.ndimage import minimum_filter

from ..helpers.cars import build_wheels
from ..kit import Build, IDENTITY, Kit, Placement, yaw_matrix

SCALE = .4
X = np.arange(-130, 131, 20)
Z = np.arange(-470, 111, 20)
PLATES = "3024 3023b 3623 3710 3666 3460 4477 60479 3022 3021 3020 3795 3034 3832 2445 91988 4282 3031 3032 3035 3030 3029 3958 3036 3033 3027 3026 92438 41539".split()
TILES = "3070b 3069b 63864 2431 6636 4162 3068b 87079 69729".split()


def _shell(source, library):
    """Sample both sides of the actual car onto the compact stud grid; omit running gear."""
    height = np.full((len(X), len(Z)), np.inf)
    vertices = {}
    for row in source.rows:
        if row.module in {"wheels", "axles", "chassis", "mirrors"}:
            continue
        if row.part not in vertices:
            mesh, _ = library.colored_surface(row.part)
            vertices[row.part] = np.unique(mesh.reshape(-1, 3), axis=0)
        points = (vertices[row.part] @ np.reshape(row.matrix, (3, 3)).T + row.position) * SCALE
        ix = np.floor((points[:, 0] - X[0] + 10) / 20).astype(int)
        iz = np.floor((points[:, 2] - Z[0] + 10) / 20).astype(int)
        inside = (ix >= 0) & (ix < len(X)) & (iz >= 0) & (iz < len(Z))
        np.minimum.at(height, (ix[inside], iz[inside]), points[inside, 1])
    height = np.minimum(height, height[::-1])
    filled = minimum_filter(height, size=3)
    return np.where(np.isfinite(height), height, filled)


def _color(x, z, y, height):
    if not np.isfinite(height):
        return -1
    side = abs(x)
    wheel = min(abs(z + 320), abs(z))
    # Narrow the prow and tail to follow the donor's plan-view taper.
    outer = np.interp(z, (-470, -450, -420, -375, -300, -240, -150, -85, 45, 85, 110),
                     (64, 88, 112, 135, 135, 113, 113, 135, 135, 113, 86))
    if side > outer:
        return -1
    top = np.clip(round(height / 8) * 8, -120, -24)
    # Keep the overhang, wheels and fenders clear at the new wheel radius.
    if side >= 110 and wheel <= 50 and y >= -72:
        return -1
    if side <= 90 and wheel == 10 and y in (-8, -16, -24):
        return -1
    if side >= 90 and wheel <= 50 and y in (-80, -88):
        return 27
    if side >= 110 and wheel <= 50:
        top = min(top, -88)
    # The single molded screen and the two raked hood panels have flat studded seats.
    if side < 60 and -310 <= z <= -210:
        top = -72
    if side < 40 and -450 <= z <= -390:
        top = -40
    if y < top:
        return -1
    if y == 0:
        return 0 if side <= 90 else -1
    if y >= -24:
        return 0 if side > 50 else 72
    if y >= -40 and side > 75 and -265 < z < -105:
        return 0
    if -205 <= z <= -105 and 45 < side < 84 and y <= -80:
        return 0
    if z < -365 and side >= 50 and y == top:
        if (z, side) in {(-430, 70), (-410, 90), (-390, 70), (-390, 110)}:
            return 15
        if side in (70, 90):
            return 0
    if -105 <= z < 60 and side <= 32 and y == top:
        return 0 if (z // 20) % 2 == 0 else 72
    if z >= 70 and side >= 50 and -58 <= y <= -40:
        return 4
    if z >= 85 and y >= -40:
        return 0
    return 27


def compact_sian(source, bench):
    """Build new running gear and bonded courses from the upper envelope of the full model."""
    rows = []
    for station in (-320, 0):
        kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
        build_wheels(kit, 0, 0, 0, style="truck", width=10, color="Pearl_Gold")
        for row in kit.build.placements:
            rows.append(replace(row, position=tuple(np.array(row.position) + [-100, 0, station - 20]),
                                module="axle mounts" if row.part == "32064a" else "wheels"))

    @lru_cache(None)
    def choices(tile, color):
        result = []
        for part in TILES if tile else PLATES:
            if not bench.palette.allows(part, color):
                continue
            shape = bench.shapes.get(part)
            wide, deep = (round((shape.hi[i] - shape.lo[i]) / 20) for i in (0, 2))
            result.append((wide, deep, IDENTITY, part))
            if wide != deep:
                result.append((deep, wide, yaw_matrix(90), part))
        return result

    heights = _shell(source, bench.library)
    courses = [np.array([[_color(x, z, y, heights[i, j]) for j, z in enumerate(Z)]
                         for i, x in enumerate(X)]) for y in range(0, -129, -8)]
    previous = np.full(heights.shape, -1)
    for layer, original in enumerate(courses[:-1]):
        cells = original.copy()
        above = courses[layer + 1]
        used = np.full(cells.shape, -1)
        dx, dz = (1 if layer % 2 else -1), (1 if layer % 3 else -1)
        y = -8 * layer
        for i in list(range(len(X)))[::dx]:
            for j in list(range(len(Z)))[::dz]:
                color = int(cells[i, j])
                if color < 0:
                    continue
                best = None
                for w, d, turn, part in choices(False, color):
                    a, b = min(i, i + dx * (w - 1)), min(j, j + dz * (d - 1))
                    if a < 0 or b < 0 or a + w > len(X) or b + d > len(Z):
                        continue
                    area = np.s_[a:a + w, b:b + d]
                    if not np.all(cells[area] == color):
                        continue
                    bonds = len(set(previous[area].ravel()) - {-1})
                    score = w * d + min(4, bonds) * 1.1 + (w if layer % 2 else d) * .015
                    if best is None or score > best[0]:
                        best = score, w, d, turn, part, a, b, area
                if best is None:
                    raise ValueError("No stocked plate fits a compact body cell")
                _, w, d, turn, part, a, b, area = best
                x, z = X[a] + 10 * (w - 1), Z[b] + 10 * (d - 1)
                min_x = min(abs(X[a:a+w]))
                screen = min_x < 60 and Z[b] <= -210 and Z[b+d-1] >= -310
                bonnet = min_x < 40 and Z[b] <= -390 and Z[b+d-1] >= -450
                if y <= -40 and not screen and not bonnet and (above[area] < 0).all():
                    turn, part = next(((r, p) for tw, td, r, p in choices(True, color) if (tw, td) == (w, d)),
                                      (turn, part))
                module = ("chassis" if y >= -24 else "roof" if y <= -96 else
                          "bonnet" if z < -320 else "engine deck" if z >= 0 else "body")
                used[area] = len(rows)
                cells[area] = -1
                rows.append(Placement(part, color, (int(x), y, int(z)), turn, module))
        previous = used
    rows.append(Placement("65633", 40, (0, -104, -210), IDENTITY, "windscreen"))
    for x in (-20, 20):
        rows.append(Placement("30363", 27, (x, -64, -390), IDENTITY, "bonnet"))
    return Build(rows, credits={source.credit})
