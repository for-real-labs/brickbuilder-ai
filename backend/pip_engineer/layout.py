"""Fit rigid groups in photo space while preserving actual attachment grids."""

import json
from dataclasses import replace
from time import monotonic

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import projection, render

from .fanfit import hits, make_pose, neighbors
from .fit import reference, turn, verify
from .infill import VIEW, bounds
from .outline import SIZE as MASK_SIZE
from .outline import mask
from .remount import SIZE, pack, translate
from .workshop import instances


def column(parts, graph, anchor, branch):
    """Trace the round post back to its supporting plate. Reject shared risers."""
    moving = set(branch)
    j = anchor
    while parts[j].part in ("4073", "85861"):
        if j in moving or graph.degree(j) != 2 or parts[j].matrix[2, 1] < 0.999:
            return
        moving.add(j)
        parents = set(graph[j]) - moving
        if len(parents) != 1:
            return
        j = parents.pop()
    if parts[j].matrix[2, 1] < 0.999 or set(nx.node_boundary(graph, moving)) != {j}:
        return
    origin = parts[anchor].xyz + [0, 0, 8 * (len(moving) - len(branch))]
    if abs(origin[2] - parts[j].xyz[2]) > 0.01:
        return
    return sorted(moving), origin


def seats(parts):
    return {
        tuple(np.round(p.xyz + p.matrix @ stud[:3], 3))
        for p in parts
        if p.matrix[2, 1] > 0.999
        for stud in geometry(p.part).studs
        if (p.matrix @ stud[3:])[2] < -0.999
    }


def projected_target(photo, box):
    """Register a uniform photo scale against the fixed height of the assembly."""
    target = reference(photo, SIZE)
    if not target or not box:
        return
    _, top, _, bottom = target.getbbox()
    # Let moving parts extend a little past the fixed envelope.
    scale = np.clip((box[3] - box[1]) / (bottom - top) + 0.01, 0.88, 1.0)
    width = round(SIZE * scale)
    target = reference(photo, width)
    delta = round((width - SIZE) / 2)
    return pack(target.crop((delta, delta, delta + SIZE, delta + SIZE)))


def fit_branches(parts, pairs, photo, deadline):
    graph = nx.Graph(pairs)
    groups, edges = neighbors(parts, pairs)
    clusters = []
    mounts = {}
    for cluster in nx.connected_components(nx.Graph(edges)):
        if len(cluster) < 3:
            continue
        order = sorted(cluster, key=lambda a: (parts[a].xyz[1], a))
        entries = {a: column(parts, graph, a, groups[a]) for a in order}
        if all(entries.values()):
            clusters.extend(order)
            mounts.update(entries)
    if not mounts:
        return parts, {}
    moving = set().union(*(ids for ids, _ in mounts.values()))
    fixed = [p for i, p in enumerate(parts) if i not in moving]
    if not fixed:
        return parts, {}
    camera, scale, *_ = projection(parts, VIEW, SIZE)

    def view(items):
        return render(items, VIEW, SIZE, aa=1, bg=None, framing=parts, threads=1)

    background = view(fixed)
    goal = projected_target(photo, background.getbbox())
    if not goal:
        return parts, {}
    permanent = pack(background)
    kept = {a: [parts[i] for i in ids] for a, (ids, _) in mounts.items()}
    images = {a: pack(view(ps)) for a, ps in kept.items()}
    studs = seats(fixed)
    result = list(parts)
    changes = {}
    for a in clusters:
        if monotonic() >= deadline:
            break
        canvas = permanent
        others = list(fixed)
        for b, items in kept.items():
            if a != b:
                canvas |= images[b]
                others.extend(items)
        missing = goal & ~canvas

        def value(bits, missing=missing, canvas=canvas):
            return (
                (bits & missing).bit_count()
                - 1.45 * (bits & ~goal & ~canvas).bit_count()
                - 0.05 * (bits & canvas).bit_count()
            )

        ids, origin = mounts[a]
        sign = int(np.sign(parts[groups[a][0]].matrix[0, 0]))
        if not sign:
            continue
        offsets = []
        for dx in range(-2, 2):
            for dy in range(-2, 4):
                shift = np.array([20 * dx * sign, 20 * dy, 0])
                if tuple((origin + shift).round(3)) in studs:
                    pixels = camera @ shift * scale
                    offsets.append(
                        (shift, round(pixels[0]), round(pixels[1]), abs(dx) + abs(dy))
                    )
        baseline = value(images[a])
        options = []
        for angle in range(-24, 25, 3):
            trial = turn(parts, a, groups[a], angle * sign)
            items = [trial[i] for i in ids]
            bits = pack(view(items))
            for shift, x, y, distance in offsets:
                score = (
                    value(translate(bits, x, y)) - 0.13 * abs(angle) - 0.7 * distance
                )
                if score > baseline + 2:
                    options.append((score, items, shift, angle * sign))
        lo, hi = bounds(others)
        for _, items, shift, angle in sorted(options, key=lambda row: -row[0])[:65]:
            moved = [replace(p, xyz=p.xyz + shift) for p in items]
            if hits(make_pose(moved), others, lo, hi):
                continue
            kept[a] = moved
            images[a] = pack(view(moved))
            for i, p in zip(ids, moved, strict=True):
                result[i] = p
            changes[str(a)] = {"angle": angle, "shift": shift.tolist()}
            break
    return result, changes


