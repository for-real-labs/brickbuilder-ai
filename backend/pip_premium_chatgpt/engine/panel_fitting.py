"""Find complete panels on rigid side studs, regardless of how they were drawn."""

from dataclasses import replace

import numpy as np

from . import parts, physical
from .ldraw import Instance


def panels(model, graph):
    """Cut across the stud interface, never across a section title or color."""
    lateral = {
        i
        for i, p in enumerate(model)
        if physical.axial(p.matrix)
        and p.matrix[1, 1] == 0
        and p.part not in parts.ROLLING
    }
    while lateral:
        i = min(lateral)
        group = {i}
        todo = [i]
        for j in todo:
            for k in graph[j]:
                if k in lateral and k not in group:
                    group.add(k)
                    todo.append(k)
        lateral -= group
        if not 2 <= len(group) <= 160 or any(
            model[k].part in {"14418", "3679", "3680"} for k in group
        ):
            continue
        contacts = {(j, k) for j in group for k in graph[j] if k not in group}
        if not contacts or not all(model[k].part in parts.SIDE for _, k in contacts):
            continue
        start = min(j for j, _ in contacts)
        frame = model[start].matrix
        normal = -frame[:, 1]
        if any(not np.array_equal(-model[j].matrix[:, 1], normal) for j, _ in contacts):
            continue
        pins = {
            physical.joint(p.xyz + p.matrix @ s[:3])
            for _, k in contacts
            for p in [model[k]]
            for s in parts.profile(p.part).studs
            if np.array_equal(p.matrix @ s[3:], normal)
        }
        holes = {
            physical.joint(p.xyz + p.matrix @ s)
            for j, _ in contacts
            for p in [model[j]]
            for s in parts.profile(p.part).sockets
        }
        shared = pins & holes
        if len(shared) < 2:
            continue
        # The receiving plate can be narrower than the turntable. Require two
        # actual contacts on each face. Resolve possible overhang by full replay.
        centers = {
            tuple(pt + frame @ [x, 0, z])
            for pt in shared
            for x in (-10, 10)
            for z in (-10, 10)
        }
        seats = parts.profile("3680").sockets - [0, 8, 0]
        for center in sorted(
            centers, key=lambda c: (np.linalg.norm(c - np.mean(sorted(shared), 0)), c)
        ):
            footprint = {tuple(center + frame @ v) for v in seats}
            if len(footprint & shared) >= 2:
                yield start, group, center


def install(model, args, graph):
    name, _, index, *coords = args
    for start, moving, center in panels(model, graph):
        if start != index or tuple(coords) != center or model[start].section != name:
            continue
        frame = model[start].matrix
        delta = -8 * frame[:, 1]
        anchor = center + delta
        label = "Mount / " + name
        stack = [
            Instance(n, parts.match(n, 71), anchor, frame, label)
            for n in ("3680", "3679")
        ]
        trial = [
            replace(p, xyz=p.xyz + delta) if i in moving else p
            for i, p in enumerate(model)
        ]
        return trial + stack, moving | {len(model) + 1}
    raise ValueError("Missing lateral interface")
