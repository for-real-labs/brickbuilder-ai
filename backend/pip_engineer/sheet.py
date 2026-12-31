"""Pack a stud mask into alternating rows and columns in any local coordinate frame."""

from itertools import groupby, islice

from pip_agent.kit import KitError

PLATES = {1: "3024", 2: "3023", 3: "3623", 4: "3710", 6: "3666", 8: "3460"}
TILES = {1: "3070b", 2: "3069b", 3: "63864", 4: "2431", 6: "6636", 8: "4162"}


def strips(cells, vertical=False):
    coords = set()
    for x, z in cells:
        if len(coords) >= 6000:
            raise KitError("Mask exceeds 6000 cells")
        if int(x) != x or int(z) != z:
            raise KitError("Use integer stud centers relative to the frame")
        coords.add((x, z) if vertical else (z, x))
    for row, entries in groupby(sorted(coords), key=lambda p: p[0]):
        for _, group in groupby(
            enumerate(entries), key=lambda item: item[1][1] - item[0]
        ):
            run = [cell[1] for _, cell in group]
            yield row, run[0], len(run)


def pack(put, cells, color, y, frame, layers, vertical, tile, *, short=False):
    if type(layers) is not int or not 1 <= layers <= 24:
        raise KitError("Use 1 to 24 layers")
    cells = list(islice(cells, 6001))
    if len(cells) > 6000:
        raise KitError("Mask exceeds 6000 cells")
    for layer in range(layers):
        along_z = bool(vertical) != bool(layer % 2)
        stock = TILES if tile and layer == layers - 1 else PLATES
        if short:
            stock = {
                w: pid
                for w, pid in stock.items()
                if w <= (3 if tile and layer == layers - 1 else 6)
            }
        for row, start, n in strips(cells, along_z):
            # Keep adjacent long runs from sharing a continuous fault line.
            first = True
            while n:
                width = max(length for length in stock if length <= n)
                if first and n in (5, 7) and (row + layer // 2) % 2:
                    width = 2 if n == 5 else 3
                elif first and n > 8 and 4 in stock and (row + layer // 2) % 2:
                    width = 4
                elif not first and n == 7:
                    # A 4+3 tail puts the seam exactly at the last 8+3
                    # joint on the neighboring run (11, 15, 19, ... studs).
                    width = 3
                first = False
                if n > width and n - width == 1 and width > 2:
                    width = max(length for length in stock if length < width)
                center = start + (width - 1) / 2
                x, z = (row, center) if along_z else (center, row)
                put(stock[width], color, x, y + layer, z, 90 if along_z else 0, frame)
                start += width
                n -= width
