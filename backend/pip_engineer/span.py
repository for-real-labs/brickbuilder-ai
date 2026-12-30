"""Evaluate proportional changes to paired fans on a common front stud grid."""

import json
from dataclasses import replace
from time import monotonic

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import render

from .fit import verify
from .individual import templates
from .infill import VIEW
from .outline import mask
from .remount import mounts
from .surfaces import crossings
from .wide_shell import substitute
from .workshop import instances


def shifted(parts, arms, models, move, cut):
    for a, m in arms.items():
        shift = np.array([-20 * move * m.side, 20 * move, 0])
        for j in reversed(m.column):
            yield replace(parts[j], xyz=parts[j].xyz + shift)
        root = parts[m.pieces[0]]
        edge = next(
            (parts[j].color for j in m.pieces if parts[j].color != root.color),
            root.color,
        )
        curved = any(parts[j].part == "11089" for j in m.pieces)
        for p in models[max(6, m.length - cut), -m.side, curved]:
            yield replace(
                p,
                section=root.section,
                color=root.color if p.color == 1 else edge,
                xyz=parts[a].xyz + shift + root.matrix @ p.xyz,
                matrix=root.matrix @ p.matrix,
            )


def fit(workshop, parts, pairs, photo, seconds=18):
    if sum(p.part == "4073" for p in parts) < 10:
        return None
    with Image.open(photo) as image:
        target = mask(ImageOps.exif_transpose(image))
    if target is None:
        return None
    models = templates(workshop)
    fans = list(mounts(parts, pairs, models))
    if len(fans) != 2 or {m.side for fan in fans for m in fan.values()} != {-1, 1}:
        return None
    arms = {a: m for fan in fans for a, m in fan.items()}
    moving = {i for m in arms.values() for i in m.pieces + m.column}
    planes = {parts[m.parent].section for m in arms.values()}
    studs = set()
    for p in parts:
        if p.section not in planes or p.matrix[2, 1] < 0.999:
            continue
        for s in geometry(p.part).studs:
            studs.add(tuple(np.round(p.xyz + p.matrix @ s[:3], 2)))

    extra, detail = substitute(
        parts, nx.Graph(pairs), getattr(workshop, "footprint_matches", {})
    )
    moving.update(detail.get("replaced", []))
    fixed_ids = [i for i in range(len(parts)) if i not in moving]

    def score(items):
        image = mask(render(items, VIEW, 320, bg=None, aa=1))
        return (
            float((image & target).sum() / (image | target).sum())
            if image is not None
            else 0
        )

    deadline = monotonic() + seconds
    baseline = score(parts)
    options = []
    for move in (2, 1, 0, 3):
        if any(
            tuple(
                np.round(
                    parts[a].xyz + [-20 * move * m.side, 20 * move, len(m.column) * 8],
                    2,
                )
            )
            not in studs
            for a, m in arms.items()
        ):
            continue
        for cut in (2, 0):
            if monotonic() >= deadline or move == cut == 0:
                continue
            new = list(shifted(parts, arms, models, move, cut)) + extra
            fixed = [parts[i] for i in fixed_ids]
            # A decorative clip may be displaced by the riser. Only release
            # individual clips with no attached accessory.
            hits = list(
                crossings(fixed + new, set(range(len(fixed), len(fixed) + len(new))))
            )
            remove = {b for b, _ in hits}
            if remove:
                if any(
                    fixed[b].part != "15712"
                    or sum(fixed_ids[b] in pair for pair in pairs) != 1
                    for b in remove
                ):
                    continue
                fixed = [p for j, p in enumerate(fixed) if j not in remove]
            if next(crossings(new), None) is not None:
                continue
            trial = fixed + new
            value = score(trial)
            if value > baseline + 0.008:
                options.append(
                    (
                        value,
                        trial,
                        {
                            "before": baseline,
                            "after": value,
                            "shift": move,
                            "shorten": cut,
                            "clips": len(remove),
                            "panel": detail,
                        },
                    )
                )
    if options:
        _, trial, info = max(options, key=lambda row: row[0])
        return trial, info


def candidate(workshop, source, dest, photo):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    best = fit(workshop, parts, pairs, photo)
    if best and verify(workshop, dest, *best):
        return dest
