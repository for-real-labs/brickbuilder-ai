"""Replace solid cylindrical stacks with jointed, swept supports from the list."""

import json
from dataclasses import replace

import cv2
import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.ldraw import palette
from pip_premium_chatgpt.engine.render import projection, render

from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import VIEW, bounds
from .outline import mask
from .slender import normalized, stalks
from .workshop import instances


def spikes(parts, pairs):
    graph = nx.Graph(pairs)
    for i, p in enumerate(parts):
        if p.part != "30374" or i not in graph or graph.degree(i) != 1:
            continue
        group = {i}
        while len(group) <= 30:
            links = list(nx.node_boundary(graph, group))
            if len(links) != 1:
                break
            j = links[0]
            q = parts[j]
            if (
                q.part != "85861"
                or q.color != p.color
                or graph.degree(j) != 2
                or q.matrix[1, 1] < 0.999
            ):
                break
            group.add(j)
            base = q
        if 10 <= len(group) <= 30 and len(links) == 1:
            yield base, group


def library(workshop):
    lines = []
    for tip in (0, 1):
        needed = {"40379"} if tip else {"78258", "85861"}
        if not needed <= workshop.allowed_ids:
            continue
        for n in range(1, 11):
            lines.extend(
                [f"module('{tip} {n}')", f"curved_stem(0,0,0,{n},1,tip={tip})"]
            )
    result = workshop.runner.run("\n".join(lines))
    if result.error or not result.build:
        return {}
    models = {}
    for p in instances(result.build):
        models.setdefault(tuple(map(int, p.section.split())), []).append(p)
    return models


def options(foot, cap, tip, models):
    if cap is None:
        sites = [foot.xyz + [0, 8, 0]]
        lengths = range(1, 4)
        angles = range(0, 360, 45)
    else:
        sites = [foot.xyz + [x, 24, z] for x in [-10, 10] for z in [-10, 10]]
        # 24 LDU under the foot, 40 per joiner and a 120 LDU bend
        # followed by a 32 LDU inclined socket and cap at 45 degrees.
        n = round((foot.xyz[1] + 24 - cap.xyz[1] - 143) / 40)
        lengths = range(n - 1, n + 2)
        angles = [-22.5, 0, 22.5, 157.5, 180, 202.5]
    for length in lengths:
        template = models.get((int(cap is None), length))
        if not template:
            continue
        for angle in angles:
            rot = np.array(frame(yaw=angle)[1])
            for site in sites:
                items = [
                    replace(
                        q,
                        xyz=site + rot @ q.xyz,
                        matrix=rot @ q.matrix,
                        color=foot.color if q.color == 1 else q.color,
                        section=foot.section,
                    )
                    for q in template
                ]
                if cap is not None:
                    end = items[-1]
                    orient = end.matrix @ cap.matrix.T
                    for p in tip:
                        items.append(
                            replace(
                                p,
                                xyz=end.xyz
                                - 8 * end.matrix[:, 1]
                                + orient @ (p.xyz - cap.xyz),
                                matrix=orient @ p.matrix,
                            )
                        )
                yield [length, angle, site.tolist()], items


def hues(data, colors):
    """Compare color locations independent of highlights and changes in exposure."""
    hsv = cv2.cvtColor(np.float32(data[:, :, :3]), cv2.COLOR_RGB2HSV)
    for color in colors:
        if color not in palette():
            continue
        rgb = palette()[color][1]
        swatch = np.float32([[[(rgb >> shift & 255) / 255 for shift in (16, 8, 0)]]])
        h, s, v = cv2.cvtColor(swatch, cv2.COLOR_RGB2HSV)[0, 0]
        if s < 0.18 or v < 0.12:
            continue
        delta = abs(hsv[:, :, 0] - h)
        match = (
            (np.minimum(delta, 360 - delta) < 18)
            & (hsv[:, :, 1] > 0.15)
            & (hsv[:, :, 2] > 0.1)
        )
        yield cv2.GaussianBlur(match.astype("float32"), (7, 7), 1.5)


def color_error(a, b):
    return float(
        sum(
            abs(x - y).sum() / max(1, np.maximum(x, y).sum())
            for x, y in zip(a, b, strict=True)
        )
    )


def regions(field):
    """Principal axes of distinct tall color regions, ordered left to right."""
    count, labels, stats, centers = cv2.connectedComponentsWithStats(
        np.uint8(field > 0.45)
    )
    found = []
    for i in range(1, count):
        _, _, _, height, area = stats[i]
        if height < 16 or area < 64:
            continue
        y, x = np.nonzero(labels == i)
        values, vectors = np.linalg.eigh(np.cov(x, y))
        dx, dy = vectors[:, -1]
        if abs(dy) > 0.7 and values[1] > 2 * values[0]:
            found.append((*centers[i], float(np.arctan(-dx / dy))))
    return sorted(found)


