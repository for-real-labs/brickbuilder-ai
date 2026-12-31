"""Fit a round, rippled water display under an existing five-plate foundation."""

from collections import Counter
from dataclasses import replace
from math import hypot

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .frames import frame
from .infill import bounds
from .sheet import PLATES, TILES, pack


def layers(parts, pairs):
    """Recognize separate base and water sections. Never remove load-bearing scenery."""
    bases = {p.section for p in parts if p.xyz[1] >= -8 and p.color == 0}
    if not bases:
        bases = {
            p.section
            for p in parts
            if p.part == "6162" and p.color == 0 and p.xyz[1] == -24
        }
    if len(bases) != 1:
        return None
    base = next(iter(bases))
    blue = Counter(
        p.section
        for p in parts
        if p.color == 43 and p.xyz[1] == -48 and p.part in TILES.values()
    )
    if not blue:
        return None
    surface, count = blue.most_common(1)[0]
    if count < 16 or surface == base:
        return None
    # A separate plate layer can carry the entire display above a four-plate base.
    foundation = {base}
    upper = {
        parts[j].section
        for i, j in pairs
        for i, j in ((i, j), (j, i))
        if parts[i].section == surface and parts[j].section not in (surface, base)
    }
    if len(upper) == 1:
        deck = [p for p in parts if p.section in upper]
        if len(deck) >= 12 and all(
            p.part in PLATES.values()
            and p.matrix[1, 1] > 0.999
            and p.color in (41, 43, 321, 322)
            and p.xyz[1] == -40
            for p in deck
        ):
            foundation.update(upper)
    foot = [p for p in parts if p.section in foundation]
    field = [p for p in parts if p.section == surface]
    if sum(p.color == 47 for p in field) < 16:
        return None
    stock = set(PLATES.values()) | set(TILES.values())
    if any(
        (p.section == base and p.color != 0)
        or p.matrix[1, 1] < 0.999
        or p.part not in stock | {"2577", "30565", "6003", "6162"}
        or not -40 <= p.xyz[1] <= -8
        for p in foot
    ):
        return None
    if any(
        p.color not in (0, 15, 41, 43, 47, 212, 272, 321, 322)
        or p.part not in stock | {"11477", "54200", "4073", "3005", "6141", "4589"}
        or p.matrix[1, 1] < 0.999
        or not -104 <= p.xyz[1] <= -40
        for p in field
    ):
        return None
    for i, j in pairs:
        sections = {parts[i].section, parts[j].section}
        if surface in sections and not sections <= foundation | {surface}:
            return None
    lo, hi = bounds(foot)
    limits = lo.min(0), hi.max(0)
    if any(not 320 <= n <= 481 for n in (limits[1] - limits[0])[[0, 2]]):
        return None
    if abs(limits[1][1]) > 0.01 or abs(limits[0][1] + 44) > 0.01:
        return None
    # Keep stud phase, even for a half-stud shifted model. Bias an odd deck
    # half a stud right and back when centering the even-sized replacement.
    mid = (limits[0] + limits[1]) / 40
    tile = (
        next(p for p in field if p.part == "3070b")
        if any(p.part == "3070b" for p in field)
        else None
    )
    if tile is None:
        return None
    phase = (tile.xyz / 20) % 1
    x = np.floor(mid[0] - phase[0] + 0.5) + phase[0]
    z = np.floor(mid[2] - phase[2] + 0.5) + phase[2]
    other = [p for p in parts if p.section not in foundation | {surface}]
    if not other:
        return None
    return next(p for p in foot if p.section == base), tile, x, z, other


