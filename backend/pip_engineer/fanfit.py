"""Joint pose fitting for nearby arrays of rotating subassemblies."""

from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, product
from time import monotonic

import numpy as np
from PIL import Image

from pip_premium_chatgpt.engine.render import render

from .accents import branches
from .fit import reference, turn
from .individual import templates, variants
from .infill import VIEW, bounds
from .surfaces import crossings

SIZE = 192


def bits(image):
    """Pack each alpha mask once for fast union and symmetric difference."""
    return int.from_bytes(
        np.packbits(np.asarray(image.getchannel("A")) >= 128).tobytes(), "little"
    )


def neighbors(parts, pairs):
    """Find disjoint, tapered attachments within reach of a common cover."""
    occupied = set()
    groups = {}
    for a, group in branches(parts, pairs).items():
        if len(group) < 5 or group & occupied or a in occupied:
            continue
        if not any(
            parts[i].part
            in {"3565", "43710", "43711", "50955", "50956", "42060", "42061"}
            for i in group
        ):
            continue
        occupied.update(group | {a})
        groups[a] = sorted(group)
        if len(groups) == 20:
            break
    nearby = []
    for a, b in combinations(groups, 2):
        diff = parts[a].xyz - parts[b].xyz
        if abs(diff[2]) <= 100 and np.linalg.norm(diff[:2]) < 115:
            nearby.append((a, b))
    used = {a for pair in nearby for a in pair}
    return {a: g for a, g in groups.items() if a in used}, nearby


@dataclass
class Pose:
    pieces: list
    mask: int
    low: np.ndarray
    high: np.ndarray


def make_pose(items, view=None):
    lo, hi = bounds(items)
    return Pose(items, view(items) if view else 0, lo.min(0), hi.max(0))


def hits(pose, items, low, high):
    near = np.flatnonzero(((low < pose.high - 0.01) & (high > pose.low + 0.01)).all(1))
    if not len(near):
        return False
    return (
        next(
            crossings(
                pose.pieces + [items[i] for i in near], set(range(len(pose.pieces)))
            ),
            None,
        )
        is not None
    )


def optimize(parts, pairs, photo, seconds=32, workshop=None):
    """Try pairs in both orders. Check mesh clearance before changing either pose."""
    target = reference(photo, SIZE)
    if target is None:
        return parts, {}
    groups, paired = neighbors(parts, pairs)
    if not paired:
        return parts, {}
    goal = bits(target)
    deadline = monotonic() + seconds
    moving = set().union(*groups.values())
    fixed = [p for i, p in enumerate(parts) if i not in moving]

    def view(items):
        return bits(render(items, VIEW, SIZE, aa=1, framing=parts, bg=None, threads=1))

    leaves = any(parts[i].part == "3565" for i in moving)
    if leaves:
        base_view = render(fixed, VIEW, SIZE, aa=1, framing=parts, bg=None, threads=1)
        goal = bits(register_height(target, base_view))
        base = bits(base_view)
    else:
        base = view(fixed)
    low, high = bounds(fixed)
    options = {}
    angles = {}
    params = {}
    models = templates(workshop, leaf=leaves) if workshop else {}
    for a, indices in groups.items():
        options[a] = {}
        params[a] = {}
        angles[a] = {}
        if monotonic() >= deadline:
            return parts, {}
        for degrees in range(-30, 31, 3):
            trial = turn(parts, a, indices, degrees)
            option = make_pose([trial[i] for i in indices], view)
            options[a][degrees] = option
            params[a][degrees] = (degrees, 0)
        for (length, degrees, curved), pieces in variants(
            [parts[i] for i in indices], models, reach=30 if leaves else 18
        ):
            if not curved or (length > 10 and not leaves):
                continue
            key = len(options[a]) + 31
            options[a][key] = make_pose(pieces, view)
            params[a][key] = (degrees, length)
        for k, o in options[a].items():
            direction = o.pieces[0].matrix[:, 0]
            angles[a][k] = float(
                np.degrees(np.arctan2(-direction[1], abs(direction[0])))
            )
    chosen = dict.fromkeys(groups, 0)

    @lru_cache(maxsize=32768)
    def clear(a, d):
        return d == 0 or not hits(options[a][d], fixed, low, high)

    @lru_cache(maxsize=32768)
    def compatible(a, d, b, e):
        if not d and not e:
            return True
        first, second = options[a][d], options[b][e]
        if (first.low >= second.high - 0.01).any() or (
            first.high <= second.low + 0.01
        ).any():
            return True
        return (
            next(
                crossings(first.pieces + second.pieces, set(range(len(first.pieces)))),
                None,
            )
            is None
        )

    links = set(paired)

    def spacing(a, d, b, e):
        if (a, b) not in links and (b, a) not in links:
            return 0
        upper = parts[a].xyz[1] < parts[b].xyz[1]
        gap = (angles[a][d] - angles[b][e]) * (1 if upper else -1)
        # Aim for five degrees of spread per stud between the two mounts.
        ideal = abs(parts[a].xyz[1] - parts[b].xyz[1]) / 4
        return max(0, ideal * 0.45 - gap) * 3 + max(0, gap - ideal * 1.65) * 2

    def fits(a, d, rest):
        return clear(a, d) and all(compatible(a, d, b, chosen[b]) for b in rest)

    def error(mask):
        return (mask ^ goal).bit_count() + 0.3 * (mask & ~goal).bit_count()

    for a, b in paired + list(reversed(paired)):
        if monotonic() > deadline:
            break
        rest = [c for c in chosen if c not in (a, b)]
        canvas = base
        for c in rest:
            canvas |= options[c][chosen[c]].mask

        def penalty(i, d, rest=rest):
            degrees, length = params[i][d]
            return (
                abs(degrees) * 0.32
                + (8 if length else 0)
                + sum(spacing(i, d, c, chosen[c]) for c in rest)
            )

        pa = {d: penalty(a, d) for d in options[a]}
        pb = {e: penalty(b, e) for e in options[b]}

        def score(x, y, canvas=canvas, a=a, b=b, pa=pa, pb=pb):
            return (
                error(canvas | options[a][x].mask | options[b][y].mask)
                + pa[x]
                + pb[y]
                + spacing(a, x, b, y)
            )

        old = score(chosen[a], chosen[b])
        trials = sorted((score(x, y), x, y) for x, y in product(options[a], options[b]))
        for value, x, y in trials:
            if value + 4 >= old or monotonic() > deadline:
                break
            if fits(a, x, rest) and fits(b, y, rest) and compatible(a, x, b, y):
                chosen[a], chosen[b] = x, y
                break
    result = list(parts)
    for a, d in chosen.items():
        if not d:
            continue
        if len(groups[a]) == len(options[a][d].pieces):
            for i, p in zip(groups[a], options[a][d].pieces, strict=True):
                result[i] = p
        else:
            for i in groups[a]:
                result[i] = None
            result.extend(options[a][d].pieces)
    return [p for p in result if p is not None], {
        a: params[a][d] for a, d in chosen.items() if d
    }


def register_height(target, fixed):
    """Anchor the camera to the stationary structure while fitting lateral spans."""
    ref = target.getchannel("A").getbbox()
    box = fixed.getchannel("A").getbbox()
    if not ref or not box:
        return target
    x, y, r, b = ref
    h = box[3] - box[1]
    w = round((r - x) * h / (b - y))
    if h < target.height * 0.55 or not 0 < w <= target.width:
        return target
    out = Image.new("RGBA", target.size)
    out.paste(
        target.crop(ref).resize((w, h), Image.Resampling.LANCZOS),
        ((target.width - w) // 2, box[1]),
    )
    return out
