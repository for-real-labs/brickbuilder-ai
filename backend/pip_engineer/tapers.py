"""Offer a narrower pose for two independently mounted tapered panels."""

import json
from dataclasses import replace

import numpy as np

from .fit import pivot_groups, turn, verify
from .frames import frame
from .surfaces import crossings
from .workshop import instances


def opposing(parts, pairs):
    """Find front-facing wedges straddling a gap, without using section names."""
    blades = {
        i
        for i, p in enumerate(parts)
        if p.part in ("61406", "61406p05") and p.matrix[2, 1] > 0.999
    }
    if len(blades) != 2:
        return
    pivots = {
        next(iter(g)): a
        for a, g in pivot_groups(parts, pairs, minimum=1)
        if len(g) == 1 and g <= blades and parts[a].matrix[2, 1] > 0.999
    }
    if len(pivots) != 2:
        return
    top, bottom = sorted(pivots, key=lambda i: parts[i].xyz[1])
    a, b = pivots[top], pivots[bottom]
    u, v = parts[top], parts[bottom]
    side = np.sign(-u.matrix[0, 2])
    if min(-side * u.matrix[0, 2], -side * v.matrix[0, 2]) < 0.55:
        return
    if not 25 <= np.linalg.norm((parts[a].xyz - parts[b].xyz)[:2]) <= 52:
        return
    # The second panel must be independently supported and set further back.
    depth = round((v.xyz[2] - u.xyz[2]) / 8)
    if not 1 <= depth <= 3 or abs(v.xyz[2] - u.xyz[2] - depth * 8) > 0.01:
        return
    tips = (v.xyz - 150 * v.matrix[:, 2]) - (u.xyz - 150 * u.matrix[:, 2])
    if tips[1] < 70:
        return
    return (top, a), (bottom, b), side, depth


def trim(parts, center):
    caps = {
        p.section
        for p in parts
        if p.part == "98138"
        and p.color == 0
        and p.section
        and np.linalg.norm(p.xyz - center) < 90
    }
    if len(caps) != 1:
        return
    curves = [p for p in parts if p.section in caps and p.part == "11477"]
    if len(curves) != 1:
        return
    curve = curves[0]
    for i, p in enumerate(parts):
        if p.section not in caps or p.part != "3069b" or p.matrix[2, 1] < 0.999:
            continue
        offset = p.matrix.T @ (p.xyz - curve.xyz)
        if abs(offset[1] + 8) > 0.01 or abs(offset[0]) > 41 or abs(offset[2]) > 41:
            continue
        yaw = 90 if offset[0] < 1 else -90
        parts[i] = replace(
            p,
            part="11477",
            xyz=p.xyz + p.matrix[:, 1] * 8,
            matrix=p.matrix @ frame(yaw=yaw)[1],
        )


def narrow(parts, pairs):
    pair = opposing(parts, pairs)
    if not pair:
        return
    (top, a), (bottom, b), side, depth = pair
    # Bring the lower blade just in front of the other. Keep the middle free.
    trial = list(parts)
    post = parts[b]
    for k in range(1, depth + 2):
        trial.append(replace(post, xyz=post.xyz - post.matrix[:, 1] * 8 * k))
    trial[bottom] = replace(
        parts[bottom], xyz=parts[bottom].xyz - post.matrix[:, 1] * 8 * (depth + 1)
    )
    trim(trial, post.xyz)
    for upper, lower in [(4, 10), (4, 8), (3, 6)]:
        moved = turn(turn(trial, a, {top}, side * upper), b, {bottom}, -side * lower)
        tips = [moved[i].xyz - 150 * moved[i].matrix[:, 2] for i in (top, bottom)]
        if tips[1][1] - tips[0][1] < 15 or next(crossings(moved), None) is not None:
            continue
        return moved, {
            "pivots": [a, b],
            "extra_plates": depth + 1,
            "turns": [side * upper, -side * lower],
        }


def candidate(workshop, source, dest):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    pose = narrow(parts, pairs)
    if pose and verify(workshop, dest, *pose):
        return dest
