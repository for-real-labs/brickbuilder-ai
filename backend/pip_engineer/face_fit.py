"""Move surface details past a projecting pair and pack a rounded core behind them."""

import itertools
import json
from dataclasses import replace

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import render

from .fit import pivot_groups, verify
from .frames import frame
from .layout import column
from .outline import mask
from .surfaces import crossings
from .twin_tips import PLATES, TEETH
from .workshop import instances


def supports(parts, pairs):
    graph = nx.Graph(pairs)
    pivots = list(pivot_groups(parts, pairs))
    for anchor, group in pivots:
        if sum(parts[i].part in TEETH for i in group) != 2 or not any(
            parts[i].part == "90370" for i in group
        ):
            continue
        mount = column(parts, graph, anchor, group)
        if not mount:
            continue
        removed, _ = mount
        if len(removed) != len(group) + 3:
            continue
        foot = next(iter(nx.node_boundary(graph, removed)))
        if parts[foot].part != "3020" or abs(parts[foot].matrix[1, 0]) < 0.999:
            continue
        for pivot, face in pivots:
            if (
                pivot in group
                and len(group - face) == 3
                and {parts[i].part for i in group - face} == {"87087", "85861"}
            ):
                yield anchor, removed, foot, pivot, face, group - face


def expand(workshop, parts, pivot, face):
    mount = parts[pivot]

    def local(point):
        return np.round((point - mount.xyz) @ mount.matrix, 3)

    tips = [local(parts[i].xyz) for i in face if parts[i].part in TEETH]
    if len(tips) != 2:
        return
    edge = min(q[0] for q in tips)
    base = []
    studs = set()
    projections = []
    skin = []
    for i in sorted(face):
        q = parts[i]
        x, y, _z = local(q.xyz)
        if q.part in PLATES and y in (-8, -16):
            base.append(q)
            if y == -16:
                for stud in geometry(q.part).studs:
                    a, b, c = local(q.xyz + q.matrix @ stud[:3])
                    if b == -16:
                        studs.add((round(a / 20), round(c / 20)))
        elif q.part in TEETH or (x >= edge and y < -16) or q.part == "85861":
            projections.append(q)
        else:
            skin.append(q)
    if not base or not studs or not any(q.part == "90370" for q in skin):
        return
    xs, zs = zip(*studs, strict=True)
    width, depth = max(xs) - min(xs) + 1, max(zs) - min(zs) + 1
    if not 4 <= width <= 8 or not 4 <= depth <= 8:
        return
    offset_x = min(xs) + width // 2
    offset_z = min(zs) + depth // 2
    if any(abs(x - max(xs) * 20) > 0.01 for x, _, _ in tips):
        return
    # Keep the toothed plates independently insertable. Bridging their studs
    # with the skin can prevent a connected assembly order.
    height = round(-min(t[1] for t in tips) / 8)
    if not 3 <= height <= 9:
        return
    wells = [
        (max(xs) - offset_x, z - offset_z, 0, height)
        for z in range(min(zs), max(zs) + 1)
    ]
    program = f"""module("rounded_core")
loft([({width},{depth},{height})],{base[0].color},2,f=frame({offset_x},0,{offset_z}),recesses={wells},bricks=True,backed=True)"""
    outcome = workshop.runner.run(program)
    if outcome.error or not outcome.build:
        return
    core = instances(outcome.build)
    if any(q.part not in workshop.allowed_ids for q in core):
        return
    core = [
        replace(q, xyz=mount.xyz + mount.matrix @ q.xyz, matrix=mount.matrix @ q.matrix)
        for q in core
    ]
    skin = [replace(q, xyz=q.xyz - height * 8 * mount.matrix[:, 1]) for q in skin]
    return base + projections + core + skin, len(core)


def proposals(parts, support, expanded):
    anchor, removed, foot, _, _, neck = support
    plate = parts[foot]
    axle = parts[anchor]
    sign = 1 if parts[support[3]].matrix[0, 0] > 0 else -1
    stationary = [q for i, q in enumerate(parts) if i not in removed]
    # A pair of overlapping 2x4 plates moves the pivot by whole studs
    # without lengthening the joint toward the viewer.
    for dx, dy in ((1, 2), (2, 2), (2, 1)):
        pads = [
            replace(plate, xyz=plate.xyz + [20 * j * sign, -20, -8 * j]) for j in (1, 2)
        ]
        post = replace(axle, xyz=axle.xyz + [20 * dx * sign, -20 * dy, 0])
        for angle in (16, 10, 6, 22):
            rotation = np.array(frame(roll=angle * sign)[1])
            branch = [parts[i] for i in sorted(neck)] + expanded
            moved = [
                replace(
                    q,
                    xyz=post.xyz + rotation @ (q.xyz - axle.xyz),
                    matrix=rotation @ q.matrix,
                )
                for q in branch
            ]
            yield (
                stationary + pads + [post] + moved,
                {"turn": angle * sign, "offset": [dx * sign, dy]},
            )


