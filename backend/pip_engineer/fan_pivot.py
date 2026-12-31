"""Mount a long fairing on a turntable at the root of a rotating fan."""

import json
from collections import Counter
from dataclasses import replace
from time import monotonic

import networkx as nx
import numpy as np

from .fan_cover import cover, highlight
from .fan_shell import fans
from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import bounds
from .surfaces import crossings
from .workshop import instances


def angles(cap, sign, target):
    # The two rings are sixteen-sided. Match the facets at the seating surface.
    axis = sign * np.degrees(np.arctan2(cap.matrix[1, 0], cap.matrix[0, 0]))
    options = [axis + 22.5 * n for n in range(-10, 11)]
    return sorted((a for a in options if 5 <= a <= 42), key=lambda a: abs(a - target))


def place(cap, sign, angle, lift, length, start, trim, seam):
    basis = np.array(frame(pitch=90, yaw=sign * angle - 90)[1])
    for level in range(1, lift):
        yield replace(cap, part="3022", xyz=cap.xyz - [0, 0, 8 * level])
    seat = cap.xyz - [0, 0, 8 * lift]
    yield replace(cap, part="3680", xyz=seat)
    yield replace(cap, part="3679", color=71, xyz=seat, matrix=basis)
    pt = cap.xyz - basis[:, 2] * sign * 10
    for p in cover(cap, pt, sign * angle, lift, start, length, sign, sign, trim, seam):
        yield replace(p, color=trim) if p.part == "11477" else p


def mount(parts, graph, fan, deadline):
    sign, anchors, groups = fan
    points = np.array([parts[i].xyz for i in anchors])
    center = points.mean(0)
    height = np.ptp(points[:, 1])
    if not 140 <= height <= 260:
        return
    target = np.degrees(np.arctan2(np.ptp(points[:, 0]), height))
    counts = Counter(p.color for p in parts)
    near = sorted(
        anchors, key=lambda i: (parts[i].xyz[2], abs(parts[i].xyz[1] - center[1]))
    )
    for anchor in near[:3]:
        ids = groups[anchor]
        # Replace only an isolated 2x2 curved cap immediately above the pivot.
        caps = [
            i
            for i in ids
            if parts[i].part == "15068"
            and graph.degree(i) == 1
            and abs(parts[i].matrix[2, 1] - 1) < 0.001
            and np.linalg.norm(parts[i].xyz - parts[anchor].xyz) < 21
        ]
        if not caps:
            continue
        idx = caps[0]
        cap = parts[idx]
        rest = parts[:idx] + parts[idx + 1 :]
        low, high = bounds(rest)
        trim = highlight(counts, cap.color)
        for angle in angles(cap, sign, target):
            for n in (12, 10, 8):
                if n * 20 > height + 60:
                    continue
                start = round((n - 2) / 2 + (center[1] - cap.xyz[1]) / 20) + 0.5
                if not 1 <= start < n - 1:
                    continue
                for lift in (4, 5, 3, 6, 2):
                    if monotonic() > deadline:
                        return
                    pieces = list(
                        place(
                            cap,
                            sign,
                            angle,
                            lift,
                            n,
                            start,
                            trim,
                            0 if 0 in counts else cap.color,
                        )
                    )
                    if hits(make_pose(pieces), rest, low, high):
                        continue
                    if next(crossings(pieces), None) is not None:
                        continue
                    return (
                        idx,
                        pieces,
                        {
                            "anchor": anchor,
                            "length": n,
                            "angle": float(angle),
                            "lift": lift,
                        },
                    )


def candidate(workshop, source, dest):
    script = source / "build.py"
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    stock = json.loads((source / "parts.json").read_text())
    if stock["counts"].get("15068", 0) < 3:
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = stock["joints"]
    graph = nx.Graph(pairs)
    changes = []
    for fan in list(fans(parts, pairs))[:3]:
        choice = mount(parts, graph, fan, monotonic() + 4)
        if choice:
            idx, pieces, meta = choice
            parts[idx] = pieces[0]
            parts.extend(pieces[1:])
            changes.append(meta)
    if changes and verify(workshop, dest, parts, {"turntables": changes}):
        return dest
