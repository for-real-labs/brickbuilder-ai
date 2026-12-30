"""Extend paired side tiles along the photo contour, keeping their four supporting studs."""

from dataclasses import replace

import numpy as np

from .sheet import PLATES, TILES
from .surfaces import crossings


def trim_pairs(parts):
    pool = {}
    for i, p in enumerate(parts):
        if p.part != "3069b" or abs(p.matrix[2, 1]) < 0.999:
            continue
        key = p.section, p.color, tuple(p.matrix.round(4).flat)
        for sign in (-1, 1):
            neighbor = tuple((p.xyz + sign * 20 * p.matrix[:, 2]).round(3))
            if (key, neighbor) in pool:
                yield pool[key, neighbor], i
        pool[key, tuple(p.xyz.round(3))] = i


def extend(parts, a, b, length, sign):
    trial = list(parts)
    p = parts[a]
    basis = p.matrix[:, [2, 1, 0]].copy()
    basis[:, 2] *= -1
    center = (p.xyz + parts[b].xyz) / 2 + sign * (length - 2) * 10 * basis[:, 0]
    for i, side in ((a, -1), (b, 1)):
        trial[i] = replace(
            parts[i],
            part=TILES[length],
            xyz=center + side * 10 * p.matrix[:, 0],
            matrix=basis,
        )
    return trial


def supported(parts, tile):
    lengths = {v: k for k, v in PLATES.items()}
    lengths.update({"3020": 4, "3021": 3, "3034": 8})
    contacts = set()
    for p in parts:
        if (
            p.part not in lengths
            or p.section != tile.section
            or not np.allclose(p.matrix[:, 1], tile.matrix[:, 1])
        ):
            continue
        width = 2 if p.part in {"3020", "3021", "3034"} else 1
        for j in range(TILES_LENGTH[tile.part]):
            center = (
                tile.xyz
                + tile.matrix[:, 1] * 8
                + (j - (TILES_LENGTH[tile.part] - 1) / 2) * 20 * tile.matrix[:, 0]
            )
            x, y, z = p.matrix.T @ (center - p.xyz)
            u, v = x / 20 + (lengths[p.part] - 1) / 2, z / 20 + (width - 1) / 2
            if (
                abs(y) < 0.01
                and abs(u - round(u)) < 0.001
                and abs(v - round(v)) < 0.001
                and 0 <= round(u) < lengths[p.part]
                and 0 <= round(v) < width
            ):
                contacts.add(j)
    return len(contacts) >= 2


TILES_LENGTH = {v: k for k, v in TILES.items()}


def clad(parts, score):
    best = parts
    used = set()
    changes = []
    value = score(parts)
    for a, b in list(trim_pairs(parts))[:8]:
        if a in used or b in used:
            continue
        options = []
        for n in (4, 6, 8):
            for sign in (-1, 1):
                trial = extend(best, a, b, n, sign)
                error = score(trial)
                if error < value - 0.00045:
                    options.append((error, n, sign, trial))
        for error, n, sign, trial in sorted(options):
            if next(crossings(trial, {a, b}), None) is None:
                best, value = trial, error
                changes.append((a, b, n, sign))
                used.update((a, b))
                for i, j in ((a, b), (b, a)):
                    tile = replace(best[i], xyz=2 * best[i].xyz - best[j].xyz)
                    if not supported(best, tile):
                        continue
                    wider = [*best, tile]
                    updated = score(wider)
                    if (
                        updated < value - 0.00045
                        and next(crossings(wider, {len(best)}), None) is None
                    ):
                        best, value = wider, updated
                        changes.append((i, j, n, "adjacent"))
                break
    return best, changes
