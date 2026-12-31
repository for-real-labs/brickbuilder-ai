"""Fit repeated tapered subassemblies independently without re-running the script per pose."""

from dataclasses import replace
from time import monotonic

import numpy as np
from PIL import ImageFilter

from pip_premium_chatgpt.engine.render import render

from .fit import features
from .surfaces import crossings
from .workshop import instances


def templates(workshop, *, leaf=False):
    lines = []
    for length in (6, 8, 10, 12):
        for side in (-1, 1):
            for curved in (True,) if leaf else (False, True):
                lines.append(f"module('{length} {side} {int(curved)}')")
                lines.append(
                    f"frond({length},1,edge=2,side={side})"
                    if leaf
                    else f"plume({length},1,edge=2,side={side},curved={curved})"
                )
    result = workshop.runner.run("\n".join(lines))
    if result.error or not result.build:
        return {}
    models = {}
    for p in instances(result.build):
        models.setdefault(tuple(map(int, p.section.split())), []).append(p)
    return models


def match_plume(group, models):
    """Require a rigid copy of the template, including every part orientation."""
    root = group[0]
    for (n, side, _), model in models.items():
        if [p.part for p in model] != [p.part for p in group]:
            continue
        origin = root.xyz - root.matrix @ model[0].xyz
        if all(
            np.allclose(p.xyz, origin + root.matrix @ q.xyz, atol=0.01)
            and np.allclose(p.matrix, root.matrix @ q.matrix, atol=0.0001)
            for p, q in zip(group, model, strict=True)
        ):
            return n, side, origin
    return None


def variants(group, models, *, reach=18):
    matched = match_plume(group, models)
    if not matched:
        return
    length, side, origin = matched
    root = group[0]
    edge = next((p.color for p in group if p.color != root.color), root.color)
    for n in (6, 8, 10, 12):
        if abs(n - length) > 4:
            continue
        for shape in (False, True):
            if (n, side, shape) not in models:
                continue
            for degrees in range(-reach, reach + 1, 6):
                c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
                rot = root.matrix @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
                yield (
                    (n, degrees, shape),
                    [
                        replace(
                            p,
                            section=root.section,
                            xyz=origin + rot @ p.xyz,
                            matrix=rot @ p.matrix,
                            color=root.color if p.color == 1 else edge,
                        )
                        for p in models[n, side, shape]
                    ],
                )


def optimize(workshop, parts, branches, target, seconds=22):
    """Match isolated groups only. All unchanged contacts outside each group stay fixed."""
    deadline = monotonic() + seconds
    size = target.width
    groups = {}
    assigned = set()
    for anchor, group in branches:
        if group & assigned or not any(
            parts[i].part in ("43710", "43711") for i in group
        ):
            continue
        groups[anchor] = [parts[i] for i in sorted(group)]
        assigned.update(group)
    if not groups:
        return parts, {}
    fixed = [p for i, p in enumerate(parts) if i not in assigned]
    models = templates(workshop)
    goal = features(target.filter(ImageFilter.GaussianBlur(1)))

    def view(items):
        return render(items, (180, 12), size, aa=1, bg=None, framing=parts, threads=1)

    decisions = {}
    for name, group in groups.items():
        if monotonic() >= deadline:
            break
        rest = fixed + [
            p for label, others in groups.items() if label != name for p in others
        ]
        if not rest:
            break
        base = view(rest)

        def score(items, base=base):
            image = base.copy()
            image.alpha_composite(view(items))
            gap = np.abs(features(image.filter(ImageFilter.GaussianBlur(1))) - goal)
            return float(gap[:, :, 3].sum() + gap[:, :, :3].mean(axis=2).sum() * 0.65)

        incumbent = score(group)
        options = []
        for params, changed in variants(group, models):
            error = score(changed) + abs(params[1]) * 0.25
            if error + 5 < incumbent:
                options.append((error, params, changed))
        for error, params, changed in sorted(options)[:5]:
            if monotonic() >= deadline:
                break
            if next(crossings(changed + rest, set(range(len(changed)))), None) is None:
                decisions[name] = params
                groups[name] = changed
                break
    return fixed + [p for group in groups.values() for p in group], decisions