def islands(parts, pairs):
    """Separate tall single-post branches and decks supported by hinge pairs."""
    graph = nx.Graph(pairs)
    cut = graph.copy()
    for i, j in graph.edges:
        for a, b in ((i, j), (j, i)):
            p, q = parts[a], parts[b]
            if p.part not in ("3062b", "3937") or q.part in ("3062b", "3938", "3937"):
                continue
            if (
                p.matrix[1, 1] > 0.999
                and q.matrix[1, 1] > 0.999
                and abs(q.xyz[1] - p.xyz[1] - 24) < 0.01
                and len(geometry(q.part).studs) >= 6
            ):
                cut.remove_edge(i, j)
                break
    for group in nx.connected_components(cut):
        if not 12 <= len(group) <= min(180, len(parts) // 3):
            continue
        links = list(nx.edge_boundary(graph, group))
        if not links or len({b for _, b in links}) != 1:
            continue
        feet = [parts[a] for a, _ in links]
        if sorted(p.part for p in feet) not in (["3062b"], ["3937", "3937"]):
            continue
        if any(p.matrix[1, 1] < 0.999 for p in feet):
            continue
        yield group, feet, parts[links[0][1]]


def fit_islands(parts, pairs, score, deadline):
    graph = nx.Graph(pairs)
    current = score(parts)
    trial = list(parts)
    changes = []
    omit = set()
    for group, feet, base in sorted(islands(parts, pairs), key=lambda row: len(row[0])):
        stud_grid = {
            tuple((base.xyz + base.matrix @ stud[:3]).round(3))
            for stud in geometry(base.part).studs
        }
        sockets = [
            p.xyz + p.matrix @ [x, 24, 0]
            for p in feet
            for x in ((-10, 10) if p.part == "3937" else (0,))
        ]
        if any(tuple(pt.round(3)) not in stud_grid for pt in sockets):
            continue
        best = None
        for x, z in (
            (-2, 1),
            (-2, 0),
            (2, 1),
            (2, 0),
            (-1, 0),
            (1, 0),
            (-1, 1),
            (1, 1),
            (0, 1),
            (0, -1),
        ):
            if monotonic() >= deadline:
                break
            delta = np.array([20 * x, 0, 20 * z])
            if any(tuple((pt + delta).round(3)) not in stud_grid for pt in sockets):
                continue
            trim = {
                i
                for i, p in enumerate(trial)
                if p.part == "3070b"
                and i in graph
                and i not in group
                and graph.degree(i) == 1
                and any(np.allclose(p.xyz, pt + delta - [0, 8, 0]) for pt in sockets)
            }
            # Identical cylinders have coincident faces, invisible to a transverse mesh test.
            if any(
                i not in group
                and i not in omit
                and p.part == "3062b"
                and any(
                    np.linalg.norm(p.xyz + [0, 24, 0] - pt - delta) < 0.01
                    for pt in sockets
                )
                for i, p in enumerate(trial)
            ):
                continue
            skip = group | omit | trim
            fixed = [p for i, p in enumerate(trial) if i not in skip]
            moved = [replace(trial[i], xyz=trial[i].xyz + delta) for i in sorted(group)]
            value = score(fixed + moved)
            if value <= current + 0.002 or hits(
                make_pose(moved), fixed, *bounds(fixed)
            ):
                continue
            best = delta, trim
            current = value
        if best:
            delta, trim = best
            for i in group:
                trial[i] = replace(trial[i], xyz=trial[i].xyz + delta)
            omit.update(trim)
            changes.append(
                {"group": min(group), "shift": delta.tolist(), "tiles": sorted(trim)}
            )
    return [p for i, p in enumerate(trial) if i not in omit], changes


def merge_caps(original, posed, pairs):
    """Reuse a decorative round plate when a relocated pivot lands on that seat."""
    graph = nx.Graph(pairs)

    def key(p):
        return tuple(np.round(np.r_[p.xyz, p.matrix[:, 1]], 3))

    occupied = {
        key(q)
        for p, q in zip(original, posed, strict=True)
        if q.part == "4073" and not np.allclose(p.xyz, q.xyz)
    }
    omit = {
        i
        for i, q in enumerate(posed)
        if q.part == "4073"
        and i in graph
        and graph.degree(i) == 1
        and key(q) in occupied
        and np.allclose(original[i].xyz, q.xyz)
    }
    if not omit:
        return posed, pairs, []
    order = {i: n for n, i in enumerate(i for i in range(len(posed)) if i not in omit)}
    return (
        [posed[i] for i in order],
        [(order[i], order[j]) for i, j in pairs if i in order and j in order],
        sorted(omit),
    )


def candidate(workshop, source, dest, photo):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    with Image.open(photo) as image:
        target = mask(ImageOps.exif_transpose(image))
    if target is None:
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]

    def score(items):
        shape = mask(render(items, VIEW, 2 * MASK_SIZE, bg=None, aa=1))
        return (
            float((shape & target).sum() / (shape | target).sum())
            if shape is not None
            else 0.0
        )

    deadline = monotonic() + 20
    baseline = score(parts)
    posed, angles = fit_branches(parts, pairs, photo, deadline)
    if not angles or score(posed) < baseline:
        posed, angles = parts, {}
    posed, pairs, reused = merge_caps(parts, posed, pairs)
    trial, shifts = fit_islands(posed, pairs, score, deadline)
    if not angles and not shifts:
        return
    after = score(trial)
    metadata = {
        "source": source.name,
        "before": baseline,
        "after": after,
        "branches": angles,
        "seats": shifts,
        "merged_caps": reused,
    }
    if after > baseline + 0.005 and verify(workshop, dest, trial, metadata):
        return dest
