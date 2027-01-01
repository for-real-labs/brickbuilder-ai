"""Derive edit handles from the selected assembly's actual connection graph."""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from . import export, parts, physical, section_motion
from .seated_figure import rotation


def branch(graph, parent, child):
    """One-based IDs beyond a single, unambiguous connection."""
    a, b = parent - 1, child - 1
    if not (0 <= a < len(graph) and b in graph[a]):
        raise ValueError("Expected an existing connection from parent to child")
    group = section_motion.cut(graph, b, {(b, a)}, maximum=len(graph) // 2)
    if not group or a in group:
        raise ValueError(
            "Branch loops back to its parent or includes most of the build"
        )
    return {i + 1 for i in group}


def ranges(ids):
    runs = []
    for i in sorted(ids):
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return ",".join(str(a) if a == b else f"{a}..{b}" for a, b in runs)


def root_path(model, graph, ids, boundary):
    """Follow the fixed interface to the nearest usable rectangular mount."""
    if len(boundary) != 1:
        return
    root = next(iter(boundary))
    parents = {root: None}
    queue = [root]
    for i in queue:
        if (
            model[i].part in parts.RECT["plate"]
            and len(parts.profile(model[i].part).studs) >= 4
        ):
            path = []
            while i is not None:
                path.append(i)
                i = parents[i]
            return path[::-1]
        for j in sorted(graph[i]):
            if j in ids and j not in parents:
                parents[j] = i
                queue.append(j)


def plate(width, depth):
    for n in parts.RECT["plate"]:
        if n not in parts.APPROVED:
            continue
        shape = parts.profile(n)
        w, d = (shape.high - shape.low)[[0, 2]]
        if (w, d) == (width, depth):
            return n, 0
        if (w, d) == (depth, width):
            return n, 90


def extension(model, anchor, removed):
    """Double a plate toward the old load. Tie below, fill, then overlap above."""
    frame = model[anchor]
    spec = parts.profile(frame.part)
    size = (spec.high - spec.low).round().astype(int)
    direction = frame.matrix.T @ (
        np.mean([model[i].xyz for i in removed], axis=0) - frame.xyz
    )
    axis = max((0, 2), key=lambda k: abs(direction[k]))
    span = size[axis]
    if span < 40 or size[1] != 8:
        return
    step = 1 if direction[axis] >= 0 else -1
    rows = []
    for length, offset, y in (
        (span * 2, span // 2, 8),
        (span, span, 0),
        (span + 20, span - 10, -8),
        (span * 2, span // 2, -16),
    ):
        shape = size.copy()
        shape[axis] = length
        pair = plate(shape[0], shape[2])
        if not pair:
            return
        n, yaw = pair
        pos = [0, y, 0]
        pos[axis] = step * offset
        piece = replace(
            frame,
            part=n,
            color=parts.match(n, frame.color),
            xyz=frame.xyz + frame.matrix @ pos,
            matrix=frame.matrix @ rotation(yaw, 1).round(),
        )
        rows.append((piece, pos, yaw))
    trial = [p for i, p in enumerate(model) if i not in removed] + [r[0] for r in rows]
    report = physical.analyze(trial, planning=False)[0]
    if report["errors"] or report["weak_links"]:
        return
    calls = " ".join(
        f'studyLocal({anchor + 1},"{p.part}",{p.color},{x},{y},{z},{yaw})'
        for p, (x, y, z), yaw in rows
    )
    top, pos, yaw = rows[-1]
    studs = parts.profile(top.part).studs[:, :3] @ rotation(yaw, 1).round().T + pos
    return (
        f"Optional fitted extension after this cut: {calls}. Recolor to suit. "
        f"Top y=-16, x={sorted(set(map(int, studs[:, 0])))}, z={sorted(set(map(int, studs[:, 2])))}."
    )


def paired_mounts(model, graph):
    """Find assemblies held by parallel joints between the same two rigid groups."""
    from . import articulated

    rigid = [set(adj) for adj in graph]
    edges = []
    for (a, b), fit in articulated.matches(model):
        if (
            fit["kind"] not in {"pin", "ball", "snap", "hinge", "clip"}
            or b not in rigid[a]
        ):
            continue
        rigid[a].remove(b)
        rigid[b].discard(a)
        edges.append((a, b))
    owner = {i: k for k, group in enumerate(physical.components(rigid)) for i in group}
    pairs = defaultdict(list)
    for a, b in edges:
        if owner[a] == owner[b]:
            continue
        if owner[a] > owner[b]:
            a, b = b, a
        pairs[owner[a], owner[b]].append((a, b))
    options = defaultdict(list)
    for links in pairs.values():
        if len(links) < 2:
            continue
        for edges_at_cut in (links, [(b, a) for a, b in links]):
            a, b = edges_at_cut[0]
            tip = section_motion.cut(
                graph, b, {(j, i) for i, j in edges_at_cut}, maximum=len(graph) // 2
            )
            if (
                len(tip) < 2
                or a in tip
                or any(model[i].section != model[b].section for i in tip)
            ):
                continue
            labels = ranges(i + 1 for i, _ in edges_at_cut)
            ids = ranges(i + 1 for i in tip)
            options[model[b].section].append(
                f"Parallel bearings at {labels}: to detach the whole projection, "
                f"keep the bearings and remove {ids} using studyRemove loops."
            )
    return options


def describe(model, graph):
    paired = paired_mounts(model, graph)
    groups = defaultdict(set)
    for i, p in enumerate(model):
        groups[p.section].add(i)
    lines = []
    attempts = 0
    for label, ids in sorted(groups.items(), key=lambda item: len(item[1])):
        boundary = {i for i in ids if any(j not in ids for j in graph[i])}
        external = sorted(
            {model[j].section for i in boundary for j in graph[i] if j not in ids}
        )
        lines.append(
            f"{label!r} joins {external}. Interfaces to protect: {ranges(i + 1 for i in boundary)}"
        )
        lines.extend(paired[label][:6])
        path = root_path(model, graph, ids, boundary)
        if path and len(path) < len(ids) and attempts < 3:
            attempts += 1
            removed = ids.difference(path)
            anchor = path[-1]
            frame = model[anchor]
            axis = frame.matrix.T @ (
                np.mean([model[i].xyz for i in removed], axis=0) - frame.xyz
            )
            lines.append(
                f"To rebuild just the outer shape of {label!r}, plan adapt, keep "
                f"{ranges(i + 1 for i in path)}, remove ONLY {ranges(i + 1 for i in removed)}. "
                f"Use studyLocal({anchor + 1},...) for all additions. Old load center in this frame "
                f"{axis.round().astype(int).tolist()}, local down in world {frame.matrix[:, 1].round(2).tolist()}."
            )
            try:
                fit = extension(model, anchor, removed)
            except ValueError:
                # Optional stock and clearance probes can fail on a valid donor.
                fit = None
            if fit:
                lines.append(fit)
        by_part = defaultdict(list)
        for i in sorted(ids):
            by_part[model[i].part].append(i)
        for n, indices in sorted(by_part.items(), key=lambda item: len(item[1])):
            title = export.title(n)[:46]
            lines.append(f"{n} {title}: {ranges(i + 1 for i in indices)}")
        # A compact branch map gives the model exact removable tips and the
        # connection to preserve. Multi-path mounts cannot be pruned this way.
        cuts = []
        for i in sorted(ids):
            if len(graph[i]) > 8:
                continue
            for j in graph[i]:
                if j not in ids or len(graph[j]) > 6:
                    continue
                limit = min(40, len(ids) // 2)
                if limit < 2:
                    continue
                tip = section_motion.cut(graph, j, {(j, i)}, maximum=limit)
                if len(tip) >= 2 and i not in tip and ids.issuperset(tip):
                    cuts.append((len(tip), i, j, tip))
        for _, i, j, tip in sorted(cuts, reverse=True)[:12]:
            lines.append(
                f"studyPrune({i + 1},{j + 1}) removes {ranges(k + 1 for k in tip)}"
            )
    return "\n".join(lines)[:18000]
