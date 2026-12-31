"""Search actual single-stud pivot angles against a transparent reference image."""

from dataclasses import replace

import networkx as nx
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from pip_premium_chatgpt.engine.render import render

from .surfaces import crossings


def pivot_groups(parts, pairs, *, minimum=6):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(parts)))
    graph.add_edges_from(pairs)
    if not nx.is_connected(graph):
        return
    for a, b in list(nx.bridges(graph)):
        if parts[a].part not in ("4073", "85861"):
            a, b = b, a
        if parts[a].part not in ("4073", "85861") or parts[b].part in ("4073", "85861"):
            continue
        graph.remove_edge(a, b)
        group = nx.node_connected_component(graph, b)
        graph.add_edge(a, b)
        if minimum <= len(group) <= 80 and 2 * len(group) < len(parts) - 1:
            yield a, group


def turn(parts, pivot, group, degrees):
    result = list(parts)
    angle = np.radians(degrees)
    c, s = np.cos(angle), np.sin(angle)
    center = parts[pivot]
    rot = center.matrix @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ center.matrix.T
    for i in group:
        p = parts[i]
        result[i] = replace(
            p, xyz=center.xyz + rot @ (p.xyz - center.xyz), matrix=rot @ p.matrix
        )
    return result


def reference(photo, size):
    with Image.open(photo) as original:
        im = ImageOps.exif_transpose(original).convert("RGBA")
    alpha = im.getchannel("A")
    if alpha.getextrema()[0] > 16 or not alpha.getbbox():
        return None
    subject = im.crop(alpha.getbbox())
    subject.thumbnail((round(0.924 * size),) * 2, Image.Resampling.LANCZOS)
    result = Image.new("RGBA", (size, size))
    result.paste(subject, ((size - subject.width) // 2, (size - subject.height) // 2))
    return result


def features(im):
    values = np.asarray(im, dtype=np.float32) / 255
    values[:, :, :3] *= values[:, :, 3:]
    return values


def loss(target, picture):
    error = np.abs(target - features(picture))
    return float(error[:, :, 3].mean() + error[:, :, :3].mean() * 0.5)


def search(parts, pairs, photo, size=192, *, workshop=None):
    image = reference(photo, size)
    if image is None:
        return None

    def soften(im):
        return im.filter(ImageFilter.GaussianBlur(size / 95))

    target = features(soften(image))

    def score(candidate):
        return loss(
            target,
            soften(render(candidate, (180, 12), size, bg=None, aa=1, framing=parts)),
        )

    best = parts
    initial = value = score(parts)
    from time import monotonic

    from .mounts import raise_sections

    best, changes = raise_sections(best, pairs, score, monotonic() + 14)
    value = score(best)
    moves = []
    branches = list(pivot_groups(parts, pairs))[:20]
    for pivot, group in branches:
        choices = []
        for angle in (-9, -6, -3, 3, 6, 9):
            variant = turn(best, pivot, group, angle)
            candidate = score(variant) + 0.00008 * abs(angle)
            if candidate < value - 0.0004:
                choices.append((candidate, angle, variant))
        for candidate, angle, variant in sorted(choices):
            if next(crossings(variant, group), None) is None:
                moves.append((pivot, angle))
                best, value = variant, score(variant)
                break
    details = {}
    if workshop and branches:
        from .individual import optimize

        candidate, adjustments = optimize(workshop, best, branches, image)
        if adjustments and (updated := score(candidate)) < value - 0.001:
            best, value, details = candidate, updated, adjustments
    from .trim import clad

    best, trim = clad(best, score)
    if trim:
        details["trim"] = trim
        value = score(best)
    return best, initial, value, moves, changes, details


def verify(workshop, dest, parts, metadata):
    from pip_agent.detail_seating import draft_script
    from pip_premium_chatgpt.engine.paths import write_json
    from src.utils.pip_source_model import read_source_build

    if len(parts) > 3000:
        return False
    build = read_source_build(
        "0 Fit\n" + "\n".join(p.line() for p in parts) + "\n",
        3000,
        instruction_upload=True,
    )
    build.placements = [
        replace(p, module=src.section)
        for p, src in zip(build.placements, parts, strict=True)
    ]
    review = workshop.review(draft_script(build), dest)
    write_json(
        dest / "fit.json", dict(metadata, parts=review.count, steps=review.steps)
    )
    (dest / "feedback.txt").write_text(review.feedback)
    if not review.guide or (dest / "seated.py").exists():
        return False
    (dest / "model.ldr").write_text(review.guide)
    return True


def fit_candidates(workshop, folder, photo):
    """Rebuild the exact script in isolation and only offer passing variants."""
    import json

    from .saddle import candidates
    from .workshop import instances

    target = reference(photo, 192)
    if target is None:
        return []
    inventory = json.loads((folder / "parts.json").read_text())
    source = folder / ("seated.py" if (folder / "seated.py").exists() else "build.py")
    result = workshop.runner.run(source.read_text())
    if result.error or not result.build:
        return []
    parts = instances(result.build)
    pairs = inventory["joints"]
    moved, before, after, rotations, mounts, details = search(
        parts, pairs, photo, workshop=workshop
    )
    choices = []
    if rotations or mounts or details:
        dest = folder / "pose"
        if verify(
            workshop,
            dest,
            moved,
            {
                "before": before,
                "after": after,
                "rotations": rotations,
                "mounts": mounts,
                "details": details,
            },
        ):
            choices.append(dest)
            parts = moved
            pairs = json.loads((dest / "parts.json").read_text())["joints"]
    goal = features(target)

    def score(trial):
        return loss(goal, render(trial, (180, 12), 192, bg=None, aa=1, framing=parts))

    for trial, meta in candidates(workshop, parts, pairs, score):
        dest = folder / ("tilt-up" if meta["angle"] > 0 else "tilt-down")
        if verify(workshop, dest, trial, meta):
            choices.append(dest)
    return choices
