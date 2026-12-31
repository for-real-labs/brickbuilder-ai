"""Compare longer wedge tips on existing free pivots in the full photo silhouette."""

import json
from dataclasses import replace
from time import monotonic

import networkx as nx
import numpy as np
from PIL import Image, ImageChops, ImageOps

from pip_premium_chatgpt.engine.render import render

from .fanfit import hits, make_pose, neighbors
from .fit import verify
from .frames import frame
from .infill import VIEW, bounds
from .outline import mask
from .surfaces import crossings
from .workshop import instances

WEDGES = {"43710": "41748", "43711": "41747"}


def extend(wedge, cap):
    # The long wedge's slanted underside fouls a second row of studs.
    # Support the hollow row on a plate and use a smooth tile under the slope.
    m = wedge.matrix
    base = wedge.xyz - 10 * m[:, 2]
    up = m[:, 1] * 8
    across = m @ frame(yaw=90)[1]
    side = 20 if wedge.part == "43710" else -20
    return [
        replace(wedge, part=WEDGES[wedge.part], xyz=base - up),
        replace(cap, part="11477", xyz=base - up),
        replace(wedge, part="3023", xyz=base + 2 * up, matrix=across),
        replace(wedge, part="3069b", xyz=base + 2 * up + side * m[:, 0], matrix=across),
    ]


def poses(parts, idx, graph):
    row = [parts[i] for i in idx]
    yield False, row
    for i in idx:
        if parts[i].part not in WEDGES:
            continue
        for j in graph[i]:
            if j in idx and parts[j].part == "54200" and graph.degree(j) == 1:
                trial = row.copy()
                trial[idx.index(i)], trial[idx.index(j)], *extra = extend(
                    parts[i], parts[j]
                )
                trial.extend(extra)
                if next(crossings(trial), None) is None:
                    yield True, trial
                return


def sweep(row, pivot, degrees):
    rot = np.array(frame(roll=degrees)[1])
    return [
        replace(p, xyz=pivot + rot @ (p.xyz - pivot), matrix=rot @ p.matrix)
        for p in row
    ]


def optimize(parts, pairs, target, seconds=18):
    groups, _ = neighbors(parts, pairs)
    if not groups:
        return
    graph = nx.Graph(pairs)
    deadline = monotonic() + seconds
    moving = set().union(*groups.values())
    fixed = [p for i, p in enumerate(parts) if i not in moving]
    current = {a: [parts[i] for i in idx] for a, idx in groups.items()}

    def view(items):
        return render(items, VIEW, 384, framing=parts, bg=None, aa=1, threads=1)

    base = view(fixed)
    views = {a: view(items) for a, items in current.items()}
    changes = {}
    for a in sorted(groups, key=lambda a: parts[a].xyz[1], reverse=True):
        if monotonic() >= deadline:
            break
        scene = base
        rest = list(fixed)
        for b, items in current.items():
            if a != b:
                scene = ImageChops.lighter(scene, views[b])
                rest.extend(items)

        def score(image, scene=scene):
            data = mask(ImageChops.lighter(scene, image))
            return (data & target).sum() / (data | target).sum()

        start = score(views[a])
        opts = []
        for long, row in poses(parts, groups[a], graph):
            for angle in range(-18, 19, 3):
                if not long and not angle:
                    continue
                trial = sweep(row, parts[a].xyz, angle)
                im = view(trial)
                box = im.getbbox()
                if not box:
                    continue
                x, y, r, bottom = box
                if x == 0 or y == 0 or r == 384 or bottom == 384:
                    continue
                gain = score(im) - start
                if gain > 0.00045:
                    opts.append((gain, long, angle, im, trial))
        low, high = bounds(rest)
        for gain, long, angle, im, trial in sorted(opts, key=lambda opt: -opt[0]):
            if hits(make_pose(trial), rest, low, high):
                continue
            current[a] = trial
            views[a] = im
            changes[str(a)] = {
                "long": long,
                "rotation": angle,
                "gain": round(float(gain), 5),
            }
            break
    if changes:
        return fixed + [p for items in current.values() for p in items], {
            "wedges": changes
        }


def candidate(workshop, source, dest, photo):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    stock = json.loads((source / "parts.json").read_text())
    if not (WEDGES.keys() | {"3565"}) & stock["counts"].keys():
        return
    with Image.open(photo) as image:
        target = mask(ImageOps.exif_transpose(image))
    if target is None:
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    trial = optimize(instances(result.build), stock["joints"], target)
    if trial and verify(workshop, dest, *trial):
        return dest


def finish(workshop, source, root, photo):
    """Send only the final qualified combination to the image judge."""
    from . import cheek_fit, tail_fit

    current = source
    for name in ("wedges", "spread"):
        option = candidate(workshop, current, root / name, photo)
        if not option:
            break
        current = option
    current = tail_fit.candidate(workshop, current, root / "tail") or current
    return cheek_fit.candidate(workshop, current, root / "stripe") or current
