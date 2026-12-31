"""Match the outline of swept fans while preserving the out-of-plane joint angles."""

from dataclasses import replace
from time import monotonic

import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import render

from .fanfit import bits, hits, make_pose
from .fit import turn, verify
from .frames import frame
from .infill import VIEW, bounds
from .surfaces import crossings
from .sweep_fit import mounts
from .workshop import instances

SIZE = 260


def silhouette(parts, photo):
    """Use one camera and one registration for the full model and its patches."""

    def view(items):
        return bits(
            render(items, VIEW, size=SIZE, aa=1, framing=parts, bg=None, threads=1)
        )

    with Image.open(photo) as image:
        ref = ImageOps.exif_transpose(image).convert("RGBA")
    alpha = ref.getchannel("A")
    if alpha.getextrema()[0] > 16 or not alpha.getbbox():
        return
    img = render(parts, VIEW, size=SIZE, aa=1, bg=None)
    l, u, r, b = img.getbbox()
    ref = ref.crop(alpha.getbbox())
    ref.thumbnail((max(r - l, b - u),) * 2)
    goal = Image.new("RGBA", (SIZE, SIZE))
    goal.paste(ref, ((r + l - ref.width) // 2, (b + u - ref.height) // 2))
    return bits(goal), view


def aim(parts, groups, target, view, deadline):
    state = parts.copy()
    changes = {}
    for index, (_, i, _, stop) in sorted(
        enumerate(groups), key=lambda v: parts[v[1][3] - 1].xyz[1], reverse=True
    ):
        if monotonic() > deadline:
            break
        rest = state[:i] + state[stop:]
        base = view(rest)
        lo, hi = bounds(rest)

        def score(row, base=base):
            m = view(row) & ~base
            return (m & target).bit_count() - 0.8 * (m & ~target).bit_count()

        best = score(state[i:stop])
        options = []
        for deg in range(-40, 41, 4):
            if deg == 0:
                continue
            row = turn(parts, i - 1, range(i, stop), deg)[i:stop]
            if np.sign(row[-1].matrix[0, 2]) != np.sign(parts[stop - 1].matrix[0, 2]):
                continue
            gain = score(row) - best - 2 * abs(deg)
            if gain > 12:
                options.append((gain, deg, row))
        for _, deg, row in sorted(options, reverse=True):
            if not hits(make_pose(row), rest, lo, hi):
                state[i:stop] = row
                changes[index] = deg
                break
    return state, changes


def spans(parts, group):
    """Bridge one underside row with a 2-wide plate and curved cover pieces."""
    _, _, start, stop = group
    q = parts[start]
    m = q.matrix
    origin = q.xyz + m @ [-geometry(q.part).high[0] + 10, 8, 0]
    span, _, side = map(int, np.round((parts[stop - 1].xyz - origin) @ m / 20))
    if abs(side) != 1 or not 2 <= span <= 12:
        return

    def place(pid, x, y, z, angle):
        return replace(
            q,
            part=pid,
            xyz=origin + m @ [20 * x, -8 * y, 20 * z],
            matrix=m @ frame(yaw=angle)[1],
        )

    for d in (side, -side):
        edge = side if d == side else 0
        for x in range(span + 1):
            for width, pid in enumerate(("3022", "3021", "3020"), 1):
                plate = place(pid, x + 0.5, 0, edge + width * 0.5 * d, 90)
                for back in (-1, 1):
                    row = [plate] + [
                        place("61678", x + 0.5 + back, 3, edge + n * d, 90 * back)
                        for n in range(1, width)
                    ]
                    yield (
                        d,
                        row
                        + [
                            place(
                                "29119" if d > 0 else "29120",
                                x + 0.5,
                                0,
                                edge + width * d,
                                90 * back,
                            )
                        ],
                    )
                    yield (
                        d,
                        row
                        + [
                            place(
                                "61678", x + 0.5 + back, 3, edge + width * d, 90 * back
                            )
                        ],
                    )


def fill(parts, groups, target, view, allowed, deadline):
    covered = view(parts)
    options = []
    lo, hi = bounds(parts)
    for i, g in enumerate(groups):
        for side, row in spans(parts, g):
            if monotonic() > deadline:
                break
            if any(q.part not in allowed for q in row):
                continue
            mask = view(row) & ~covered
            if (mask & target).bit_count() < 30:
                continue
            if hits(make_pose(row), parts, lo, hi) or next(crossings(row), None):
                continue
            options.append(((i, side), row, mask))
    added = []
    used = set()

    def gain(entry):
        m = entry[-1] & ~covered
        return (m & target).bit_count() - 0.72 * (m & ~target).bit_count()

    while options:
        best = max(options, key=gain)
        if gain(best) < 20:
            break
        key, row, mask = best
        options = [o for o in options if o is not best]
        if key in used or added and hits(make_pose(row), added, *bounds(added)):
            continue
        added += row
        used.add(key)
        covered |= mask
    return parts + added, len(used)


def candidate(workshop, source, dest, photo):
    stock = getattr(workshop, "allowed_ids", None) or set()
    if not {"3565", "87087", "85861"} <= stock:
        return
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not path.is_file():
        return
    run = workshop.runner.run(path.read_text())
    if run.error or not run.build:
        return
    parts = instances(run.build)
    groups = list(mounts(parts))
    if (
        not 4 <= len(groups) <= 16
        or len({np.sign(parts[t - 1].matrix[0, 2]) for *_, t in groups}) != 2
    ):
        return
    camera = silhouette(parts, photo)
    if not camera:
        return
    target, view = camera
    deadline = monotonic() + 70
    aimed, angles = aim(parts, groups, target, view, deadline)
    # Re-register when the extensions of the fan have moved.
    target, view = silhouette(aimed, photo)
    filled, count = fill(aimed, groups, target, view, stock, deadline)
    if count and verify(
        workshop, dest, filled, {"rotations": angles, "extensions": count}
    ):
        return dest
    if angles and verify(
        workshop, dest.parent / "aim-fit", aimed, {"rotations": angles}
    ):
        return dest.parent / "aim-fit"


def extend(p):
    """Lengthen a swept beam by reweaving both plate courses and moving its complete tip."""
    state = p.copy()
    changes = []
    for _, _, b, t in list(mounts(p))[:16]:
        q = p[b]
        m = q.matrix
        if [v.part for v in p[t - 3 : t]] != ["61678", "11477", "3565"]:
            continue
        root = p[t - 3].xyz + m @ [-20, 40, 0]
        side = round(float((p[t - 1].xyz - root) @ m[:, 2]) / 20)
        origin = q.xyz + m @ [-geometry(q.part).high[0] + 10, 8, 0]
        span = round(float((root - origin) @ m[:, 0]) / 20 + 1.5)
        if span not in (4, 6, 8, 10):
            continue
        end = next((a for a in range(b, t) if p[a].part == "15068"), None)
        if end is None or abs(side) != 1 or end - b != (4 if span == 4 else 8):
            continue
        if any(v.part not in {"3023", "3710", "3666"} for v in p[b:end]):
            continue
        for n in (4, 2) if span >= 8 else (2,):
            layers = {
                6: [[6], [4, 2]],
                8: [[6, 2], [2, 6]],
                10: [[6, 4], [4, 6]],
                12: [[6, 6], [4, 4, 4]],
                14: [[6, 6, 2], [4, 6, 4]],
            }[span + n]
            plates = []
            for z in (0, side):
                for h, widths in enumerate(layers, 1):
                    start = 0
                    for a in widths:
                        plates.append(
                            replace(
                                q,
                                part={6: "3666", 4: "3710", 2: "3023"}[a],
                                xyz=origin
                                + m @ [20 * (start + (a - 1) / 2), -8 * h, 20 * z],
                            )
                        )
                        start += a
            extra = [
                replace(
                    q,
                    part="61678" if n == 4 else "11477",
                    xyz=root + m @ [(n - 2) * 10, -40 if n == 4 else -16, 20 * z],
                    matrix=m @ frame(yaw=-90)[1],
                )
                for z in (0, side)
            ]
            trial = (
                plates[: end - b]
                + p[end : t - 3]
                + [replace(v, xyz=v.xyz + 20 * n * m[:, 0]) for v in p[t - 3 : t]]
                + plates[end - b :]
                + extra
            )
            trial = [
                replace(q, xyz=q.xyz.round(4), matrix=q.matrix.round(6)) for q in trial
            ]
            rest = state[:b] + state[t:]
            if not hits(make_pose(trial), rest, *bounds(rest)) and not next(
                crossings(trial), None
            ):
                changes.append(n)
                state[b:t] = trial[: t - b]
                state.extend(trial[t - b :])
                break
    return state, changes


def longer_candidate(workshop, source, dest):
    stock = getattr(workshop, "allowed_ids", None) or set()
    if not {"3023", "3710", "3666", "61678", "11477", "3565"} <= stock:
        return
    run = workshop.runner.run((source / "build.py").read_text())
    if run.error or not run.build:
        return
    extended, changes = extend(instances(run.build))
    if changes and verify(workshop, dest, extended, {"extra_studs": changes}):
        return dest
