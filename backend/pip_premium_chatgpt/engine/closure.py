"""Check the mating edge of a hinged cover. Re-seat a stepped shell on a level frame."""

from collections import Counter
from dataclasses import replace

import numpy as np

from . import connector_fit, contact, parts, physical
from .build import Plan


def neutral(model, mounts, ids):
    i = next(iter(mounts))
    base = model[mounts[i]]
    if any(
        model[j].part != "3937" or not np.allclose(model[j].matrix, np.eye(3))
        for j in mounts.values()
    ):
        return
    flat = model.copy()
    for k, p in zip(
        ids,
        connector_fit.move(
            [model[k] for k in ids], model[i].xyz, base.xyz, model[i].matrix.T
        ),
        strict=True,
    ):
        flat[k] = p
    return flat


def rim(model, moving, host):
    """Stud centers on the stationary tiled rim at the bearing's foot."""
    y = host.xyz[1] + 24
    tiles = {}
    for i, p in enumerate(model):
        if i in moving or p.part not in parts.RECT["tile"] or abs(p.xyz[1] - y) > 0.01:
            continue
        for s in parts.profile(p.part).sockets:
            x, _, z = p.xyz + p.matrix @ s
            tiles[round(x / 20), round(z / 20)] = p.color
    if not tiles:
        return
    left = min(x for x, z in tiles)
    right = max(x for x, z in tiles)
    front = max(z for x, z in tiles)
    rear = round(host.xyz[2] / 20) + 1
    if not (6 <= right - left + 1 <= 48 and 7 <= front - rear + 1 <= 40):
        return
    if any((x, front) not in tiles for x in range(left, right + 1)):
        return
    if any((x, z) not in tiles for x in (left, right) for z in range(rear + 3, front)):
        return
    return left, right, rear, front, round(-y / 8), tiles[left, front]


def seams(flat, moving, frame):
    """Require actual bottom sockets along the full front and both side contact rails."""
    left, right, rear, front, level, _ = frame
    edge = {(x, front) for x in range(left, right + 1)}
    edge.update((x, z) for x in (left, right) for z in range(rear + 3, front))
    for i in moving:
        p = flat[i]
        if not np.allclose(p.matrix[:, 1], [0, 1, 0]):
            continue
        for s in parts.profile(p.part).sockets:
            x, y, z = p.xyz + p.matrix @ s
            if (
                abs(y + level * 8) < 0.01
                and abs(x - 20 * round(x / 20)) < 0.01
                and abs(z - 20 * round(z / 20)) < 0.01
            ):
                edge.discard((round(x / 20), round(z / 20)))
    return not edge


def frame_parts(frame, top, color, hosts):
    left, right, rear, front, level, trim = frame
    width = right - left + 1
    depth = front - rear + 1
    bearing = level + 3
    height = top - bearing
    cmd = [["section", "Level cover frame"]]

    def box(x, z, y, w, d, h, c):
        cmd.append(["box", x, z, y, w, d, h, c])

    box(left, rear - 1, bearing, width, 3, 2, trim)
    box(left, rear, bearing + 2, width, 2, height - 2, color)
    for x in (left, right - 1):
        box(x, rear + 2, bearing, 2, depth - 4, height, color)
    for x in (left, right):
        box(x, rear + 3, level, 1, depth - 5, 3, trim)
        # Leave a plate of clearance above the untiled corners.
        box(x, rear, level + 1, 1, 3, 2, trim)
    box(left, front - 1, level, width, 2, 3, trim)
    box(left, front - 1, bearing, width, 2, height, color)
    box(left, rear, top, width, depth, 1, trim)
    for host in hosts:
        x = round((host.xyz[0] - 10) / 20)
        if left <= x < right:
            cmd.append(["paint", x, front, bearing, 2, 1, height, trim])
    return Plan(cmd).compile()[0]


def rebuild(draft):
    """Retain the source crown above a dense horizontal seam. Verify both end states."""
    from . import section_motion as sm

    model = draft.parts
    transfer = draft.report.get("payload_transfer")
    if not transfer:
        return
    graph = physical.analyze(model, planning=False)[3]
    for mounts, ids in sm.bearing_groups(
        model, sm.pairs_of(model, draft.report, graph), graph
    ):
        if len(ids) - len(mounts) != transfer["pieces"]:
            continue
        flat = neutral(model, mounts, ids)
        if not flat:
            continue
        hosts = [model[j] for j in mounts.values()]
        frame = rim(flat, set(ids), hosts[0])
        if not frame or seams(flat, ids, frame):
            continue
        left, right, rear, front, level, trim = frame
        _, high = contact.envelopes(flat)
        # Only replace the lower shell of a terminal, independently moving group.
        if set(ids) != set(range(len(model) - len(ids), len(model))):
            continue
        fixed = flat[: len(model) - len(ids)] + [flat[k] for k in sorted(mounts)]
        if any(fixed[k].part != "3938" for k in mounts):
            continue
        lo, _ = contact.envelopes(fixed)
        top = max(level + 7, int(np.ceil(-lo[:, 1].min() / 8)) + 1)
        if top > level + 30:
            continue
        planes = Counter(
            round(high[i, 1]) for i in ids for _ in parts.profile(flat[i].part).sockets
        )
        width = right - left + 1
        for plane in sorted(
            (y for y, n in planes.items() if n >= width * (front - rear + 1) * 0.55),
            reverse=True,
        )[:3]:
            crown = [flat[i] for i in ids if high[i, 1] <= plane + 0.01]
            if len(crown) < len(ids) * 0.35:
                continue
            low, hi = contact.envelopes(crown)
            if abs(hi[:, 0].max() - low[:, 0].min() - 20 * width) > 0.1:
                continue
            if hi[:, 2].max() - low[:, 2].min() > 20 * (front - rear + 1):
                continue
            color = Counter(p.color for p in crown if p.color != trim).most_common(1)
            for height in (top, top + 1, top + 2):
                shift = np.array(
                    [
                        left * 20 - 10 - low[:, 0].min(),
                        -8 * (height + 1) - plane,
                        front * 20 + 10 - hi[:, 2].max(),
                    ]
                ).round()
                frame_group = frame_parts(
                    frame, height, color[0][0] if color else trim, hosts
                )
                closed = (
                    fixed + frame_group + [replace(p, xyz=p.xyz + shift) for p in crown]
                )
                if len(closed) > min(8000, len(model) * 1.15):
                    continue
                moving = sorted(list(mounts) + list(range(len(fixed), len(closed))))
                if not seams(closed, moving, frame) or not sm.checked(
                    closed, set(moving), mounts
                ):
                    continue
                angle = max(transfer["tested_angles"])
                leaf = parts.pivot_lid(hosts[0], angle)
                opened = closed.copy()
                for k, p in zip(
                    moving,
                    connector_fit.move(
                        [closed[k] for k in moving], hosts[0].xyz, leaf.xyz, leaf.matrix
                    ),
                    strict=True,
                ):
                    opened[k] = p
                check = sm.checked(opened, set(moving), mounts)
                if not check:
                    continue
                samples = sm.sampled_path(closed, moving, mounts, opened)
                if samples < 0:
                    continue
                report, order = check
                report["payload_transfer"] = {
                    **transfer,
                    "degrees": angle,
                    "tested_angles": [0, angle],
                    "pieces": len(moving) - len(mounts),
                    "retained_crown": len(crown),
                    "replaced": transfer["pieces"] - len(crown),
                    "frame": len(frame_group),
                    "samples": samples,
                }
                return replace(
                    draft, parts=opened, raw=opened, report=report, order=order
                )