def candidate(workshop, source, dest, photo):
    if not {"90370", "3001", "3004", "3020"} <= (
        getattr(workshop, "allowed_ids", None) or set()
    ):
        return
    with Image.open(photo) as im:
        target = mask(ImageOps.exif_transpose(im))
    if target is None:
        return
    info = json.loads((source / "parts.json").read_text())
    if not info["counts"].get("90370") or not any(
        info["counts"].get(pid, 0) >= 2 for pid in TEETH
    ):
        return
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(path.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    for support in supports(parts, info["joints"]):
        expanded = expand(workshop, parts, support[3], support[4])
        if not expanded:
            continue
        group, count = expanded
        ranked = []
        for trial, details in proposals(parts, support, group):
            silhouette = mask(render(trial, (180, 12), size=512, aa=1, bg=None))
            if silhouette is None:
                continue
            score = float((target & silhouette).sum() / (target | silhouette).sum())
            ranked.append((score, trial, dict(details, core_parts=count)))
        for _, trial, details in sorted(ranked, key=lambda r: r[0], reverse=True)[:3]:
            if next(crossings(trial), None) is not None:
                continue
            if verify(workshop, dest, trial, details):
                return dest
            break
        return


def trim_turntable(parts):
    """Reduce a protruding rectangular chin under a yawed head and round its crown."""
    caps = [p for p in parts if p.part == "15068" and p.matrix[1, 1] > 0.999]
    if not caps or sum(p.part in TEETH for p in parts) != 2:
        return
    for i, (base, upper) in enumerate(itertools.pairwise(parts)):
        if (base.part, upper.part) != ("3031", "3035") or base.section != upper.section:
            continue
        axes = base.matrix
        if (
            axes[1, 1] < 0.999
            or abs(axes[2, 0]) < 0.1
            or not np.allclose(axes, upper.matrix)
        ):
            continue
        if not np.allclose(upper.xyz, base.xyz + axes @ [20, -8, 0], atol=0.01):
            continue
        if not any(
            p.part == "85861"
            and np.allclose(p.xyz, base.xyz + axes @ [10, 8, 10], atol=0.01)
            for p in parts
        ):
            continue
        centered = [
            p
            for p in caps
            if 64 <= base.xyz[1] - p.xyz[1] <= 144
            and np.linalg.norm((p.xyz - base.xyz)[[0, 2]]) < 0.01
            and np.allclose(p.matrix[:, 2], axes[:, 0], atol=0.001)
        ]
        if len(centered) != 1:
            continue
        cap = centered[0]
        # Locate the highest supporting stud for each half. A stepped crown
        # may have its second seat one plate below the first.
        result = list(parts)
        result[i] = replace(base, part="3020", color=cap.color)
        result[i + 1] = replace(upper, part="3032")
        idx = next(k for k, p in enumerate(parts) if p is cap)
        seats = {
            tuple(np.round(axes.T @ (q.xyz + q.matrix @ stud[:3] - cap.xyz), 1))
            for q in parts
            if q.section == base.section
            for stud in geometry(q.part).studs
            if (q.matrix @ stud[3:])[1] < -0.999
        }
        for step in (0, 1):
            if not all(
                (-30, 8 * step, z) in seats and (30, 0, z) in seats for z in (-10, 10)
            ):
                continue
            halves = [
                replace(cap, xyz=cap.xyz + axes @ [-20, 8 * step, 0]),
                replace(
                    cap,
                    xyz=cap.xyz + axes @ [20, 0, 0],
                    matrix=cap.matrix @ np.diag([-1, 1, -1]),
                ),
            ]
            yield result[:idx] + halves + result[idx + 1 :], step
            return
        return


def chin_candidate(workshop, source, dest):
    if not {"3020", "3032", "15068"} <= (
        getattr(workshop, "allowed_ids", None) or set()
    ):
        return
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not path.exists():
        return
    run = workshop.runner.run(path.read_text())
    if run.error or not run.build:
        return
    for trial, step in trim_turntable(instances(run.build)):
        if verify(workshop, dest, trial, {"crown_drop": step}):
            return dest
