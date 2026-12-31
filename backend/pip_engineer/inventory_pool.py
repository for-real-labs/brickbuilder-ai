"""Fit a bracketed pool under supported scenery using the supplied part palette."""

import json
from dataclasses import replace

import numpy as np

from .fit import verify
from .infill import bounds
from .podium import deck
from .roundbase import footprint
from .sheet import PLATES, TILES
from .workshop import instances

REQUIRED = {
    "3001",
    "44728",
    "3022",
    "3068b",
    "3039",
    "93606",
    "4190",
    "3023",
    "3024",
    "54200",
    "3069b",
    "3070b",
}


def isolate(parts, pairs):
    # Only exchange a uniform stack of circular plates and non-structural water.
    sections = {p.section for p in parts if p.xyz[1] == -8 and p.color == 0}
    if len(sections) != 1:
        return
    base = sections.pop()
    foundation = [p for p in parts if p.section == base]
    if any(p.color != 0 for p in foundation):
        return
    heights = sorted({p.xyz[1] for p in foundation}, reverse=True)
    if not 3 <= len(heights) <= 5 or heights != [
        -8 * i for i in range(1, len(heights) + 1)
    ]:
        return
    layers = [footprint([p for p in foundation if p.xyz[1] == h]) for h in heights]
    floor = layers[0]
    if not 285 <= len(floor) <= 360 or any(layer != floor for layer in layers):
        return
    xs, zs = zip(*floor, strict=True)
    center = tuple(min(axis) + 9.5 + (max(axis) - min(axis) == 20) for axis in (xs, zs))
    if any(max(axis) - min(axis) not in (19, 20) for axis in (xs, zs)):
        return
    if any(np.hypot(x - center[0], z - center[1]) > 11.5 for x, z in floor):
        return
    surface = {
        q.section
        for q in parts
        if q.color in (43, 47, 362)
        and q.part in {"3069b", "3023", "54200", "4190", "85861"}
    }
    skin = [p for p in parts if p.section in surface]
    if (
        len(skin) < 40
        or sum(q.color == 47 for q in skin) < 16
        or sum(q.color == 362 for q in skin) < 10
    ):
        return
    allowed = set(PLATES.values()) | set(TILES.values()) | {"4190", "54200", "85861"}
    if any(
        p.part not in allowed
        or p.color not in (43, 47, 362, 321)
        or p.matrix[1, 1] < 0.999
        for p in skin
    ):
        return
    for i, j in pairs:
        pair = {parts[i].section, parts[j].section}
        if pair & surface and not pair <= surface | {base}:
            return
    lift = [0, -40 - heights[-1], 0]
    fixed = [
        replace(p, xyz=p.xyz + lift) for p in parts if p.section not in surface | {base}
    ]
    if fixed:
        return fixed, center


def spray(accents, center=(0, 0)):
    lo, hi = bounds(accents)
    cells = {}
    cx, cz = center
    for x, z in deck():
        u = x + cx
        v = z + cz
        above = (
            (lo[:, 0] < (u + 1) * 20 - 0.1)
            & (hi[:, 0] > u * 20 + 0.1)
            & (lo[:, 2] < (v + 1) * 20 - 0.1)
            & (hi[:, 2] > v * 20 + 0.1)
        )
        free = int(((-hi[above, 1]).min(initial=170) - 40) / 8)
        if free >= 1:
            cells[x, z] = free
    code = ['module("rim")', f"D=podium(0,f=frame({cx},0,{cz}))", 'module("surf")']
    for x, z in sorted(cells, key=lambda t: (t[1], t[0])):
        if (x, z) not in cells:
            continue
        pair = (x + 1, z) in cells
        room = cells.pop((x, z))
        if pair:
            room = min(room, cells.pop((x + 1, z)))
        u = x + 0.5 * pair
        radius = ((u - 1) ** 2 + (z + 2) ** 2) ** 0.5
        crest = min(
            room - 3,
            round(11 - 1.75 * abs(radius - 4.5) - 0.38 * abs(u) - 0.53 * abs(z + 3)),
        )
        if crest > 1 and z < 2 and x >= -5:
            block = (
                pair
                and min(cells.get((x, z + 1), 0), cells.get((x + 1, z + 1), 0))
                >= crest + 4
                and (x + z) % 3 == 0
            )
            if block:
                for a in [x, x + 1]:
                    cells.pop((a, z + 1))
            for j in range(crest):
                c = 321 if j == 0 else 43 if j == 1 else 47
                code.append(f'put("{3023 if pair else 3024}",{c},{u},{j},{z},f=D)')
                if block and j < 2:
                    code.append(f'put("3023",43,{u},{j},{z + 1},f=D)')
            if block:
                code.append(
                    f'place_ldu("4190",47,*frame({x + 1},{crest + 1},{z},parent=D))'
                )
            else:
                for a in range(x, x + 1 + pair):
                    code.append(
                        f'put("54200",47,{a},{crest},{z},{(a + z) % 4 * 90},f=D)'
                    )
        else:
            code.append(f'put("{"3069b" if pair else "3070b"}",362,{u},0,{z},f=D)')
    return "\n".join(code)


def candidate(workshop, source, dest):
    if not REQUIRED <= (getattr(workshop, "allowed_ids", None) or set()):
        return
    info = json.loads((source / "parts.json").read_text())
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    run = workshop.runner.run(path.read_text())
    if run.error or not run.build:
        return
    split = isolate(instances(run.build), info["joints"])
    if not split:
        return
    fixed, center = split
    result = workshop.runner.run(spray(fixed, center))
    if result.error or not result.build:
        return
    base = instances(result.build)
    if any(q.part not in workshop.allowed_ids for q in base):
        return
    rim = [q for q in base if q.section == "rim"]
    water = [q for q in base if q.section == "surf"]
    if verify(
        workshop, dest, rim + fixed + water, {"rim": len(rim), "water": len(water)}
    ):
        return dest
