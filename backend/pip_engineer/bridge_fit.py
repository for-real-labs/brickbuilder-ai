"""Close exposed spans between two forward-facing mounts on a common beam."""

import json
from dataclasses import replace
from itertools import combinations

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import bounds
from .workshop import instances


def spans(parts, pairs):
    graph = nx.Graph(pairs)
    for i, p in enumerate(parts):
        if i not in graph or p.matrix[1, 1] < 0.999 or len(geometry(p.part).studs) < 16:
            continue
        posts = [
            parts[j]
            for j in graph[i]
            if parts[j].part == "11211" and np.allclose(parts[j].matrix, np.eye(3))
        ]
        for a, b in combinations(sorted(posts, key=lambda q: q.xyz[0]), 2):
            dx, dy, dz = b.xyz - a.xyz
            if (
                dx < 160
                or abs(dy) + abs(dz) > 0.01
                or abs(a.xyz[1] + 24 - p.xyz[1]) > 0.01
            ):
                continue
            studs = {
                tuple((p.xyz + p.matrix @ s[:3]).round(3))
                for s in geometry(p.part).studs
                if s[4] < -0.999
            }
            for root, direction in [(a, 1), (b, -1)]:
                site = root.xyz + [40 * direction, 0, 0]
                if not all(
                    tuple((site + [x, 24, 0]).round(3)) in studs for x in (-10, 10)
                ):
                    continue
                inner = [
                    q
                    for q in parts
                    if q.part == "11211"
                    and np.allclose(q.xyz[:2], (site + [40 * direction, 0, 0])[:2])
                    and abs(q.xyz[2] - site[2]) <= 60
                ]
                if inner:
                    yield replace(root, xyz=site), inner[0].color


def cover(root, shade, depth):
    def piece(pid, x, y, z, pitch=0, yaw=0):
        return replace(
            root,
            part=pid,
            color=shade if pitch else root.color,
            xyz=root.xyz + [x, y, z],
            matrix=np.array(frame(pitch=pitch, yaw=yaw)[1]),
        )

    # Two side-stud bricks separated by two plates give a four-row mounting grid.
    for offset in (0, -40):
        yield piece("11211", 0, offset, 0)
        yield piece("3023", 0, offset - 8, 0)
        yield piece("3023", 0, offset - 16, 0)
    for n in range(depth):
        yield piece("3020", 0, -20, -18 - 8 * n, 90, 90)
    z = -18 - 8 * depth
    if depth:
        yield piece("3795", 0, 0, z, 90, 90)
        for x in (-10, 10):
            yield piece("50950", x, 30, z - 24, 90, 180)
            yield piece("50950", x, -30, z - 24, 90)
    else:
        yield piece("3020", 0, -20, z, 90, 90)
        yield piece("15068", 0, -10, z - 16, 90, 180)
        yield piece("15068", 0, -50, z - 16, 90)


def candidate(workshop, source, dest):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    trial = list(parts)
    choices = []
    for root, shade in spans(parts, pairs):
        low, high = bounds(trial)
        for depth in (4, 3, 5, 2, 0):
            extra = list(cover(root, shade, depth))
            if not hits(make_pose(extra), trial, low, high):
                trial.extend(extra)
                choices.append({"origin": root.xyz.tolist(), "depth": depth})
                break
        if len(choices) >= 4:
            break
    if choices and verify(workshop, dest, trial, {"covers": choices}):
        return dest
