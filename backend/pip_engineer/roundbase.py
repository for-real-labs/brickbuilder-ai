"""Replace a dense circular plate foundation with four rounded base bricks."""

from dataclasses import replace

import numpy as np

from .frames import frame
from .sheet import PLATES, TILES, strips


def footprint(parts):
    lengths = {pid: k for k, pid in PLATES.items()}
    cells = set()
    for p in parts:
        n = lengths.get(p.part)
        if not n or not np.allclose(p.matrix[:, 1], (0, 1, 0)):
            return set()
        for j in range(n):
            x, _, z = p.xyz / 20 + p.matrix[:, 0] * (j - (n - 1) / 2)
            cells.add((round(float(x), 4), round(float(z), 4)))
    return cells


def rounded(parts):
    if not parts:
        return None
    lower = [p for p in parts if p.xyz[1] >= -24]
    if not lower or len({(p.section, p.color) for p in lower}) != 1:
        return None
    layers = [footprint([p for p in lower if p.xyz[1] == y]) for y in (-8, -16, -24)]
    deck = layers[0]
    if not 340 <= len(deck) <= 455 or any(s != deck for s in layers):
        return None
    if any(p.xyz[1] not in (-8, -16, -24) for p in lower):
        return None
    # Keep the crossed upper layers that bridge the seams between quadrants.
    rest = [p for p in parts if p.xyz[1] < -24]
    if any(
        footprint([p for p in rest if p.xyz[1] == y and p.section == lower[0].section])
        != deck
        for y in (-32, -40)
    ):
        return None
    cx = max(x for x, z in deck) - 11.5
    cz = max(z for x, z in deck) - 11.5
    if any((x - cx) ** 2 + (z - cz) ** 2 > 13**2 for x, z in deck):
        return None
    corners = []
    exposed = set()
    support = set()
    # Number of usable studs in each row of the 6162 top surface.
    widths = (4, 7, 8, 9, 10, 11, 11, 11, 12, 12, 12, 12)
    for sx, sz, yaw in ((1, -1, 0), (-1, -1, 90), (-1, 1, 180), (1, 1, -90)):
        center = np.array([20 * cx + sx * 120, -24, 20 * cz + sz * 120])
        basis = np.array(frame(yaw=yaw)[1])
        corners.append(replace(lower[0], part="6162", xyz=center, matrix=basis))
        for j, width in enumerate(widths):
            for i in range(width):
                x, _, z = (center + basis @ [20 * i - 110, 0, 20 * j - 110]) / 20
                cell = round(float(x), 4), round(float(z), 4)
                support.add(cell)
                if cell not in deck:
                    exposed.add((round(x - cx + 11.5), round(z - cz + 11.5)))
    if not deck <= support:
        return None
    # Cover the exposed rim with tiles on actual studs.
    tiles = []
    for row, start, n in strips(exposed):
        while n:
            length = max(k for k in TILES if k <= n)
            center = [
                20 * (cx - 11.5 + start + (length - 1) / 2),
                -32,
                20 * (cz - 11.5 + row),
            ]
            tiles.append(
                replace(
                    lower[0], part=TILES[length], xyz=np.array(center), matrix=np.eye(3)
                )
            )
            start += length
            n -= length
    return corners + rest + tiles
