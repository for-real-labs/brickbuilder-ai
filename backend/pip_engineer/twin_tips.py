"""Fit two tooth plates on a common rotating panel from its observed stud grid."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np
from PIL import Image, ImageChops, ImageOps

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import render

from .fanfit import hits, make_pose
from .fit import pivot_groups, verify
from .frames import frame
from .infill import VIEW, bounds
from .layout import column
from .outline import mask
from .stem_seats import layouts
from .wedge_fit import sweep
from .workshop import instances

TEETH = {"61406", "61406p05"}
PLATES = {"3023", "3024", "3623", "3710", "3666"}


def assemblies(parts, pairs):
    graph = nx.Graph(pairs)
    pivots = list(pivot_groups(parts, pairs, minimum=1))
    for pivot, group in pivots:
        if len(group) < 12:
            continue
        teeth = [
            (a, next(iter(g)))
            for a, g in pivots
            if a in group and len(g) == 1 and parts[next(iter(g))].part in TEETH
        ]
        if len(teeth) != 2:
            continue
        support = column(parts, graph, pivot, group)
        if not support:
            continue
        indices, foot = support
        if len(indices) - len(group) < 4:
            continue
        teeth.sort(key=lambda pair: parts[pair[0]].xyz[1])
        upper, lower = [parts[i].xyz for i, _ in teeth]
        across = (upper - lower) / 40
        if (
            not np.isclose(np.linalg.norm(across), 1, atol=0.001)
            or across[1] > -0.6
            or abs(across[2]) > 0.001
        ):
            continue
        normal = np.array([0, 0, 1])
        axes = np.column_stack((np.cross(normal, across), normal, across))
        if any(-parts[j].matrix[:, 2] @ axes[:, 0] < 0.9 for _, j in teeth):
            continue
        center = (upper + lower) / 2
        # A narrow insert on its own riser between the two tooth mounts.
        insert = None
        for a, g in pivots:
            if a not in group or np.linalg.norm((parts[a].xyz - center)[:2]) > 0.02:
                continue
            anchor = column(parts, graph, a, g)
            if (
                anchor
                and 1 <= len(g) <= 4
                and sum(parts[i].part == "3710" for i in g) == 1
                and len({parts[i].color for i in g}) == 1
                and all(
                    parts[i].part
                    in {"3710", "54200", "3070b", "11477", "3069b", "85984"}
                    for i in g
                )
            ):
                insert = (
                    anchor[0],
                    anchor[1],
                    parts[next(i for i in g if parts[i].part == "3710")],
                )
        if insert is None:
            continue
        yield pivot, group, indices, foot, axes, teeth, insert


def rim(workshop, row):
    """Extend a flat two-layer panel with a narrower course and handed corner slopes."""
    backing = [q for q in row if q.part in PLATES and round(q.xyz[1]) in (-8, -16)]
    if not backing or len({q.color for q in backing}) != 1:
        return
    cells = set()

    for q in backing:
        if abs(q.xyz[1] + 16) > 0.01:
            continue
        for stud in geometry(q.part).studs:
            x, _, z = (q.xyz + q.matrix @ stud[:3]) / 20
            cells.add((round(x), round(z)))
    if not cells:
        return
    top = max(z for x, z in cells)
    xs = sorted(x for x, z in cells if z == top)
    if len(xs) not in (6, 8) or xs[-1] - xs[0] != len(xs) - 1:
        return
    remove = {id(q) for q in backing}
    edge = [
        q
        for q in row
        if q.part in {"15068", "50950", "54200", "11477"}
        and q.xyz[2] > 20 * (top - 1) + 0.01
    ]
    if not edge or any(q.color != backing[0].color for q in edge):
        return
    remove.update(id(q) for q in edge)
    # Fill the row below the new corner, keeping the original side facing.
    color = backing[0].color
    cells.update((x, top + 1) for x in xs[1:-1])
    script = f"sheet({sorted(cells)},{color},0,layers=2,short=True,vertical=True)"
    result = workshop.runner.run(script)
    if result.error or not result.build:
        return
    out = [replace(q, section=backing[0].section) for q in instances(result.build)]
    out.extend(q for q in row if id(q) not in remove)

    def add(pid, x, z, yaw):
        pos, mat = frame(x, 2, z, yaw)
        out.append(replace(edge[0], part=pid, xyz=np.array(pos), matrix=np.array(mat)))

    left, right = xs[0], xs[-1]
    for z, inset in [(top, 0), (top + 1, 1)]:
        # The stud socket under the high end is recessed one plate above the tip.
        for x in (left + inset + 1, right - inset - 1):
            pos, mat = frame(x, 3, z)
            out.append(
                replace(edge[0], part="3024", xyz=np.array(pos), matrix=np.array(mat))
            )
        add("29119", left + inset + 0.5, z, 90)
        add("29120", right - inset - 0.5, z, -90)
    for z, inset in [(top, 0), (top + 1, 1)]:
        for x in range(left + inset + 2, right - inset - 1, 2):
            add("11477", x + 0.5, z, 90)
    add("11477", left + 0.5, top - 1, -90)
    return out


def profiles(workshop, parts, assembly):
    pivot, group, _, _, axes, teeth, (insert, foot, bar) = assembly
    origin = parts[pivot].xyz
    skip = set(insert) | {j for _, j in teeth}
    row = [
        replace(
            parts[i],
            xyz=axes.T @ (parts[i].xyz - origin),
            matrix=axes.T @ parts[i].matrix,
        )
        for i in sorted(group - skip)
    ]
    shaped = rim(workshop, row)
    if shaped is None:
        return

    def at(q, pid, xyz, yaw=0):
        return replace(q, part=pid, xyz=xyz, matrix=np.array(frame(yaw=yaw)[1]))

    root = axes.T @ (foot - origin)
    shaped.append(at(bar, "3666", root + [50, -8, 0]))
    for offset, yaw in [(50, 90), (90, -90)]:
        shaped.append(at(bar, "11477", root + [offset, -8, 0], yaw))
    for lane in [-10, 10]:
        local = list(shaped)
        for anchor, j in teeth:
            pos = axes.T @ (parts[anchor].xyz - origin)
            local.append(at(parts[j], parts[j].part, pos + [0, -8, lane], -90))
        if all(q.part in workshop.allowed_ids for q in local):
            yield (
                lane,
                [
                    replace(q, xyz=origin + axes @ q.xyz, matrix=axes @ q.matrix)
                    for q in local
                ],
            )


def search(workshop, parts, pairs, photo):
    assembly = next(assemblies(parts, pairs), None)
    if not assembly or "3020" not in workshop.allowed_ids:
        return
    pivot, group, indices, foot, axes, _, _ = assembly
    variants = list(profiles(workshop, parts, assembly))
    if not variants:
        return
    removed = {id(parts[i]) for i in indices}
    post = [parts[i] for i in indices if i not in group]
    if any(q.part != "85861" for q in post):
        return
    post.sort(key=lambda q: -q.xyz[2])
    target = mask(photo)
    current = np.degrees(np.arctan2(-axes[1, 0], axes[0, 0]))
    options = []

    def view(items):
        return render(items, VIEW, 384, framing=parts, bg=None, aa=1, threads=1)

    for scene, moves in layouts(parts, pairs, photo):
        fixed = [q for q in scene if id(q) not in removed]
        lo, hi = bounds(fixed)
        base = view(fixed)
        for up in [1, 2]:
            for right in [0, 1]:
                delta = np.array([20 * right, -20 * up, 0])
                support = [
                    replace(
                        post[0],
                        part="3020",
                        xyz=foot + [dx, -10, z],
                        matrix=np.array(frame(pitch=90, yaw=90)[1]),
                    )
                    for dx, z in [(-10, -8), (10, -16)]
                ]
                support.extend(replace(q, xyz=q.xyz + delta) for q in post[2:])
                if hits(make_pose(support), fixed, lo, hi):
                    continue
                back = ImageChops.lighter(base, view(support))
                for lane, profile in variants:
                    for angle in range(-12, 13, 2):
                        moved = [
                            replace(q, xyz=q.xyz + delta)
                            for q in sweep(profile, parts[pivot].xyz, angle)
                        ]
                        im = view(moved)
                        data = mask(ImageChops.lighter(back, im))
                        if data is None:
                            continue
                        value = float((data & target).sum() / (data | target).sum())
                        options.append(
                            (
                                value,
                                fixed,
                                lo,
                                hi,
                                support,
                                moved,
                                {
                                    "angle": round(current - angle, 2),
                                    "offset": delta.tolist(),
                                    "lane": lane,
                                    "stems": moves,
                                },
                            )
                        )
    for _, fixed, lo, hi, support, moved, params in sorted(
        options, key=lambda x: -x[0]
    ):
        if hits(make_pose(moved), fixed, lo, hi):
            continue
        yield fixed + support + moved, params


def candidate(workshop, source, dest, photo):
    info = json.loads((source / "parts.json").read_text())
    if sum(info["counts"].get(pid, 0) for pid in TEETH) < 2:
        return
    with Image.open(photo) as image:
        ref = ImageOps.exif_transpose(image).convert("RGBA")
    if mask(ref) is None:
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    trial = next(search(workshop, instances(result.build), info["joints"], ref), None)
    if trial and verify(workshop, dest, *trial):
        return dest
