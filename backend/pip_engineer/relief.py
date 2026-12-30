"""Add optional foreground depth to shallow transparent mosaics and foliage."""

from collections import Counter
from dataclasses import replace

import numpy as np

from .frames import frame
from .sheet import PLATES
from .surfaces import crossings


def planting(parts, level):
    plants = [p for p in parts if p.part == "32607" and p.color in (2, 288)]
    if not plants:
        return parts
    lengths = {p: n for n, p in PLATES.items()}
    studs = set()
    for p in parts:
        if (
            p.part in lengths
            and abs(p.xyz[1] - level) < 0.01
            and p.matrix[1, 1] > 0.999
        ):
            n = lengths[p.part]
            for j in range(n):
                studs.add(
                    tuple((p.xyz + 20 * (j - (n - 1) / 2) * p.matrix[:, 0]).round(3))
                )
    if not studs:
        return parts
    # Prefer unused studs on the near rim that already have a planted backdrop.
    low = min(z for x, y, z in studs)
    sites = []
    for x, y, z in sorted(studs):
        pos = np.array([x, y, z])
        dist = min(np.linalg.norm(pos - q.xyz) for q in plants)
        if (
            z <= low + 60
            and dist < 95
            and all(np.linalg.norm(p.xyz - pos) > 16 for p in parts if p.xyz[1] < y + 1)
        ):
            sites.append((z, dist, x))
    trial = list(parts)
    chosen = []
    for z, _, x in sorted(sites)[:12]:
        if any((x - a) ** 2 + (z - b) ** 2 < 35**2 for a, b in chosen):
            continue
        pos = np.array([x, level, z])
        for name, height, yaw in [
            ("6255", 16, 180),
            ("30176", 24, 90),
            ("32607", 8, 0),
            ("32607", 8, 90),
        ]:
            offset = np.array([0, 8, 0])
            block = [
                replace(
                    plants[0],
                    xyz=pos - offset,
                    part="4073",
                    matrix=np.eye(3),
                    color=288,
                ),
                replace(
                    plants[0],
                    xyz=pos - offset - [0, height, 0],
                    part=name,
                    matrix=np.array(frame(yaw=yaw)[1]),
                ),
            ]
            if next(crossings(block + trial, {0, 1}), None) is None:
                trial.extend(block)
                chosen.append((x, z))
                break
        if len(chosen) >= 4:
            break
    return trial


def relief(parts):
    """Lift a subset of shallow clear mosaics on a translucent tiled field."""
    groups = Counter()
    eligible = []
    for i, p in enumerate(parts):
        if (
            p.matrix[1, 1] < 0.999
            or p.color != 47
            or p.part not in ("54200", "3024", "4073", "11477")
        ):
            continue
        origin = p.xyz + [0, 8 if p.part in ("3024", "4073") else 0, 0]
        y = round(float(origin[1]), 3)
        groups[y] += 1
        eligible.append((i, y, origin))
    if not groups:
        return parts
    level, count = groups.most_common(1)[0]
    water = [
        p
        for p in parts
        if p.color == 43
        and p.part == "3070b"
        and p.matrix[1, 1] > 0.999
        and abs(p.xyz[1] + 8 - level) < 0.01
    ]
    if count < 12 or len(water) < 8:
        return parts
    center = (min(p.xyz[2] for p in water) + max(p.xyz[2] for p in water)) / 2
    trial = list(parts)
    for i, y, origin in eligible:
        if len(trial) - len(parts) >= 90 or len(trial) >= 2990:
            break
        if y != level or origin[2] >= center:
            continue
        p = parts[i]
        lift = 3 if round((origin[0] + origin[2]) / 20) % 3 else 1
        if p.part == "11477":
            base = [
                replace(p, part="3024", xyz=origin + p.matrix[:, 2] * dx - [0, 8, 0])
                for dx in (-10, 10)
            ]
            lift = 1
        else:
            base = [
                replace(
                    p,
                    part="3005" if lift == 3 else "3024",
                    xyz=origin - [0, 8 * lift, 0],
                )
            ]
        trial[i] = replace(p, xyz=p.xyz - [0, 8 * lift, 0])
        if (
            next(
                crossings(
                    trial + base, {i, *range(len(trial), len(trial) + len(base))}
                ),
                None,
            )
            is not None
        ):
            trial[i] = p
            continue
        trial.extend(base)
    return planting(trial, level)
