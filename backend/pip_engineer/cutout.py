"""Fit handed curved caps to eight-stud laminated blades."""

import json
from collections import Counter
from dataclasses import dataclass, replace

import numpy as np
from PIL import Image, ImageChops, ImageOps

from pip_premium_chatgpt.engine.render import render

from .fanfit import bits, hits, make_pose, neighbors
from .fit import verify
from .frames import frame
from .individual import match_plume, templates
from .infill import VIEW, bounds
from .outline import mask
from .wedge_fit import sweep
from .workshop import instances


def originals(workshop):
    models = templates(workshop, leaf=True)
    result = {}
    for side in (-1, 1):
        key = (8, side, 1)
        if key in models:
            row = models[key]
            result[key] = row[:-1] + [replace(row[-1], xyz=row[-1].xyz - [20, 0, 0])]
    return result


def variants(row, pivot, models, allowed):
    match = match_plume(row, models)
    if match is None or not np.allclose(match[2], pivot, atol=0.02):
        return
    _, side, origin = match
    base = row[0]
    if any(q.color != base.color for q in row[:-1]):
        return

    def at(pid, x, y, z, yaw=0):
        pos, mat = frame(x, y, z, yaw)
        return replace(
            base, part=pid, xyz=origin + base.matrix @ pos, matrix=base.matrix @ mat
        )

    # Stagger the seams and let the upper plate overhang by one stud.
    beam = []
    for z in (0, side):
        beam.extend(
            [
                at("3666", 2.5, 1, z),
                at("3710", 1.5, 2, z),
                at("3623", 5, 2, z),
                at("50950", 3, 5, z, -90),
            ]
        )
    beam.append(at("15068", 0.5, 2, side / 2, 90))
    for pid in ("80177", "80178"):
        top = beam + [at(pid, 6, 5, side / 2, -90)]
        if not all(q.part in allowed for q in top) or "3565" not in allowed:
            continue
        for lane in (0, side):
            yield top + [replace(at("3565", 3, 0, lane, -90), color=row[-1].color)]


def palette(image):
    """Relative chroma distinguishes colored panels from neutral trim across lighting."""
    pixels = np.asarray(image)
    rgb = pixels[:, :, :3]
    return (rgb.max(2) - rgb.min(2)) / np.maximum(rgb.max(2), 40)


def register(photo, scene):
    x, y, r, b = scene.getbbox()
    crop = photo.crop(photo.getbbox())
    scale = max(r - x, b - y) / max(crop.size)
    w, h = [max(1, round(n * scale)) for n in crop.size]
    ref = Image.new("RGBA", scene.size)
    ref.paste(crop.resize((w, h)), ((x + r - w) // 2, (y + b - h) // 2))
    return ref


def agreement(ref):
    target = palette(ref)
    valid = np.asarray(ref)[:, :, 3] >= 128
    area = max(1, valid.sum())

    def score(image):
        box = image.getbbox()
        if not box:
            return 0
        a, b, c, d = box
        patch = image.crop(box)
        visible = valid[b:d, a:c] & (np.asarray(patch)[:, :, 3] >= 128)
        error = np.abs(palette(patch) - target[b:d, a:c])
        return float(((0.35 - error) * visible).sum() / area)

    return score


@dataclass
class Blade:
    parts: list
    footprint: int
    chroma: float
    counts: Counter
    image: Image.Image
    pivot: int
    variant: int
    angle: int


def optimize(parts, pairs, models, inventory, photo):
    """Keep alternative sets of replaced blades until the final centered comparison."""
    allowed = {i for i, c in inventory}
    groups, _ = neighbors(parts, pairs)
    options = {}
    for a, idx in groups.items():
        row = [parts[i] for i in idx]
        caps = list(variants(row, parts[a].xyz, models, allowed))
        if caps:
            options[a] = [row] + caps
    if not 2 <= len(options) <= 6:
        return
    moving = set().union(*(groups[a] for a in options))
    fixed = [q for i, q in enumerate(parts) if i not in moving]

    def view(row):
        return render(row, VIEW, 384, framing=parts, bg=None, aa=1, threads=1)

    ref = register(photo, view(parts))
    color = agreement(ref)
    goal = bits(ref)

    def count(row):
        return Counter((q.part, q.color) for q in row)

    stock = inventory - count(fixed)
    lo, hi = bounds(fixed)
    base = view(fixed)
    beam = [(0, bits(base), [], 0, Counter())]
    # Retain several poses per combination of new and original blades.
    # Otherwise near-identical angles crowd out mixed assemblies.
    for a, rows in options.items():
        pool = []
        for j, row in enumerate(rows):
            for angle in range(-12, 13, 3) if j else [0]:
                trial = sweep(row, parts[a].xyz, angle)
                im = view(trial)
                if not im.getbbox() or hits(make_pose(trial), fixed, lo, hi):
                    continue
                pool.append(
                    Blade(trial, bits(im), color(im), count(trial), im, a, j, angle)
                )
        ranked = []
        for _, scene, items, chroma, used in beam:
            for opt in pool:
                full = scene | opt.footprint
                total = used + opt.counts
                value = (
                    (full & goal).bit_count() / (full | goal).bit_count()
                    + 2 * (chroma + opt.chroma)
                    + 0.001 * sum((stock & total).values())
                )
                ranked.append((value, full, items + [opt], chroma + opt.chroma, total))
        beam = []
        counts = Counter()
        for entry in sorted(ranked, key=lambda x: -x[0]):
            chosen = entry[2]
            pattern = tuple(bool(q.variant) for q in chosen)
            if counts[pattern] >= 8:
                continue
            latest = make_pose(chosen[-1].parts)
            if any(hits(latest, q.parts, *bounds(q.parts)) for q in chosen[:-1]):
                continue
            counts[pattern] += 1
            beam.append(entry)
            if len(beam) == 128:
                break
        if not beam:
            return
    target = mask(photo)

    # Re-center complete silhouettes before ranking the surviving assemblies.
    def final(entry):
        _, _, items, chroma, used = entry
        im = base
        for opt in items:
            im = ImageChops.lighter(im, opt.image)
        data = mask(im)
        if data is None:
            return float("-inf")
        return (
            (data & target).sum() / (data | target).sum()
            + chroma
            + 0.001 * (sum((stock & used).values()) - sum((used - stock).values()))
        )

    chosen = max(beam, key=final)[2]
    if not any(o.variant for o in chosen):
        return
    return fixed + [q for opt in chosen for q in opt.parts], {
        "caps": [
            {"pivot": o.pivot, "cap": o.parts[-2].part, "angle": o.angle}
            for o in chosen
            if o.variant
        ]
    }


def candidate(workshop, source, dest, photo, stock):
    inventory = Counter({(pid, c): n for pid, c, n in stock})
    if not any(pid in {"80177", "80178"} for pid, c in inventory):
        return
    info = json.loads((source / "parts.json").read_text())
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    with Image.open(photo) as image:
        ref = ImageOps.exif_transpose(image).convert("RGBA")
    if mask(ref) is None:
        return
    trial = optimize(
        instances(result.build), info["joints"], originals(workshop), inventory, ref
    )
    if trial and verify(workshop, dest, *trial):
        return dest