def lower_bed(parts, pairs):
    """Remove a two-course transparent plate bed and move only its isolated decorations."""
    beds = {
        p.section
        for p in parts
        if p.part in PLATES.values() and p.color == 43 and p.xyz[1] == -56
    }
    if len(beds) != 1:
        return
    bed = {i for i, p in enumerate(parts) if p.section in beds}
    if len(bed) < 24 or any(
        parts[i].part not in PLATES.values()
        or parts[i].color != 43
        or parts[i].xyz[1] not in (-48, -56)
        or parts[i].matrix[1, 1] < 0.999
        for i in bed
    ):
        return
    graph = nx.Graph(pairs)
    graph.add_nodes_from(range(len(parts)))
    if not nx.is_connected(graph):
        return
    elevated = set()
    for group in nx.connected_components(nx.restricted_view(graph, bed, [])):
        if any(parts[i].xyz[1] >= -40 for i in group):
            continue
        if any(
            parts[i].color not in (2, 10, 41, 43, 47, 288, 321, 322, 330)
            or parts[i].xyz[1] < -160
            for i in group
        ):
            return
        elevated.update(group)
    if len(elevated) < 32:
        return
    remap = {i: j for j, i in enumerate(i for i in range(len(parts)) if i not in bed)}
    lowered = [
        replace(parts[i], xyz=parts[i].xyz + [0, 16, 0]) if i in elevated else parts[i]
        for i in remap
    ]
    return layers(
        lowered, [(remap[a], remap[b]) for a, b in pairs if a in remap and b in remap]
    )


def rebuild(parts, pairs, *, preserve=False):
    selected = layers(parts, pairs)
    if not selected and not preserve:
        selected = lower_bed(parts, pairs)
    if selected is None:
        return parts
    base, water, cx, cz, others = selected
    trial = []

    def put(pid, color, x, y, z, yaw=0, f=None):
        pos, matrix = frame(x + cx, y, z + cz, yaw)
        trial.append(
            replace(
                base if y <= 5 and pid != "54200" else water,
                part=pid,
                color=color,
                xyz=np.array(pos),
                matrix=np.array(matrix),
            )
        )

    cells = set()
    if preserve:
        trial.extend(p for p in parts if p.section == base.section)
        if not any(p.part == "2577" for p in trial) or len(trial) + len(others) != sum(
            p.section != water.section for p in parts
        ):
            return parts
    else:
        for sx, sz, yaw in ((1, -1, 0), (-1, -1, 90), (-1, 1, 180), (1, 1, -90)):
            put("6162", 0, sx * 6 + 0.5, 5, sz * 6 - 0.5, yaw)
    for p in trial:
        if p.xyz[1] != -40:
            continue
        for stud in geometry(p.part).studs:
            x, _, z = (p.xyz + p.matrix @ stud[:3]) / 20
            cells.add((round(x - cx), round(z - cz)))
    lo, hi = bounds(others)

    def clearance(x, z):
        dx, dz = 20 * (x + cx), 20 * (z + cz)
        near = (
            (lo[:, 0] < dx + 9.99)
            & (hi[:, 0] > dx - 9.99)
            & (lo[:, 2] < dz + 9.99)
            & (hi[:, 2] > dz - 9.99)
        )
        return -40 - hi[near, 1].max(initial=-999)

    def radius(x, z):
        return hypot(x, z) if preserve else hypot(x - 0.5, z + 0.5)

    if not preserve:
        inside = {(x, z) for x, z in cells if radius(x, z) < 10.8}
        caps = trial
        trial = []
        # Interlock the four quadrants from below to leave a smooth outside rim.
        pack(put, inside, 0, 1, None, 2, True, False)
        trial += caps
    blue = set()
    for x, z in sorted(cells):
        gap = clearance(x, z)
        if gap < 8:
            continue
        r = radius(x, z)
        if r > (9.75 if preserve else 10.65):
            put("3070b", 0, x, 6, z)
            continue
        if r > (8 if preserve else 7.9) or z > 2 or abs(x) > 6 or gap < 20:
            blue.add((x, z))
            continue
        # Vary the height along the crest and reserve space for the sloped cap.
        rise = min(
            int((gap - 16) // 8),
            max(0, round(6 - abs(r - 4) * 1.3 + (((x * 3 + z * 7) % 5) - 2) * 0.85)),
        )
        n = 0
        while n < rise:
            d = 3 if rise - n >= 3 else 1
            n += d
            put(
                "3005" if d == 3 else "3024",
                43 if preserve and n <= 2 else 47,
                x,
                5 + n,
                z,
            )
        if (x + 2 * z) % 5:
            put("54200", 47, x, 5 + rise, z, 90 * ((2 * x + z) % 4))
        else:
            put("4073", 47, x, 6 + rise, z)
    pack(put, blue, 43 if preserve else 322, 6, None, 1, False, True)
    return trial + others
