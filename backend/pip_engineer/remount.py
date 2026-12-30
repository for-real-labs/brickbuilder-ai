"""Fit tapered fans to a photograph by moving the pivots to other real studs."""

from dataclasses import dataclass, replace
from functools import lru_cache
from time import monotonic

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.render import projection, render

from .fanfit import hits, make_pose, neighbors
from .fit import reference, verify
from .frames import WORLD, frame
from .individual import match_plume, templates
from .infill import VIEW, bounds
from .sculpture import blade_layout
from .workshop import instances

SIZE = 224


@dataclass
class Mount:
    parent: int
    column: list
    pieces: list
    length: int
    side: int


def mounts(parts, pairs, models):
    """Ignore shared supports, foreign details, and nonstandard or tilted sockets."""
    graph = nx.Graph(pairs)
    arms, edges = neighbors(parts, pairs)
    found = {}
    for a, indices in arms.items():
        branch = [parts[i] for i in indices]
        match = match_plume(branch, models)
        if not match:
            continue
        length, side, origin = match
        pivot = parts[a]
        if not np.allclose(origin, pivot.xyz, atol=0.01) or pivot.matrix[2, 1] < 0.999:
            continue
        if (
            abs(branch[0].matrix[2, 1] - 1) > 0.001
            or branch[0].matrix[0, 0] * side > -0.25
        ):
            continue
        post = []
        j = a
        while parts[j].part == "4073" and len(post) < 12:
            post.append(j)
            below = set(graph[j]) - set(indices) - set(post)
            if len(below) != 1:
                break
            j = below.pop()
        if parts[j].part == "4073" or parts[j].matrix[2, 1] < 0.999:
            continue
        if any(
            graph.degree(i) != 2
            or not np.allclose(parts[i].xyz, pivot.xyz + [0, 0, k * 8], atol=0.01)
            for k, i in enumerate(post)
        ):
            continue
        if abs(parts[j].xyz[2] - pivot.xyz[2] - len(post) * 8) > 0.01:
            continue
        found[a] = Mount(j, post, indices, length, -side)
    for component in nx.connected_components(nx.Graph(edges)):
        if not 4 <= len(component) <= 8 or not component <= found.keys():
            continue
        if len({found[a].side for a in component}) != 1:
            continue
        order = sorted(component, key=lambda a: (parts[a].xyz[1], a))
        if abs(parts[order[0]].xyz[1] - parts[order[-1]].xyz[1]) < 100:
            continue
        yield {a: found[a] for a in order}


def hooked(model, side, length):
    """Reuse the short vane or use a long tapered shell with a hooked underside."""
    if length >= 10:
        shell = []

        def add(pid, color, pose):
            position, matrix = pose
            shell.append(
                replace(
                    model[0],
                    part=pid,
                    color=color,
                    xyz=np.array(position),
                    matrix=np.array(matrix),
                )
            )

        blade_layout(length, side, 1, 2, add, frame, WORLD, hooked=True)
        return shell
    return model


def rotate(model, side, angle):
    rotation = np.array(frame(pitch=90, yaw=-angle if side > 0 else 180 + angle)[1])
    return [replace(p, xyz=rotation @ p.xyz, matrix=rotation @ p.matrix) for p in model]


