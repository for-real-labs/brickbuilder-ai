"""Consolidate a tapered panel and expose steep accents occluded by scenery."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .fit import verify
from .footprint import matches
from .frames import frame
from .wide_shell import substitute
from .workshop import instances


def consolidate(parts, graph):
    """Recognize two wedge skins on a saddle with a row of round details above."""
    for i, p in enumerate(parts):
        if p.part != "50956" or graph.degree(i) != 1:
            continue
        saddle = next(iter(graph[i]))
        if parts[saddle].part != "3020":
            continue
        basis = p.matrix
        origin = p.xyz + basis @ [10, 32, 30]
        # Use the support plane and its local grid, independent of names or order.
        nearby = {}
        for j, q in enumerate(parts):
            v = basis.T @ (q.xyz - origin)
            if (
                np.max(abs(v)) < 205
                and np.max(abs(v - v.round())) < 0.01
                and np.allclose(q.matrix, basis, atol=0.001)
            ):
                nearby[tuple(v.round().astype(int))] = j
        mate = nearby.get((10, -32, -30))
        if mate is None or parts[mate].part != "50955" or set(graph[mate]) != {saddle}:
            continue
        support = [nearby.get((0, 0, z)) for z in range(0, -161, -40)]
        if any(j is None or parts[j].part not in {"3795", "3034"} for j in support):
            continue
        if set(graph[saddle]) != {i, mate, support[3], support[2]}:
            continue
        caps = {
            j
            for (x, y, z), j in nearby.items()
            if y == -8
            and z == -10
            and abs(x) < 60
            and parts[j].part == "4073"
            and set(graph[j]) == {support[0]}
        }
        if len(caps) < 2:
            continue
        remove = {i, mate, saddle, *caps}
        for b in support:
            for j in graph[b]:
                q = parts[j]
                if (
                    graph.degree(j) == 1
                    and q.part in {"3070b", "11477"}
                    and q.color == p.color
                    and np.allclose(q.matrix, basis, atol=0.001)
                ):
                    remove.add(j)
        # Require a single smooth skin with matching footprint and a full
        # rectangle of top studs. Infer the row count from the original wedges.
        mesh = geometry(p.part)
        w, _, d = np.rint((mesh.high - mesh.low) / 20).astype(int)
        for pid, _, yaw in matches(2 * w, d, len(caps), len(mesh.studs)):
            shell = geometry(pid)
            if yaw or abs(shell.high[1] - 48) > 0.01 or abs(shell.high[2] - 20) > 0.01:
                continue
            changed = [
                replace(p, part=pid, xyz=origin - basis[:, 1] * 48),
                replace(p, part="3001", xyz=origin - basis[:, 1] * 24),
            ]
            return changed, {
                "part": pid,
                "footprint": [int(2 * w), int(d)],
                "grid": [len(caps), len(mesh.studs)],
                "replaced": sorted(remove),
            }
    return [], {}


def paired_fins(p, center):
    trial = []

    def add(pid, x, h, z, yaw=0, root=p, base=center, out=trial):
        out.append(
            replace(
                root,
                part=pid,
                xyz=base + root.matrix @ [x, -h, z],
                matrix=root.matrix @ frame(yaw=yaw)[1],
            )
        )

    for s in (-1, 1):
        add("3020", 20 * s, 8, -30, 90)
        add("3023", 20 * s, 16, -20)
        add("3794b", 20 * s, 24, -20)
        add("60481a", 20 * s, 72, -20, -12 * s)
        add("3070b", 20 * s, 80, -20, -12 * s)
    return trial


def fins(parts, graph):
    """Lift low decorative slopes on a display deck, clearing only loose transparent trim."""
    for i, p in enumerate(parts):
        if p.part != "4286" or graph.degree(i) != 1 or p.matrix[1, 1] < 0.999:
            continue
        floor = next(iter(graph[i]))
        if parts[floor].part != "6162":
            continue
        row = {
            j
            for j, q in enumerate(parts)
            if q.part == p.part and q.color == p.color and q.section == p.section
        }
        if len(row) != 3 or not all(
            set(graph[j]) == {floor} and np.allclose(parts[j].matrix, p.matrix)
            for j in row
        ):
            continue
        center = p.xyz + p.matrix @ [10, 24, 0]
        local = np.array([p.matrix.T @ (q.xyz - center) for q in parts])
        if {tuple(local[j].round()) for j in row} != {
            (-30, -24, 0),
            (-10, -24, 0),
            (10, -24, 0),
        }:
            continue
        trim = {
            j
            for j, (x, y, z) in enumerate(local)
            if abs(x) < 40
            and -100 <= y < 0
            and -70 < z < 10
            and parts[j].color == 47
            and parts[j].part in {"3005", "3024", "54200", "4073"}
        }
        if not trim or any(
            parts[k].part != "6162" for k in nx.node_boundary(graph, trim)
        ):
            continue
        trial = paired_fins(p, center)
        return trial, {"slopes": sorted(row), "trim": sorted(trim)}
    return [], {}


def candidate(workshop, source, dest):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    graph = nx.Graph(json.loads((source / "parts.json").read_text())["joints"])
    graph.add_nodes_from(range(len(parts)))
    panel, detail = consolidate(parts, graph)
    if not detail:
        panel, detail = substitute(
            parts, graph, getattr(workshop, "footprint_matches", {})
        )
    # Locate both edits on the original graph. Retain the panel if the
    # surrounding decoration cannot be changed safely.
    raised, edits = fins(parts, graph)
    remove = set(detail.get("replaced", []))
    if edits:
        trim = set(edits["slopes"] + edits["trim"])
        if trim.isdisjoint(remove):
            omit = trim | remove
            trial = [q for j, q in enumerate(parts) if j not in omit] + panel + raised
            if verify(workshop, dest, trial, {"panel": detail, "fins": edits}):
                return dest
    if detail:
        target = dest.with_name(dest.name + "_only") if edits else dest
        trial = [q for j, q in enumerate(parts) if j not in remove] + panel
        if verify(workshop, target, trial, {"panel": detail}):
            return target


def forked(workshop, source, dest):
    """Replace two isolated stepped columns with splayed slopes on jumpers."""
    from .fit import verify

    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    graph = nx.Graph(json.loads((source / "parts.json").read_text())["joints"])
    for p in parts:
        if p.part != "85984" or not np.allclose(p.matrix, np.eye(3)):
            continue
        center = p.xyz + [20, 72, 0]
        local = np.array([q.xyz - center for q in parts])
        row = {i for i, q in enumerate(parts) if q.section == p.section}
        expected = {
            (part, s * x, -h, 0)
            for s in (-1, 1)
            for part, x, h in [
                ("3005", 10, 24),
                ("3004", 20, 48),
                ("3004", 20, 72),
                ("85984", 20, 72),
            ]
        }
        if len(row) != 8 or {(parts[i].part, *local[i]) for i in row} != expected:
            continue
        trim = {
            i
            for i, (x, y, z) in enumerate(local)
            if abs(x) < 40
            and -100 <= y <= 0
            and -70 < z < 30
            and parts[i].color in (47, 15)
            and parts[i].part in ("3005", "3024", "54200", "4073")
        }
        boundary = nx.node_boundary(graph, row | trim)
        if not boundary or any(parts[i].part != "6162" for i in boundary):
            continue
        trial = [q for i, q in enumerate(parts) if i not in row | trim] + paired_fins(
            p, center
        )
        meta = {"parent": source.name, "cleared": len(trim)}
        for s in (-1, 1):
            for h in (108, 148):
                pt = center + [s * 20, -h, 14]
                adjacent = [
                    q
                    for q in parts
                    if q.matrix[2, 1] > 0.999 and np.linalg.norm(q.xyz - pt) < 24
                ]
                if not adjacent:
                    return
                trial.append(
                    replace(
                        p,
                        part="15068",
                        color=p.color if h == 108 else adjacent[0].color,
                        xyz=pt,
                        matrix=np.array(frame(pitch=90, yaw=180)[1]),
                    )
                )
        if verify(workshop, dest, trial, meta):
            return dest
