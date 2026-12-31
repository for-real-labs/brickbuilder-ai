"""Fit a tapered reverse shell to an opposed, side-stud mounted panel."""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from .fit import verify
from .workshop import instances


def panel(parts):
    """Look for a vertical stack of four-stud strips facing away from the photo."""
    rows = defaultdict(list)
    for q in parts:
        if q.part == "3710" and np.allclose(
            q.matrix, ((-1, 0, 0), (0, 0, -1), (0, -1, 0))
        ):
            rows[q.section, q.color, q.xyz[0], q.xyz[2]].append(q.xyz[1])
    for (section, color, x, z), ys in rows.items():
        if not 10 <= len(ys) <= 20 or not np.allclose(np.diff(sorted(ys)), 20):
            continue
        base = max(ys)
        face = z - 8
        skin = [p for p in parts if p.section == section]
        if any(
            p.color != color or abs(p.xyz[0] - x) > 40 or p.xyz[2] < z for p in skin
        ):
            continue
        mounts = [
            p
            for p in parts
            if p.part == "11211"
            and abs(p.xyz[0] - x) == 20
            and p.xyz[2] == face - 10
            and p.matrix[2, 2] == -1
            and min(ys) - 10 <= p.xyz[1] <= base
        ]
        if len(mounts) >= 6:
            return section, color, mounts[0].color, x, base, face, len(ys)


def shell(spec):
    _, skin, trim, x, base, face, n = spec
    code = [
        "module('reverse_contour')",
        f"F=frame({0.5 - x / 20},{-base / 8},{-face / 20},pitch=90,parent=frame(yaw=180))",
    ]
    for h in (0, 2):
        cells = []
        for z in range(0, n, 2):
            margin = min(z // 2, (n - z - 1) // 2)
            r = min(6, 2 + margin * 2) if h == 0 else min(4, 2 + margin)
            cells.extend((u, v) for u in range(-r, r) for v in range(z, min(z + 2, n)))
            if z + 1 >= n or (r < 6 if h == 0 else r < 4):
                continue
            for side in (-1, 1):
                color = trim if h == 0 or margin == 2 else skin
                code.append(
                    f'put("15068",{color},{side * (r - 1) - 0.5},{h + 2},{z + 0.5},{90 * side},f=F)'
                )
        code.append(f"sheet({cells},{trim},{h},f=F,layers=2,short=True)")
    return "\n".join(code)


def shape(workshop, parts):
    spec = panel(parts)
    if not spec:
        return
    result = workshop.runner.run(shell(spec))
    if result.error or not result.build:
        return
    layers = instances(result.build)
    if any(p.part not in workshop.allowed_ids for p in layers):
        return
    return [
        replace(q, xyz=q.xyz + [0, 0, 32]) if q.section == spec[0] else q for q in parts
    ] + layers


def candidate(workshop, source, dest):
    if not {"15068", "11211", "3710"} <= (
        getattr(workshop, "allowed_ids", None) or set()
    ):
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    expanded = shape(workshop, parts)
    if expanded and verify(
        workshop, dest, expanded, {"shell_parts": len(expanded) - len(parts)}
    ):
        return dest