def spacing(expected, field):
    trial = regions(field)
    if len(trial) != len(expected):
        return 4.0
    return float(
        sum(
            min(1, np.hypot(x - a, y - b) / 28)
            for (x, y, _), (a, b, _) in zip(expected, trial, strict=True)
        )
    )


def angle_loss(items, targets, camera):
    """Compare matching sets of cap axes directly, even when their projections touch."""
    loss = 0.0
    for (pid, color), angles in targets.items():
        caps = sorted(
            (p for p in items if p.part == pid and p.color == color),
            key=lambda p: p.xyz[0],
        )
        for cap, target in zip(caps, angles, strict=True):
            dx, dy, _ = camera @ cap.matrix[:, 1]
            loss += min(0.75, abs(float(np.arctan2(-dx, dy)) - target))
    return loss


def candidate(workshop, source, dest, photo, stock=()):
    allowed = getattr(workshop, "allowed_ids", None)
    if not allowed or not {"62462", "2780", "40378"} <= allowed:
        return
    info = json.loads((source / "parts.json").read_text())
    with Image.open(photo) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
        if mask(im) is None:
            return
        target = normalized(im)
    script = source / ("seated.py" if (source / "seated.py").is_file() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    groups = []
    if {"78258", "85861"} <= allowed:
        for foot, g, cap, top in stalks(parts, info["joints"]):
            groups.append(
                (
                    foot,
                    g | {next(i for i, p in enumerate(parts) if p is foot)},
                    cap,
                    [parts[j] for j in top],
                )
            )
    if "40379" in allowed:
        groups.extend((foot, g, None, []) for foot, g in spikes(parts, info["joints"]))
    if not 1 <= len(groups) <= 5 or sum(len(g) for _, g, _, _ in groups) != len(
        set().union(*(g for _, g, _, _ in groups))
    ):
        return
    models = library(workshop)
    if not models:
        return
    colors = sorted(
        {foot.color for foot, _, _, _ in groups}
        | {cap.color for _, _, cap, _ in groups if cap is not None}
    )
    ref = list(hues(target, colors))
    camera = projection(parts, VIEW, 288)[0]
    targets = {}
    for _, _, cap, _ in groups:
        if cap is None:
            continue
        field = next(hues(target, [cap.color]), None)
        if field is None:
            continue
        angles = [angle for _, _, angle in regions(field)]
        if len(angles) >= 2 and len(angles) == sum(
            p.part == cap.part and p.color == cap.color for p in parts
        ):
            targets[cap.part, cap.color] = angles
    groups.sort(key=lambda row: (row[2] is None, -row[0].xyz[0]))
    separated = {i: r for i, field in enumerate(ref) if len(r := regions(field)) >= 2}
    preferred = {(pid, c) for pid, c, _ in stock}

    # These weights balance 192px RGBA error against normalized color masks,
    # projected shaft angles in radians and the distance between colored regions.
    # Stock colors are a preference. An unlisted ID still fails verification.
    def score(items):
        data = normalized(render(items, VIEW, 288, bg=None, aa=1, threads=2))
        fields = list(hues(data, colors))
        return (
            float(abs(data - target).sum())
            + 8000 * color_error(ref, fields)
            + 24000 * angle_loss(items, targets, camera)
            + 7000
            * sum(spacing(expected, fields[i]) for i, expected in separated.items())
            + (
                75 * sum((p.part, p.color) not in preferred for p in items)
                if preferred
                else 0
            )
        )

    start = current = score(parts)
    prior_tilt = angle_loss(parts, targets, camera)
    edits = []
    for foot, g, cap, top in groups:
        rest = [p for j, p in enumerate(parts) if p is not None and j not in g]
        lo, hi = bounds(rest)
        trials = []
        for key, items in options(foot, cap, top, models):
            if not hits(make_pose(items), rest, lo, hi):
                trials.append((score(rest + items), key, items))
        if not trials:
            continue
        value, key, items = min(trials, key=lambda x: x[0])
        if value < current:
            current = value
            for j in g:
                parts[j] = None
            parts.extend(items)
            edits.append(key)
    fitted = [p for p in parts if p is not None]
    if edits and verify(
        workshop,
        dest,
        fitted,
        {
            "stems": edits,
            "before": start,
            "after": current,
            "tilt_before": prior_tilt,
            "tilt_after": angle_loss(fitted, targets, camera),
        },
    ):
        return dest
