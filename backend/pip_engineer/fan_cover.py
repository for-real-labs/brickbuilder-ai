"""Fit a curved cover across adjacent pivots, on two studs where possible."""

from collections import Counter
from dataclasses import replace
from math import atan, degrees
from time import monotonic

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import palette

from .fanfit import hits, make_pose, neighbors
from .frames import frame
from .infill import bounds, sites


def supports(p, pt, lift):
    """Leave the last seat round so the cover can turn on the stud."""
    upright = np.array(frame(pitch=90)[1])
    level = 0
    while level < lift:
        brick = lift - level > 3
        level += 3 if brick else 1
        yield replace(
            p,
            part="3062b" if brick else "4073",
            xyz=pt - [0, 0, 8 * level],
            matrix=upright,
        )


def cover(p, pt, angle, lift, start, n, side, sign, trim, seam):
    basis = np.array(frame(pitch=90, yaw=angle - 90)[1])

    def shape(pid, x, h, z=side * 0.5, rot=0, color=p.color):
        return replace(
            p,
            part=pid,
            color=color,
            xyz=pt - [0, 0, 8 * lift] + basis @ [(x - start) * 20, -h * 8, z * 20],
            matrix=basis @ np.array(frame(yaw=rot)[1]),
        )

    yield shape({10: "3832", 12: "2445", 8: "3034"}[n], (n - 1) / 2, 1)
    for i in range(0, n, 2):
        if i in (0, n - 2):
            yield shape("15068", i + 0.5, 1, rot=90 if i == 0 else -90)
            continue
        yield shape("3021", i + 0.5, 2, (side + sign) * 0.5, 90, seam)
        yield shape("15068", i + 0.5, 2, rot=90)
        yield shape(
            "11477",
            i + 0.5,
            2,
            side * 0.5 + 1.5 * sign,
            90,
            trim if i < n / 2 else p.color,
        )


def mounting_options(pool, sign, center, length):
    for pos, index in pool.items():
        pt = np.array(pos)
        for span in range(3, min(10, length)):
            tip = pt + [20 * sign, -20 * span, 0]
            if tuple(tip) not in pool:
                continue
            # Rotate the opposite one-stud offsets into each other at equal radius.
            angle = sign * 2 * degrees(atan(1 / span))
            for start in range(length - span):
                yield index, pt, tip, angle, sign, start
        for angle in (21, 15, 9):
            for side in (-1, 1):
                start = round((length - 1) / 2 + (center[1] - pt[1]) / 20)
                if 2 <= start < length - 2:
                    yield index, pt, None, sign * angle, side, start


def rank(pool, sign, center, length):
    choices = []
    for item in mounting_options(pool, sign, center, length):
        _, pt, tip, angle, side, start = item
        basis = np.array(frame(pitch=90, yaw=angle - 90)[1])
        middle = pt + basis @ [((length - 1) / 2 - start) * 20, 0, side * 10]
        score = np.abs(middle[:2] - center[:2]).sum() + abs(angle - 21 * sign) * 1.4
        if score < 76:
            choices.append((score + (0 if tip is not None else 32), item))
    return sorted(choices, key=lambda row: row[0])


def highlight(counts, color):
    def rgb(code):
        value = palette().get(code, (None, 0))[1]
        return np.array([(value >> k) & 255 for k in (16, 8, 0)])

    base = rgb(color)
    for c, count in counts.most_common():
        if c not in palette() or palette()[c][2]:
            continue
        shade = rgb(c)
        if (
            count >= 12
            and shade.mean() > base.mean() + 25
            and np.ptp(shade) > 45
            and np.argmax(shade) == np.argmax(base)
        ):
            return c
    return color


def fit_cover(parts, anchors, sign, deadline):
    low, high = bounds(parts)
    points = np.array([p.xyz for p in anchors])
    center = points.mean(axis=0)
    center[0] -= sign * (30 if np.ptp(points[:, 0]) <= 90 else -10)
    height = np.ptp(points[:, 1])
    if not 140 <= height <= 280 or np.ptp(points[:, 0]) > 140:
        return parts, None
    length = 12 if height >= 190 else 10
    color = Counter(p.color for p in anchors).most_common(1)[0][0]
    counts = Counter(p.color for p in parts)
    trim = highlight(counts, color)
    pool = {
        tuple(pt): i
        for i, pt, rear in sites(parts, low, high)
        if not rear
        and parts[i].color == color
        and 0 < pt[2] - points[:, 2].max() <= 32
        and abs(pt[0] - center[0]) < 100
        and abs(pt[1] - center[1]) < 160
    }
    cached = {}

    def post(pt, lift):
        key = tuple(pt), lift
        if key not in cached:
            group = list(supports(parts[pool[tuple(pt)]], pt, lift))
            cached[key] = None if hits(make_pose(group), parts, low, high) else group
        return cached[key]

    for _, (index, pt, tip, angle, side, start) in rank(pool, sign, center, length)[
        :240
    ]:
        if tip is not None and np.ptp(points[:, 0]) > 90:
            continue
        if monotonic() > deadline:
            break
        for lift in (14, 12, 16, 10):
            first = post(pt, lift)
            if not first:
                continue
            second = post(tip, lift) if tip is not None else []
            if second is None:
                continue
            skin = list(
                cover(
                    parts[index],
                    pt,
                    angle,
                    lift,
                    start,
                    length,
                    side,
                    sign,
                    trim,
                    0 if 0 in counts else color,
                )
            )
            if hits(make_pose(skin), parts, low, high):
                continue
            # Seat every support before the long plate can close over it.
            return parts + first + second + skin, {
                "mount": index,
                "brace": pool[tuple(tip)] if tip is not None else None,
                "angle": angle,
                "lift": lift,
            }
    return parts, None


def clad(parts, pairs, trial, seconds=12):
    groups, edges = neighbors(parts, pairs)
    edits = []
    deadline = monotonic() + seconds
    for indices in nx.connected_components(nx.Graph(edges)):
        if len(indices) < 4:
            continue
        signs = {np.sign(parts[groups[i][0]].matrix[0, 0]) for i in indices}
        if len(signs) != 1 or 0 in signs:
            continue
        trial, edit = fit_cover(
            trial, [parts[i] for i in sorted(indices)], int(signs.pop()), deadline
        )
        if edit:
            edits.append(edit)
    return trial, edits


def candidate(workshop, source, dest, photo):
    """Only submit verified combinations to the existing final photo review."""
    import json

    from .fanfit import optimize
    from .fit import verify
    from .workshop import instances

    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return None
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    posed, rotations = optimize(parts, pairs, photo, workshop=workshop)
    if not rotations:
        return None
    trial, covers = clad(parts, pairs, posed)
    metadata = {"source": source.name, "poses": rotations}
    if covers and verify(workshop, dest, trial, {**metadata, "covers": covers}):
        return dest
    fallback = dest.with_name(dest.name + "-pose")
    if verify(workshop, fallback, posed, metadata):
        return fallback
    return None
