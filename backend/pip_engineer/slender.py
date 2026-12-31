"""Rebuild straight cylindrical stalks around a tilted rail, retaining their tips."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.render import render

from .fanfit import hits, make_pose
from .fit import verify
from .infill import VIEW, bounds
from .outline import mask
from .workshop import instances


def columns(parts, pairs):
    """Cut the lowest stacked joint. Nothing above it may have a second support."""
    graph = nx.Graph(pairs)
    bridges = {frozenset(pair) for pair in nx.bridges(graph)}
    columns = []
    for i, p in enumerate(parts):
        if p.part != "3941" or p.matrix[1, 1] < 0.999 or i not in graph:
            continue

        def at(n, i=i, p=p):
            return next(
                (
                    j
                    for j in graph[i]
                    if parts[j].part == p.part
                    and parts[j].color == p.color
                    and np.allclose(parts[j].xyz, p.xyz + [0, n * 24, 0])
                ),
                None,
            )

        j = at(-1)
        if j is None or at(1) is not None or frozenset((i, j)) not in bridges:
            continue
        graph.remove_edge(i, j)
        group = nx.node_connected_component(graph, j)
        graph.add_edge(i, j)
        if 8 <= len(group) < len(parts) * 0.85 and all(
            parts[t].xyz[1] < p.xyz[1] for t in group
        ):
            columns.append((i, group))
    return columns


def stalks(parts, pairs):
    for i, g in columns(parts, pairs):
        foot = parts[i]
        head = [j for j in g if parts[j].part == "4032"]
        if len(head) != 1:
            continue
        cap = parts[head[0]]
        lower = {j for j in g if parts[j].xyz[1] > cap.xyz[1]}
        if not 10 <= len(lower) <= 26 or any(
            parts[j].part != "3941"
            or parts[j].color != foot.color
            or not np.allclose(parts[j].xyz[[0, 2]], foot.xyz[[0, 2]])
            for j in lower
        ):
            continue
        yield foot, g, cap, sorted(g - lower)


def rails(workshop):
    code = []
    for angle in [-20, -14, -8, 8, 14, 20]:
        code.extend(
            [
                f"module('{angle}')",
                f"B=offset_post(0,0,0,1,{angle},1)",
                "put('4032',1,-.5,0,-.5,f=B)",
            ]
        )
    outcome = workshop.runner.run("\n".join(code))
    if outcome.error or not outcome.build:
        return {}
    models = {}
    for p in instances(outcome.build):
        models.setdefault(int(p.section), []).append(p)
    return models


def options(parts, stalk, models):
    foot, _, cap, top = stalk
    for angle, model in models.items():
        anchor = model[-1]
        rise = round((foot.xyz[1] + anchor.xyz[1] - cap.xyz[1]) / 8) + 1
        if not 1 <= rise <= 64:
            continue
        for dx in (-10, 10):
            for dz in (-10, 10):
                base = foot.xyz + [dx, 0, dz]
                origin = base - [0, (rise - 1) * 8, 0]
                pieces = [
                    replace(
                        foot,
                        part="85861",
                        xyz=base - [0, 8 * (i + 1), 0],
                        matrix=np.eye(3),
                    )
                    for i in range(rise - 1)
                ]
                pieces.extend(
                    replace(
                        p, xyz=origin + p.xyz, color=foot.color, section=foot.section
                    )
                    for p in model[:-1]
                )
                rot = anchor.matrix @ cap.matrix.T
                for j in top:
                    p = parts[j]
                    pieces.append(
                        replace(
                            p,
                            xyz=origin + anchor.xyz + rot @ (p.xyz - cap.xyz),
                            matrix=rot @ p.matrix,
                        )
                    )
                yield (angle, dx, dz), pieces


def normalized(image):
    alpha = image.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
    cut = image.crop(alpha.getbbox())
    scale = 192 / max(cut.size)
    size = tuple(max(1, round(scale * n)) for n in cut.size)
    canvas = Image.new("RGBA", (192, 192))
    canvas.paste(cut.resize(size), tuple((192 - n) // 2 for n in size))
    data = np.asarray(canvas, dtype=float) / 255
    data[:, :, :3] *= data[:, :, 3:]
    return data


def candidate(workshop, source, dest, photo):
    if (
        not workshop.allowed_ids
        or not {"85861", "87087", "3666", "3710", "3023", "63864", "3941", "4032"}
        <= workshop.allowed_ids
    ):
        return
    info = json.loads((source / "parts.json").read_text())
    if info["counts"].get("3941", 0) < 11:
        return
    with Image.open(photo) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
        if mask(im) is None:
            return
        target = normalized(im)
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    outcome = workshop.runner.run(script.read_text())
    if outcome.error or not outcome.build:
        return
    parts = instances(outcome.build)
    stems = list(stalks(parts, info["joints"]))
    if not 1 <= len(stems) <= 4:
        return
    models = rails(workshop)

    def score(items):
        data = normalized(render(items, VIEW, 288, bg=None, aa=1, threads=2))
        return float(abs(data - target).sum())

    current = score(parts)
    edits = []
    for stalk in stems:
        rest = [p for j, p in enumerate(parts) if p is not None and j not in stalk[1]]
        lo, hi = bounds(rest)
        trials = []
        for key, items in options(parts, stalk, models):
            if not hits(make_pose(items), rest, lo, hi):
                trials.append((score(rest + items), key, items))
        if not trials:
            continue
        value, key, items = min(trials, key=lambda x: x[0])
        if value < current:
            current = value
            for j in stalk[1]:
                parts[j] = None
            parts.extend(items)
            edits.append(key)
    if edits and verify(
        workshop, dest, [p for p in parts if p is not None], {"rails": edits}
    ):
        return dest