def pack(im):
    # Leave a border so translated pixels cannot wrap to the opposite edge.
    pixels = np.asarray(im.getchannel("A")) >= 128
    return int.from_bytes(
        np.packbits(np.pad(pixels, SIZE // 2), bitorder="little").tobytes(), "little"
    )


def translate(mask, dx, dy):
    delta = dy * 2 * SIZE + dx
    return mask << delta if delta >= 0 else mask >> (-delta)


def positions(parts, a, mount):
    base = parts[mount.parent]
    for stud in geometry(base.part).studs:
        if (base.matrix @ stud[3:])[2] > -0.999:
            continue
        xyz = base.xyz + base.matrix @ stud[:3]
        if (
            abs(xyz[0] - parts[a].xyz[0]) > 60.01
            or abs(xyz[1] - parts[a].xyz[1]) > 40.01
        ):
            continue
        for extra in (0, 1, 2):
            height = len(mount.column) + extra
            if height <= 12:
                yield xyz, height


@dataclass
class BranchScore:
    """Balance silhouette coverage against taper and spacing of adjacent tips."""

    canvas: int
    goal: int
    angle: int
    length: int
    above: int | None
    below: int | None

    def __call__(self, mask, angle, length):
        exposed = mask & ~self.canvas
        value = (
            (exposed & self.goal).bit_count()
            - 1.1 * (exposed & ~self.goal).bit_count()
            - 0.22 * (mask & self.canvas).bit_count()
        )
        value -= 12 * abs(angle - self.angle) + 50 * abs(length - self.length)
        if self.above is not None:
            value -= 6 * max(0, angle - self.above + 7)
        if self.below is not None:
            value -= 6 * max(0, self.below + 7 - angle)
        return value


def fit(workshop, parts, pairs, photo, seconds=18):
    target = reference(photo, SIZE)
    if target is None or not neighbors(parts, pairs)[0]:
        return parts, {}
    models = templates(workshop)
    fans = list(mounts(parts, pairs, models))
    if not fans:
        return parts, {}
    deadline = monotonic() + seconds
    arms = {a: m for fan in fans for a, m in fan.items()}
    moving = {i for m in arms.values() for i in m.column + m.pieces}
    fixed = [p for i, p in enumerate(parts) if i not in moving]
    kept = {a: [parts[i] for i in m.column[::-1] + m.pieces] for a, m in arms.items()}
    goal = pack(target)
    camera, scale, offset, *_ = projection(parts, VIEW, SIZE)

    def view(items):
        return pack(render(items, VIEW, SIZE, aa=1, framing=parts, bg=None, threads=1))

    permanent = view(fixed)
    images = {a: view(g) for a, g in kept.items()}
    angles = {}
    for a, m in arms.items():
        d = parts[m.pieces[0]].matrix[:, 0]
        angles[a] = round(np.degrees(np.arctan2(-d[1], abs(d[0]))))

    @lru_cache(maxsize=512)
    def template(side, length, angle):
        g = rotate(hooked(models[length, -side, 1], -side, length), side, angle)
        return g, view(g)

    changes = {}
    for fan in fans:
        keys = list(fan)
        side = fan[keys[0]].side
        # Estimate the leading angle from the outer edge of the reference.
        alpha = np.asarray(target.getchannel("A")) >= 128
        x, y, _ = camera @ parts[keys[0]].xyz * scale + offset
        rows, cols = np.where(alpha)
        lateral = side * (cols - x)
        reach = lateral.max(initial=0)
        if reach < SIZE * 0.12:
            continue
        upper = rows[lateral >= reach * 0.84].min()
        lead = np.clip(round(np.degrees(np.arctan2(y - upper, reach))) - 9, 12, 24)
        longest = max(m.length for m in fan.values())
        # Set the inner pair before the outer tips so they can trade room.
        order = [0, 1, 3, 2, *range(4, len(keys)), 0, 1, 2, 3]
        for k in order:
            if monotonic() >= deadline:
                break
            a = keys[k]
            m = fan[a]
            canvas = permanent
            occupied = list(fixed)
            for b, g in kept.items():
                if b != a:
                    canvas |= images[b]
                    occupied += g
            desired = int(lead) - 10 * k
            length_goal = max(6, longest - k)

            score = BranchScore(
                canvas,
                goal,
                desired,
                length_goal,
                angles[keys[k - 1]] if k else None,
                angles[keys[k + 1]] if k + 1 < len(keys) else None,
            )
            current = score(images[a], angles[a], m.length)
            if a not in changes:
                current -= 130
            choices = []
            for pos, height in positions(parts, a, m):
                origin = pos - [0, 0, height * 8]
                dx, dy = np.rint((camera @ origin)[:2] * scale).astype(int).tolist()
                if max(abs(dx), abs(dy)) >= SIZE // 2:
                    continue
                for length in (12, 10, 8, 6):
                    if abs(length - length_goal) > 2:
                        continue
                    for angle in range(desired - 18, desired + 19, 3):
                        if monotonic() >= deadline:
                            break
                        mask = translate(template(side, length, angle)[1], dx, dy)
                        value = (
                            score(mask, angle, length)
                            - 0.24 * abs(pos[1] - parts[a].xyz[1])
                            - 0.11 * abs(pos[0] - parts[a].xyz[0])
                        )
                        if value > current + 4:
                            choices.append((value, pos, height, length, angle, mask))
            lo, hi = bounds(occupied)
            for _, pos, height, length, angle, mask in sorted(
                choices, key=lambda row: -row[0]
            )[:150]:
                if monotonic() >= deadline:
                    break
                origin = pos - [0, 0, height * 8]
                post = [
                    replace(parts[a], xyz=pos - [0, 0, i * 8])
                    for i in range(1, height + 1)
                ]
                main = parts[m.pieces[0]]
                proposal = post + [
                    replace(
                        q,
                        section=main.section,
                        color=main.color if q.color == 1 else 379,
                        xyz=origin + q.xyz,
                    )
                    for q in template(side, length, angle)[0]
                ]
                if hits(make_pose(proposal), occupied, lo, hi):
                    continue
                images[a] = mask
                angles[a] = angle
                m.length = length
                kept[a] = proposal
                changes[a] = {
                    "stud": pos.tolist(),
                    "height": height,
                    "length": length,
                    "angle": angle,
                }
                break
    if not changes:
        return parts, {}
    return fixed + [p for g in kept.values() for p in g], changes


def candidate(workshop, source, dest, photo):
    import json

    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return None
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    trial, edits = fit(workshop, parts, pairs, photo)
    if edits and verify(
        workshop, dest, trial, {"source": source.name, "mounts": edits}
    ):
        return dest
    return None
