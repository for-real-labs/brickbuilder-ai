"""Search for curved extensions across gaps visible in an isolated reference."""

from dataclasses import replace
from functools import lru_cache
from heapq import nlargest
from itertools import islice
from operator import itemgetter

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry, palette
from pip_premium_chatgpt.engine.render import projection, render

from .fit import reference
from .frames import frame
from .sheet import PLATES
from .surfaces import crossings

VIEW = (180, 12)
SIZE = 256


def bounds(parts):
    matrices = np.array([np.abs(p.matrix) for p in parts])
    low = np.array([geometry(p.part).low for p in parts])
    high = np.array([geometry(p.part).high for p in parts])
    mid = np.array(
        [
            p.xyz + p.matrix @ center
            for p, center in zip(parts, (high + low) / 2, strict=True)
        ]
    )
    half = np.einsum("ijk,ik->ij", matrices, (high - low) / 2)
    return mid - half, mid + half


def sites(parts, low, high):
    """Probe just outside each front stud and the corresponding rear socket."""
    stock = set(PLATES.values()) | {"3020", "3021", "3022", "3034", "3795"}
    for i, p in enumerate(parts):
        if p.part not in stock or p.matrix[2, 1] < 0.999:
            continue
        for stud in geometry(p.part).studs:
            pt = p.xyz + p.matrix @ stud[:3]
            probe = pt - [0, 0, 6]
            if not np.any(((low < probe) & (high > probe)).all(1)):
                yield i, pt, False
            if not np.any(((low < pt + [0, 0, 11]) & (high > pt + [0, 0, 11])).all(1)):
                yield i, pt + [0, 0, 8], True


def panel(p, origin, basis, width, length):
    def add(pid, x, h, z, rot=0):
        return replace(
            p,
            part=pid,
            xyz=origin + basis @ [x * 20, -h * 8, z * 20],
            matrix=basis @ np.array(frame(yaw=rot)[1]),
        )

    plate = PLATES[length] if width == 1 else {4: "3020", 6: "3795"}[length]
    yield add(plate, (length - 1) / 2, 1, (width - 1) / 2)
    for z in range(width):
        if length == 4:
            yield add("93273", 1.5, 1, z, 90)
        else:
            yield add("50950", 1, 4, z, 90)
            yield add("50950", 4, 4, z, -90)


def underside(p, start, basis, length, pt):
    """Set a panel behind the existing plate. Keep all three risers aligned."""
    for h in (0, 8, 16):
        yield replace(p, part="4073", xyz=pt + basis[:, 1] * h, matrix=basis)

    def add(pid, x, h, z, angle=0):
        yield replace(
            p,
            part=pid,
            xyz=start + basis @ [x * 20, -h * 8, z * 20],
            matrix=basis @ np.array(frame(yaw=angle)[1]),
        )

    yield from add({6: "3795", 8: "3034", 10: "3832"}[length], (length - 1) / 2, 1, 0.5)
    for z in (0, 1):
        if length >= 8:
            yield from add("3069b", 2.5, 2, z)
        if length == 10:
            yield from add("3069b", 4.5, 2, z)
        yield from add("93273", length - 2.5, 1, z, 90)


@lru_cache(maxsize=8)
def samples(width, length):
    """Four half-stud samples per cell in the approximate plane of the cap."""
    return np.array(
        [
            [x, -12, z]
            for x in range(-5, 20 * length - 5, 10)
            for z in range(-5, 20 * width - 5, 10)
        ]
    )


def proposals(parts, low, high, cam, scale, offset):
    for i, pt, rear in islice(sites(parts, low, high), 512):
        p = parts[i]
        for angle in range(0, 360, 15):
            basis = p.matrix @ np.array(frame(yaw=angle)[1])
            for width in (2,) if rear else (1, 2):
                for length in (6, 8, 10) if rear else (4, 6):
                    for side in range(width):
                        lift = -32 if rear else (16 if angle % 90 else 0)
                        start = pt - 20 * side * basis[:, 2] - basis[:, 1] * lift
                        sample = samples(width, length)
                        xy = (
                            ((sample @ basis.T + start) @ cam.T * scale + offset)[:, :2]
                            .round()
                            .astype(int)
                        )
                        if xy.min() < 0 or xy.max() >= SIZE:
                            continue
                        yield i, start, basis, width, length, xy.T, pt, lift


