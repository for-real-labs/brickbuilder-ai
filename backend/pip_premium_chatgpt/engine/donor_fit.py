"""Reuse an offered hinge's clocking on an entire named section."""

import json
from dataclasses import replace

import numpy as np

from . import assemblies, connector_fit, parts, physical

BEARINGS = {"3937": "3938", "60471": "44567b", "48336": "60470a"}


def offered(root):
    path = root / "assembly-options.json"
    if not path.is_file():
        return []
    found = {}
    for item in json.loads(path.read_text())[:8]:
        if not item.get("ids") or item["ids"][0] not in BEARINGS:
            continue
        try:
            module = assemblies.resolve(item["key"])
            host, _leaf = receiver(module)
        except (KeyError, ValueError, OSError):
            continue
        found.setdefault(host.part, module)
    return list(found.values())


def receiver(module):
    host = module.pieces[0]
    for leaf in module.pieces[module.roots : module.roots + module.leaves]:
        if (
            BEARINGS.get(host.part) == leaf.part
            and np.linalg.norm(leaf.xyz - host.xyz) < 65
        ):
            return host, leaf
    raise ValueError("Unsupported donor bearing")


def sites(model, sockets=False):
    for p in model:
        spec = parts.profile(p.part)
        for pt in spec.sockets if sockets else spec.studs:
            normal = -p.matrix[:, 1] if sockets else p.matrix @ pt[3:]
            if np.array_equal(normal, physical.UP):
                yield physical.joint(p.xyz + p.matrix @ pt[:3])


def seat_pairs(points, heading):
    delta = parts.rotation(heading)[:, 0] * 10
    for p in points:
        if tuple(p + 2 * delta) in points:
            yield tuple(p + delta)


def choices(model, load, module):
    """Rank nearby stud pairs by displacement of the original load."""
    host, leaf = receiver(module)
    ids = set(load.ids)
    if len(ids) > 160 or ids != {
        i for i, p in enumerate(model) if p.section == load.label
    }:
        return
    core = [p for i, p in enumerate(model) if i not in ids]
    group = [model[i] for i in load.ids]
    exposed = set(sites(core)) - set(sites(core, True))
    bottom = set(sites(group, True)) - set(sites(group))
    if not bottom & exposed:
        return
    center = np.mean(sorted(bottom & exposed), axis=0)
    heading = next(
        (d for d in "BFLR" if np.allclose(host.matrix, parts.rotation(d))), None
    )
    if not heading:
        return

    def near(points, d):
        return sorted(
            seat_pairs(points, d), key=lambda p: (np.linalg.norm(center - p), p)
        )[:8]

    sample = np.array([p.xyz for p in group])
    variants = []
    for seat in near(exposed, heading):
        if np.linalg.norm(center - seat) > 55 or abs(center[1] - seat[1]) > 8:
            continue
        origin = np.array(seat) - [0, parts.profile(host.part).sockets[0][1], 0]
        fixed = replace(host, xyz=origin, section="Mount / " + load.label)
        pivot = replace(leaf, xyz=origin + leaf.xyz - host.xyz, section=fixed.section)
        alternate = next(
            (
                pair
                for pair in connector_fit.rotations(fixed, pivot, 12)
                if abs(pair[0][1] - pair[0][0]) >= 10
            ),
            None,
        )
        if not alternate:
            continue
        angles, other = alternate
        for yaw in "BFLR":
            for anchor in near(bottom, yaw):
                poses = [
                    (fixed, p, np.array(anchor), p.matrix @ parts.rotation(yaw).T)
                    for p in (pivot, other)
                ]
                shift = np.linalg.norm(
                    (sample - anchor) @ poses[0][3].T + pivot.xyz - sample, axis=1
                )
                if shift.max() <= 80 and shift.mean() <= 56:
                    variants.append(
                        (
                            shift.mean() + 0.1 * np.linalg.norm(center - seat),
                            (leaf.part, angles, poses),
                        )
                    )
    for _, choice in sorted(variants, key=lambda x: x[0])[:4]:
        yield choice
