"""Re-seat repeated fan blades on staggered supports using the complete photo."""

import json
from dataclasses import replace
from functools import lru_cache

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.render import projection, render

from .fanfit import hits, make_pose, neighbors
from .fit import verify
from .frames import frame
from .individual import match_plume, templates
from .infill import VIEW, bounds
from .layout import column, seats
from .remount import SIZE, pack, rotate, translate
from .workshop import instances


def rebuild(p, pairs, models, photo):
    if not models:
        return
    groups, _ = neighbors(p, pairs)
    graph = nx.Graph(pairs)
    taken = set()
    origins = []
    for a, g in groups.items():
        branch = [p[i] for i in g]
        match = match_plume(branch, models)
        post = column(p, graph, a, g)
        if (
            not match
            or not post
            or p[a].part != "85861"
            or not np.allclose(match[2], p[a].xyz, atol=0.02)
        ):
            return
        taken.update(post[0])
        origins.append(post[1])
    if not 8 <= len(origins) <= 16 or np.ptp(np.array(origins)[:, 2]) > 0.01:
        return
    plane = origins[0][2]
    # The support plane and the extreme sockets establish the two sides.
    surface = [s for s in seats(p) if s[2] == plane]
    if not surface:
        return
    left, right = min(s[0] for s in surface), max(s[0] for s in surface)
    middle, width = (left + right) / 2, (right - left) / 2
    if width < 150:
        return
    clusters = {
        sign: sorted(
            (a for a in groups if (p[a].xyz[0] - middle) * sign > 0),
            key=lambda a: p[a].xyz[1],
        )
        for sign in (1, -1)
    }
    if min(map(len, clusters.values())) < 4 or sum(map(len, clusters.values())) != len(
        groups
    ):
        return
    # Render each reusable blade once near the midline before pixel shifts.
    center = np.array([middle, round(np.mean([s[1] for s in surface]) / 10) * 10, 0])
    crest = {}
    additions = []
    for sign, arms in clusters.items():
        outer = [s for s in surface if (s[0] - middle) * sign >= width - 60]
        if not outer:
            return
        crest[sign] = min(s[1] for s in outer)
        for i, q in enumerate(p):
            if (
                i not in taken
                and q.part == "85861"
                and q.matrix[2, 1] > 0.999
                and graph.degree(i) == 1
                and abs(q.xyz[1] - crest[sign]) <= 110
                and (q.xyz[0] - middle) * sign >= width - 100
                and q.xyz[2] == plane - 8
            ):
                taken.add(i)
        # Stagger two overlapping-height 2x4 plates on the existing stud grid.
        for dx, dy in [(50, -10), (90, 30)]:
            x = middle + sign * (width - dx)
            y = crest[sign] + dy
            studs = {
                (x + i, y + j, plane) for i in (-10, 10) for j in (-30, -10, 10, 30)
            }
            if len(studs.intersection(surface)) < 3:
                return
            additions.append(
                replace(
                    p[arms[0]],
                    part="3020",
                    matrix=np.array(frame(pitch=90, yaw=90)[1]),
                    xyz=np.array([x, y, plane - 8]),
                )
            )
    fixed = [q for i, q in enumerate(p) if i not in taken] + additions
    occupied = {tuple(q.xyz) for q in fixed}
    camera, scale, *_ = projection(p, VIEW, SIZE)

    def view(items):
        return render(items, VIEW, SIZE, framing=p, bg=None, aa=1, threads=1)

    base = view(fixed)
    x, t, r, b = base.getbbox()
    im = photo.crop(photo.getbbox())
    h = b - t
    wid = round(im.width * h / im.height)
    if not 0 < wid <= SIZE * 2:
        return
    goal = Image.new("RGBA", (SIZE, SIZE))
    goal.paste(im.resize((wid, h)), (round((x + r - wid) / 2), t))
    target = pack(goal)

    @lru_cache(None)
    def template(sign, n, angle, side):
        model = models[n, sign * side, 1]
        if n > 6:
            model = model[:-1] + [replace(model[-1], xyz=model[-1].xyz - [20, 0, 0])]
        row = rotate(model, sign, angle)
        return row, pack(view([replace(q, xyz=q.xyz + center) for q in row]))

    sockets = sorted(seats(fixed))
    trial = list(fixed)
    edits = []
    for sign in [1, -1]:
        arms = clusters[sign]
        mount = [
            np.array(s)
            for s in sockets
            if s[2] in (plane, plane - 8)
            and width - 120 <= (s[0] - middle) * sign <= width - 10
        ]
        used = []
        for ix, a in enumerate(arms):
            scene = pack(view(trial))
            missing = target & ~scene
            lo, hi = bounds(trial)
            opts = []
            for site in mount:
                if tuple(site - [0, 0, 8]) in occupied:
                    continue
                if abs(site[1] - (crest[sign] - 42 + ix * 43)) > 42 or any(
                    np.linalg.norm(site - u) < 25 for u in used
                ):
                    continue
                for lift in [3, 10]:
                    root = site - [0, 0, lift * 8]
                    dx, dy, _ = (
                        np.round(camera @ (root - center) * scale).astype(int).tolist()
                    )
                    ideal = 14 - ix * 11
                    for angle in range(ideal - 24, ideal + 25, 6):
                        for n in [8, 10, 12] if ix < 2 else [6, 8]:
                            for side in [-1, 1]:
                                if (n, sign * side, 1) not in models:
                                    continue
                                items, m = template(sign, n, angle, side)
                                m = translate(m, dx, dy)
                                value = (
                                    (m & missing).bit_count()
                                    - 1.6 * (m & ~target).bit_count()
                                    - 0.12 * (m & scene).bit_count()
                                    - abs(angle - ideal) * 2.8
                                    - lift
                                )
                                opts.append(
                                    (value, site, root, lift, items, angle, n, side)
                                )
            for v, site, root, lift, items, angle, n, side in sorted(
                opts, key=lambda a: -a[0]
            )[:260]:
                post = [
                    replace(p[a], xyz=site - [0, 0, 8 * i]) for i in range(1, lift + 1)
                ]
                row = [
                    replace(
                        q,
                        xyz=q.xyz + root,
                        section=p[a].section,
                        color=p[groups[a][0]].color
                        if q.color == 1
                        else p[groups[a][-1]].color,
                    )
                    for q in items
                ]
                if v < -125:
                    break
                if hits(make_pose(post + row), trial, lo, hi):
                    continue
                trial.extend(post + row)
                used.append(site)
                edits.append([a, site.tolist(), lift, n, angle, side])
                break
        if len(used) < len(arms) - 1:
            return

    return trial, edits


def candidate(workshop, source, dest, photo):
    if (
        not getattr(workshop, "allowed_ids", None)
        or not {"3020", "85861", "3565"} <= workshop.allowed_ids
    ):
        return
    info = json.loads((source / "parts.json").read_text())
    if info["counts"].get("3565", 0) < 8:
        return
    with Image.open(photo) as im:
        ref = ImageOps.exif_transpose(im).convert("RGBA")
        if ref.getchannel("A").getextrema()[0] > 16 or not ref.getbbox():
            return
    script = source / ("seated.py" if (source / "seated.py").is_file() else "build.py")
    outcome = workshop.runner.run(script.read_text())
    if outcome.error or not outcome.build:
        return
    models = {
        key: blade
        for key, blade in templates(workshop, leaf=True).items()
        if all(q.part in workshop.allowed_ids for q in blade)
    }
    proposed = rebuild(instances(outcome.build), info["joints"], models, ref)
    if proposed and verify(workshop, dest, proposed[0], {"blades": proposed[1]}):
        return dest