def ranked_panels(parts, low, high, image, mask, occupied):
    """Rank coarse projections by missing color-matched area before testing meshes."""
    cam, scale, offset, *_ = projection(parts, VIEW, SIZE)
    for i, start, basis, width, length, (x, y), pt, lift in proposals(
        parts, low, high, cam, scale, offset
    ):
        want = mask[y, x]
        missing = want & ~occupied[y, x]
        if missing.sum() < 5 or want.mean() < 0.8:
            continue
        c = palette().get(parts[i].color)
        if not c:
            continue
        rgb = np.array([(c[1] >> k) & 255 for k in (16, 8, 0)])
        delta = np.abs(image[y[missing], x[missing], :3] - rgb).mean()
        if delta > 39:
            continue
        score = (0.82 if lift < 0 else 1) * missing.sum() * (1 - delta / 160) - 2 * (
            ~want
        ).sum()
        if score > 4:
            yield score, i, start, basis, width, length, x, y, pt, lift, rgb


def extend(parts, target):
    """Fit to the same centered photo used in pivot search."""
    if target is None or not parts:
        return parts, []
    image = np.asarray(target)
    mask = image[:, :, 3] > 127
    baseline = np.asarray(render(parts, VIEW, SIZE, aa=1, bg=None), dtype=float)
    occupied = baseline[:, :, 3] > 127
    low, high = bounds(parts)
    ranked = ranked_panels(parts, low, high, image, mask, occupied)
    extra, edits = [], []
    for _, i, start, basis, width, length, x, y, pt, lift, ink in nlargest(
        400, ranked, key=itemgetter(0)
    ):
        if len(edits) >= 14:
            break
        if (mask[y, x] & ~occupied[y, x]).sum() < 5:
            continue
        if lift < 0:
            group = list(underside(parts[i], start, basis, length, pt))
        else:
            group = list(panel(parts[i], start, basis, width, length))
        if lift > 0:
            group = [
                replace(parts[i], part="4073", xyz=pt - basis[:, 1] * h)
                for h in (8, 16)
            ] + group
        lo, hi = bounds(group)
        near = np.flatnonzero(
            ((low < hi.max(0) - 0.01) & (high > lo.min(0) + 0.01)).all(1)
        )
        neighbors = [parts[j] for j in near] + extra
        if next(crossings(group + neighbors, set(range(len(group)))), None) is not None:
            continue
        area = (
            np.asarray(
                render(group, VIEW, SIZE, aa=1, framing=parts, bg=None, threads=1)
            )[:, :, 3]
            > 127
        )
        added = area & ~occupied
        if (added & mask).sum() < 40 + 2 * (added & ~mask).sum():
            continue
        if next(crossings(group), None) is not None:
            continue
        wanted_pixels = image[added & mask, :3].astype(float)
        dist = np.abs(wanted_pixels - ink).mean(axis=1)
        if (dist > 48).mean() > 0.2:
            continue
        if (area & occupied).sum() > added.sum() * 3:
            continue
        # Compare both depth-buffered images to preserve existing trim in front.
        combined = np.asarray(
            render(parts + extra + group, VIEW, SIZE, aa=1, framing=parts, bg=None),
            dtype=float,
        )
        damage = np.abs(combined[:, :, :3] - baseline[:, :, :3]).mean(axis=2)
        if (damage[occupied] > 35).sum() > added.sum() * 0.15:
            continue
        baseline = combined
        edits.append({"anchor": i, "width": width, "length": length, "rear": lift < 0})
        extra.extend(group)
        occupied |= area
    return parts + extra, edits


def add_panels(workshop, source, dest, photo):
    from .fit import verify
    from .workshop import instances

    target = reference(photo, SIZE)
    if target is None:
        return False
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return False
    trial, edits = extend(instances(result.build), target)
    return bool(edits) and verify(
        workshop, dest, trial, {"source": source.name, "infill": edits}
    )
