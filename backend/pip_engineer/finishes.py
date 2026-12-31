"""Optional finishing assembly for small plant tips and smooth paired slopes."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import bounds
from .workshop import instances


def foliage(parts, graph):
    result = list(parts)
    for i, p in enumerate(parts):
        if (
            p.part != "4589"
            or p.color not in (2, 288)
            or p.matrix[1, 1] < 0.999
            or i not in graph
            or graph.degree(i) != 1
        ):
            continue
        parent = parts[next(iter(graph[i]))]
        if parent.part not in ("6141", "4073", "3062b") or parent.color not in (2, 288):
            continue
        rest = result[:i] + result[i + 1 :]
        low, high = bounds(rest)
        for pid, height in (("6255", 16), ("30176", 24), ("32607", 8)):
            for angle in (0, 180, 90, -90, 45, 135, -45, -135, 30, 60):
                leaf = replace(
                    p,
                    part=pid,
                    xyz=p.xyz + [0, 24 - height, 0],
                    matrix=np.array(frame(yaw=angle)[1]),
                )
                if not hits(make_pose([leaf]), rest, low, high):
                    result[i] = leaf
                    break
            if result[i] is not p:
                break
    return result


def broaden(parts, graph):
    """A pair of wide 4-long slopes can fit a six-long pair flanked by tiles."""
    for base in graph:
        if parts[base].part != "3020":
            continue
        tips = [
            i for i in graph[base] if parts[i].part == "42022" and graph.degree(i) == 1
        ]
        tiles = [
            i for i in graph[base] if parts[i].part == "3069b" and graph.degree(i) == 1
        ]
        if len(tips) != 2 or len(tiles) != 2:
            continue
        a, b = (parts[i] for i in tips)
        if a.color != b.color or not np.allclose(a.matrix, b.matrix):
            continue
        if not np.isclose(abs((b.xyz - a.xyz) @ a.matrix[:, 0]), 20) or not np.isclose(
            np.linalg.norm(b.xyz - a.xyz), 20
        ):
            continue
        mid = (a.xyz + b.xyz) / 2
        expected = [mid + a.matrix @ [x, 16, 0] for x in (-30, 30)]
        if not all(
            any(np.allclose(parts[i].xyz, pt) for i in tiles) for pt in expected
        ):
            continue
        fixed = [p for i, p in enumerate(parts) if i not in tips + tiles]
        slopes = [
            replace(a, part="30363", xyz=mid + a.matrix @ [x, 0, 10]) for x in (-20, 20)
        ]
        if not hits(make_pose(slopes), fixed, *bounds(fixed)):
            return fixed + slopes
    return parts


def candidate(workshop, source, dest):
    script = source / "build.py"
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    graph = nx.Graph(json.loads((source / "parts.json").read_text())["joints"])
    trial = foliage(parts, graph)
    changes = sum(a is not b for a, b in zip(parts, trial, strict=True))
    shifted = raise_mark(trial, graph)
    final = broaden(shifted, graph)
    if (changes or final is not trial) and verify(
        workshop,
        dest,
        final,
        {"leaves": changes, "wide": final is not shifted, "eye": shifted is not trial},
    ):
        return dest


def raise_mark(parts, graph):
    """Move a recessed round eye to the outer cap of a nearby projecting detail."""
    eyes = [
        i
        for i, p in enumerate(parts)
        if "eye" in p.section.lower()
        and p.color == 0
        and p.part == "98138"
        and i in graph
        and graph.degree(i) == 1
    ]
    for i in eyes:
        j = next(iter(graph[i]))
        if parts[j].part not in ("6141", "4073") or graph.degree(j) != 2:
            continue
        support = parts[next(iter(set(graph[j]) - {i}))]
        eye = parts[i]
        for n, cap in enumerate(parts):
            if (
                cap.part != "98138"
                or n not in graph
                or graph.degree(n) != 1
                or parts[next(iter(graph[n]))].part != "4070"
            ):
                continue
            x, y, z = eye.matrix.T @ (cap.xyz - eye.xyz)
            if not (abs(z) < 10 and 15 < abs(x) < 40 and -60 < y < -20):
                continue
            sign = np.sign(x)
            rot = cap.matrix @ frame(yaw=-30 * sign)[1]
            step = 10 * sign * rot[:, 0]
            trial = list(parts)
            for index in (i, j):
                trial[index] = replace(parts[index], color=support.color)
            trial[n] = replace(
                cap, part="3023", matrix=rot, color=support.color, xyz=cap.xyz + step
            )
            trial.append(
                replace(eye, matrix=rot, xyz=cap.xyz + 2 * step - 8 * rot[:, 1])
            )
            return trial
    return parts
