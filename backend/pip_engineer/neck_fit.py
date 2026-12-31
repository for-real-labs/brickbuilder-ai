"""Pitch a turned head at its single mounting point, preserving attached details."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .fanfit import hits, make_pose
from .fit import turn, verify
from .frames import frame, swivel_geometry
from .infill import bounds
from .layout import seats
from .surfaces import crossings
from .twin_tips import TEETH
from .workshop import instances


def shoulders(parts):
    """Curve the bare shoulders adjacent to the 6 by 10 molded shell."""
    shells = [
        v
        for v in parts
        if v.part == "45705"
        and np.allclose(v.matrix, ((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    ]
    if len(shells) != 1:
        return []
    base = shells[0]
    stock = seats(parts)

    def block(pid, x, z, h, a=0):
        offset = [x * 20, (6 - h) * 8, (z - 8.5) * 20]
        return replace(
            base,
            part=pid,
            xyz=base.xyz + base.matrix @ offset,
            matrix=base.matrix @ frame(yaw=a)[1],
        )

    trial = []
    for d in (1, -1):
        if not all(
            tuple(block("3024", d * x, 10, 0).xyz) in stock for x in (0.5, 1.5, 2.5)
        ):
            return []
        for h in range(1, 5):
            trial.append(block("3623", d * 1.5, 10, h))
        trial.append(block("11477", d * 2, 10, 4, 90 * d))
        trial.append(block("3070b", d * 0.5, 10, 5))
    if hits(make_pose(trial), parts, *bounds(parts)):
        return []
    for d in (1, -1):
        for z in (8.5, 6.5, 4.5, 2.5, 0.5):
            for x in (3.5, 4.5):
                site = [block("3024", x * d, z + dz, 0) for dz in (-0.5, 0.5)]
                if not all(tuple(q.xyz) in stock for q in site):
                    continue
                for h in range(4, 0, -1):
                    piece = [
                        block("3023", x * d, z, j, 90) for j in range(1, h + 1)
                    ] + [block("11477", x * d, z, h, 0)]
                    if not hits(
                        make_pose(piece), parts + trial, *bounds(parts + trial)
                    ):
                        trial += piece
                        break
    return trial


def pitch(parts, pairs):
    tips = [i for i, p in enumerate(parts) if p.part in TEETH]
    if len(tips) != 2:
        return
    tips.sort(key=lambda i: parts[i].xyz[1])
    graph = nx.Graph(pairs)
    if len(graph) != len(parts) or not nx.is_connected(graph):
        return
    direction = int(np.sign(-parts[tips[0]].matrix[0, 2]))
    if direction == 0:
        return
    for pivot, post in enumerate(parts):
        if post.part != "3941" or post.matrix[1, 1] < 0.999 or graph.degree(pivot) != 2:
            continue
        stems = [
            i
            for i in graph[pivot]
            if parts[i].part == "85861" and parts[i].matrix[1, 1] > 0.999
        ]
        if len(stems) != 1:
            continue
        stem = stems[0]
        separated = graph.copy()
        separated.remove_node(stem)
        head = nx.node_connected_component(separated, tips[0])
        if tips[1] not in head or pivot in head or not 12 <= len(head) <= 300:
            continue
        # Pivot each jaw with all its descendants, including held objects.
        moved = parts.copy()
        for idx, desired in zip(tips, (11, -1), strict=True):
            mounts = [a for a in graph[idx] if parts[a].part == "85861"]
            if len(mounts) != 1:
                return
            anchor = mounts[0]
            cut = graph.copy()
            cut.remove_edge(idx, anchor)
            jaw = nx.node_connected_component(cut, idx)
            if not jaw <= head or anchor in jaw or len(jaw) > 24:
                return
            elevation = round(
                np.degrees(np.arcsin(np.clip(parts[idx].matrix[1, 2], -1, 1)))
            )
            if not 0 <= elevation <= 60:
                return
            moved = turn(moved, anchor, jaw, direction * (elevation - desired))
        # Keep the hinge clear of the lid by using its outermost front stud.
        seat = post.xyz + [30 * direction, 24, -10]
        if not any(
            p.part == "3020" and np.allclose(p.xyz, post.xyz + [0, 24, 0])
            for p in parts
        ):
            return
        fixed = [
            q
            for i, q in enumerate(parts)
            if i not in head
            and i not in (stem, pivot)
            and not (q.section == "collar" and np.linalg.norm(q.xyz - post.xyz) < 80)
        ]
        joint = [
            replace(parts[stem], part=pid, xyz=seat + pos, matrix=np.array(axes))
            for pid, (pos, axes) in swivel_geometry(-20 * direction, 1, 1)
        ]
        rot = joint[-1].matrix
        head_parts = [
            replace(
                q,
                xyz=joint[-1].xyz + rot @ (q.xyz - parts[stem].xyz),
                matrix=rot @ q.matrix,
            )
            for i, q in enumerate(moved)
            if i in head
        ]
        moving = joint + head_parts
        if not hits(make_pose(moving), fixed, *bounds(fixed)) and not next(
            crossings(moving), None
        ):
            return fixed + moving


def candidate(workshop, source, dest):
    stock = getattr(workshop, "allowed_ids", None) or set()
    if not {"87087", "85861", "3941"} <= stock or not (source / "parts.json").is_file():
        return
    info = json.loads((source / "parts.json").read_text())
    if not info["counts"].get("3941") or not any(
        info["counts"].get(pid, 0) >= 2 for pid in TEETH
    ):
        return
    run = workshop.runner.run((source / "build.py").read_text())
    if run.error or not run.build:
        return
    parts = instances(run.build)
    tilted = pitch(parts, info["joints"])
    if not tilted:
        return
    cover = shoulders(tilted)
    if any(p.part not in stock for p in cover):
        cover = []
    if verify(
        workshop,
        dest,
        tilted + cover,
        {"shoulder_parts": len(cover), "pitch_degrees": 20},
    ):
        return dest
