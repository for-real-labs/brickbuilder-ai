"""Grow a fan from an unused capped stud where the photo shows missing material."""

import json
from dataclasses import replace
from functools import lru_cache
from time import monotonic

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.render import projection, render

from .accents import branches
from .fanfit import hits, make_pose
from .fit import verify
from .individual import templates
from .infill import VIEW, bounds
from .remount import SIZE, pack, rotate, translate
from .workshop import instances

TIPS = {"43710", "43711", "41747", "41748"}


def seats(parts, graph, anchors, sign):
    points = np.array([parts[a].xyz[:2] for a in anchors])
    color = parts[anchors[0]].color
    for i, p in enumerate(parts):
        if (
            p.part in ("3070b", "98138")
            and p.color == color
            and p.matrix[2, 1] > 0.999
            and i in graph
            and graph.degree(i) == 1
            and sign * p.xyz[0] > 0
            and np.linalg.norm(points - p.xyz[:2], axis=1).min() < 76
        ):
            yield i


def optimize(workshop, original, pairs, photo, seconds=18):
    groups = branches(original, pairs)
    fans = {
        sign: [
            a
            for a, row in groups.items()
            if any(original[j].part in TIPS for j in row)
            and original[a].xyz[0] * sign > 0
        ]
        for sign in (1, -1)
    }
    if max(map(len, fans.values())) < 4:
        return
    with Image.open(photo) as image:
        ref = ImageOps.exif_transpose(image).convert("RGBA")
    if ref.getchannel("A").getextrema()[0] > 16 or not ref.getbbox():
        return
    parts = list(original)
    graph = nx.Graph(pairs)
    models = templates(workshop)
    if not models:
        return
    deadline = monotonic() + seconds

    def view(items):
        return render(items, VIEW, SIZE, framing=original, aa=1, threads=1, bg=None)

    camera, scale, *_ = projection(original, VIEW, SIZE)
    picture = view(original)
    x, y, r, b = picture.getbbox()
    span = max(r - x, b - y)
    target = Image.new("RGBA", (SIZE, SIZE))
    ref = ref.crop(ref.getbbox())
    ref.thumbnail((span, span))
    target.paste(ref, ((x + r - ref.width) // 2, (y + b - ref.height) // 2))
    goal = pack(target)

    @lru_cache(maxsize=128)
    def form(sign, n, angle):
        pieces = rotate(models[n, -sign, 1], sign, angle)
        return pieces, pack(view(pieces))

    changes = []
    for sign, pivots in fans.items():
        if len(pivots) < 4 or monotonic() > deadline:
            continue
        color = parts[pivots[0]].color
        edge = next(
            (
                parts[j].color
                for i in pivots
                for j in groups[i]
                if parts[j].part == "11089"
            ),
            71,
        )
        sites = list(seats(parts, graph, pivots, sign))[:96]
        current = pack(view(parts))
        choices = []
        for i in sites:
            for lift in (3, 6, 9, 12):
                pivot = parts[i].xyz - [0, 0, 8 * (lift - 1)]
                dx, dy, _ = np.rint(camera @ pivot * scale).astype(int)
                for angle in range(-65, 36, 5):
                    for n in (6, 8, 10):
                        _, code = form(sign, n, angle)
                        delta = translate(code, int(dx), int(dy)) & ~current
                        gain = (delta & goal).bit_count() - 1.2 * (
                            delta & ~goal
                        ).bit_count()
                        if gain > 35:
                            choices.append((gain, i, lift, n, angle))
        low, high = bounds(parts)
        for gain, i, lift, n, angle in sorted(choices, reverse=True)[:700]:
            if monotonic() > deadline:
                break
            p = parts[i]
            post = [
                replace(p, part="4073", xyz=p.xyz - [0, 0, h * 8]) for h in range(lift)
            ]
            row = [
                replace(
                    q,
                    color=color if q.color == 1 else edge,
                    xyz=post[-1].xyz + q.xyz,
                    section=p.section,
                )
                for q in form(sign, n, angle)[0]
            ]
            if hits(
                make_pose(post + row),
                parts[:i] + parts[i + 1 :],
                np.delete(low, i, 0),
                np.delete(high, i, 0),
            ):
                continue
            parts[i] = post[0]
            parts.extend(post[1:] + row)
            changes.append(
                {"cap": i, "height": lift, "length": n, "angle": angle, "gain": gain}
            )
            break
    if changes:
        return parts, {"extra_branches": changes}


def candidate(workshop, source, dest, photo):
    if not (source / "parts.json").is_file() or not (source / "build.py").is_file():
        return
    stock = json.loads((source / "parts.json").read_text())
    if sum(stock["counts"].get(p, 0) for p in TIPS) < 4:
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    trial = optimize(workshop, instances(result.build), stock["joints"], photo)
    if trial and verify(workshop, dest, *trial):
        return dest
