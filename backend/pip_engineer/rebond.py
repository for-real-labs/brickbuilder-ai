"""Move a trapped brick seam without changing the outline or bill of materials."""

import re
from dataclasses import replace

import numpy as np

WIDTH = {"3005": 1, "3004": 2, "3622": 3, "3010": 4, "3009": 6, "3008": 8}


def exchange(build, message):
    """Try one adjacent pair in the blocked course. Revalidate the whole assembly."""
    if "No connected order seats" not in message:
        return
    parts = build.placements
    blocked = re.findall(r"#(\d+)\s+(\d+)\s+", message)
    for idx, pid in reversed(blocked):
        i = int(idx)
        if i >= len(parts) or parts[i].part != pid or pid not in WIDTH:
            continue
        a = parts[i]
        axis = np.reshape(a.matrix, (3, 3))[:, 0]
        for j, b in enumerate(parts):
            if (
                b.part not in WIDTH
                or b.part == pid
                or b.module != a.module
                or b.color != a.color
                or b.step != a.step
                or not np.allclose(a.matrix, b.matrix)
            ):
                continue
            distance = 10 * (WIDTH[pid] + WIDTH[b.part])
            delta = np.subtract(b.position, a.position)
            direction = axis * np.sign(delta @ axis)
            if not np.allclose(direction * distance, delta, atol=0.01) or not np.any(
                direction
            ):
                continue
            trial = list(parts)
            trial[i] = replace(
                a, position=tuple(a.position + direction * 20 * WIDTH[b.part])
            )
            trial[j] = replace(
                b, position=tuple(b.position - direction * 20 * WIDTH[pid])
            )
            return replace(build, placements=trial), [i, j]
