"""Try stronger color boundaries and capped round details on exposed faces."""

from collections import Counter
from dataclasses import replace

import numpy as np

from .frames import frame
from .surfaces import crossings


def contrast(parts, pairs):
    degree = Counter(i for pair in pairs for i in pair)
    roundels = [
        i
        for i, p in enumerate(parts)
        if p.part == "4073"
        and p.color == 0
        and abs(p.matrix[2, 1]) > 0.999
        and degree[i] == 1
    ]
    if not 1 <= len(roundels) <= 4:
        return parts
    markings = {parts[i].section for i in roundels}
    # Continue the same highlight along a curved trim where it was cut short.
    strips = Counter(
        p.section for p in parts if p.part == "11477" and p.color in (212, 322)
    )
    azure = any(p.color == 321 for p in parts)
    trial = []
    for i, p in enumerate(parts):
        if p.section in markings and p.color == 484:
            p = replace(p, color=25)
        if (
            azure
            and strips[p.section] >= 2
            and p.part == "11477"
            and p.color in (212, 272, 322)
        ):
            p = replace(p, color=321)
        trial.append(p)
        if i in roundels:
            trial.append(replace(p, part="98138", xyz=p.xyz - p.matrix[:, 1] * 8))
    return trial


def foliage(parts):
    """Replace individual tiles around green stems with leaf mounts."""
    stems = [p for p in parts if p.part == "3062b" and p.color in (2, 288)]
    if not stems or not any(p.part == "6162" for p in parts):
        return parts
    sites = []
    for i, p in enumerate(parts):
        if p.part != "3070b" or p.color != 322 or p.matrix[1, 1] < 0.999:
            continue
        dist = min(np.linalg.norm(p.xyz - q.xyz) for q in stems)
        if dist < 85:
            sites.append((p.xyz[2], dist, i))
    result = list(parts)
    total = 0
    for _, _, i in sorted(sites)[:6]:
        tile = parts[i]
        rest = result[:i] + result[i + 1 :]
        for pid, h, yaw in [
            ("6255", 16, 180),
            ("30176", 24, 90),
            ("32607", 8, 0),
            ("32607", 8, 90),
        ]:
            mount = replace(tile, part="4073", color=288)
            plant = replace(
                tile,
                part=pid,
                color=2,
                xyz=tile.xyz - [0, h, 0],
                matrix=np.array(frame(yaw=yaw)[1]),
            )
            if next(crossings([mount, plant] + rest, {0, 1}), None) is None:
                result[i] = mount
                result.append(plant)
                total += 1
                break
        if total == 3:
            break
    return result if total else parts


def candidate(workshop, source, folder):
    import json

    from .fit import verify
    from .workshop import instances

    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return None
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    vivid = contrast(parts, pairs)
    leaves = foliage(vivid)
    if leaves is not vivid and verify(
        workshop,
        folder / "leaves",
        leaves,
        {
            "source": source.name,
            "roundels": vivid is not parts,
            "leaves": len(leaves) - len(vivid),
        },
    ):
        return folder / "leaves"
    if vivid is not parts and verify(
        workshop, folder / "contrast", vivid, {"source": source.name, "roundels": True}
    ):
        return folder / "contrast"
    return None
