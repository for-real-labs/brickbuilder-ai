"""Seat two tapered tips at a pair of front studs on an open, plate-built jaw."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import bounds
from .ornaments import MOLDS, bracket
from .sheet import PLATES, TILES
from .surfaces import crossings
from .workshop import instances


def trim(p, seat):
    """Clip a plate or tile at the outer side stud while preserving its inner end."""
    for stock in (PLATES, TILES):
        length = next((n for n, pid in stock.items() if pid == p.part), None)
        if not length:
            continue
        axis = seat.matrix[:, 0]
        if abs(axis @ p.matrix[:, 0]) < 0.999:
            return
        edge = axis @ (p.xyz - seat.xyz) / 20 + (length - 1) / 2
        if abs(edge - round(edge)) > 0.001:
            return
        cut = max(0, round(edge))
        if cut >= length:
            return []
        if length - cut in stock:
            return [replace(p, part=stock[length - cut], xyz=p.xyz - 10 * cut * axis)]
        return
    if p.part in ("61406", "61406p05") and p.matrix[:, 1] @ seat.matrix[:, 1] > 0.999:
        return []
    if p.part == "54200" and seat.matrix[:, 0] @ (p.xyz - seat.xyz) > 10:
        return []


def fuse(rails):
    """Replace three flush courses with an equal-height brick."""
    bricks = {"3024": "3005", "3023": "3004", "3623": "3622", "3710": "3010"}
    if len(rails) != 3 or rails[0].part not in bricks:
        return rails
    first = rails[0]
    if not all(
        p.part == first.part
        and p.color == first.color
        and np.allclose(p.matrix, first.matrix)
        for p in rails
    ):
        return rails
    ordered = sorted(rails, key=lambda p: p.xyz @ first.matrix[:, 1])
    if all(
        np.allclose(p.xyz, ordered[0].xyz + 8 * i * first.matrix[:, 1], atol=0.01)
        for i, p in enumerate(ordered)
    ):
        return [replace(ordered[0], part=bricks[first.part])]
    return rails


def point(root, side, angle, name):
    base = root.xyz + root.matrix @ [0, 10, -10]
    upright = root.matrix @ frame(pitch=90)[1]
    rot = upright @ frame(yaw=angle)[1]
    post = replace(
        root,
        section=name,
        part="4073",
        color=0,
        xyz=base - 8 * upright[:, 1],
        matrix=upright,
    )
    return [
        post,
        replace(
            post,
            part="61406",
            xyz=base + rot @ [0, -16, side * 10],
            matrix=rot @ frame(yaw=-90)[1],
        ),
    ]


def pendant_eye(parts, graph, node):
    """An earlier detail pass may have mounted an ornament below the eye."""
    if graph.degree(node) != 2:
        return None, set()
    axis = parts[node].matrix[:, 1]
    for j in graph[node]:
        if parts[j].part != "3710":
            continue
        branch = nx.node_connected_component(nx.restricted_view(graph, [node], []), j)
        if len(branch) > 10 or any(
            parts[i].section != parts[node].section for i in branch
        ):
            continue
        for i in graph[j]:
            p = parts[i]
            if (
                p.part == "98138"
                and p.color == 0
                and graph.degree(i) == 1
                and np.allclose(p.xyz, parts[node].xyz - 16 * axis, atol=0.01)
            ):
                return i, branch
    return None, set()


def assembly(parts, graph, ids, top, bottom):
    seat = parts[top]
    slots = {}
    for i in graph:
        p = parts[i]
        if p.part != "87087" or not np.allclose(p.matrix, seat.matrix):
            continue
        rel = seat.matrix.T @ (p.xyz - seat.xyz)
        if abs(rel[1]) + abs(rel[2]) < 0.01:
            slots[round(rel[0])] = i
    if 20 in slots or -20 not in slots or -40 not in slots:
        return

    def cap(i):
        return next(
            (
                j
                for j in graph[i]
                if graph.degree(j) == 1
                and parts[j].part in ("54200", "98138", "3070b")
                and parts[j].matrix[:, 1] @ seat.matrix[:, 2] > 0.999
            ),
            None,
        )

    upper, lower, cheek, eye = map(cap, (top, bottom, slots[-20], slots[-40]))
    # A single two-stud cheek may cover both the tip and its neighbor.
    if upper is None and cheek is None:
        for j in graph[slots[-20]]:
            q = parts[j]
            if (
                q.part == "11477"
                and set(graph[j]) <= {top, slots[-20]}
                and np.allclose(
                    q.xyz, seat.xyz + seat.matrix @ [-10, 10, -10], atol=0.01
                )
            ):
                upper = cheek = j
                break
    spacers = []
    node = slots[-40]
    while eye is None and len(spacers) < 3:
        post = next(
            (
                j
                for j in graph[node]
                if j not in spacers and parts[j].part == "4073" and graph.degree(j) == 2
            ),
            None,
        )
        if post is None:
            break
        spacers.append(post)
        node = post
        eye = cap(node)
    if eye is None and spacers:
        eye, branch = pendant_eye(parts, graph, node)
        spacers.extend(branch)
    if (
        None in (upper, lower, cheek, eye)
        or parts[eye].color != 0
        or parts[eye].part != "98138"
    ):
        return
    rails = {}
    for i in ids:
        p = parts[i]
        group = trim(p, seat)
        if group is None:
            return
        rails.setdefault(p.section, []).extend(group)
    if len(rails) != 2 or not any(rails.values()):
        return
    omit = set(ids) | {upper, lower, cheek, eye}
    omit.update(spacers)
    for i in ids:
        if parts[i].part in ("61406", "61406p05") and any(
            (parts[j].xyz - parts[i].xyz) @ seat.matrix[:, 1] < 0 for j in graph[i]
        ):
            return
    fixed = [p for i, p in enumerate(parts) if i not in omit]
    for row in rails.values():
        fixed.extend(fuse(row))
    flat = parts[cheek]
    if flat.part == "11477":
        flat = replace(
            flat,
            part="3070b",
            xyz=seat.xyz + seat.matrix @ [-20, 10, -18],
            matrix=seat.matrix @ frame(pitch=90)[1],
        )
    elif flat.part == "54200":
        flat = replace(flat, part="3070b", xyz=flat.xyz - 8 * flat.matrix[:, 1])
    fixed.append(flat)
    names = sorted(
        rails,
        key=lambda s: np.mean(
            [parts[i].xyz @ seat.matrix[:, 1] for i in ids if parts[i].section == s]
        ),
    )
    fixed += point(seat, 1, -19, names[0]) + point(parts[bottom], -1, 0, names[1])
    root = replace(
        parts[spacers[0] if spacers else eye],
        part="4073",
        color=flat.color,
        section="fish",
    )
    low, high = bounds(fixed)
    for lift in range(3, 6):
        extra = list(bracket(root, MOLDS["fish"], lift, -90))
        tile = extra[-3]
        axis = root.matrix @ frame(yaw=-38)[1]
        extra[-3] = replace(
            tile,
            part="3023",
            color=seat.color,
            matrix=axis,
            xyz=tile.xyz + axis @ [10, 0, 0],
        )
        extra.append(
            replace(parts[eye], matrix=axis, xyz=tile.xyz + axis @ [20, -8, 0])
        )
        if (
            not hits(make_pose(extra), fixed, low, high)
            and next(crossings(extra), None) is None
        ):
            return fixed + extra


def candidate(workshop, source, dest):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.exists() or not (source / "parts.json").exists():
        return
    stock = json.loads((source / "parts.json").read_text())
    names = [s for s in stock.get("sections", {}) if "beak" in s.lower()]
    if len(names) != 2 or not any("fish" in s.lower() for s in names):
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    ids = [i for i, p in enumerate(parts) if p.section in names]
    graph = nx.Graph(stock["joints"])
    for i, j in graph.edges:
        p, q = parts[i], parts[j]
        if p.part != "87087" or q.part != p.part or not np.allclose(q.matrix, p.matrix):
            continue
        if p.matrix[2, 2] < 0.999 or not np.allclose(
            abs(p.matrix.T @ (q.xyz - p.xyz)), [0, 24, 0], atol=0.01
        ):
            continue
        top, bottom = (i, j) if p.xyz[1] < q.xyz[1] else (j, i)
        trial = assembly(parts, graph, ids, top, bottom)
        if trial and verify(workshop, dest, trial, {"tapers": names, "mount": top}):
            return dest
