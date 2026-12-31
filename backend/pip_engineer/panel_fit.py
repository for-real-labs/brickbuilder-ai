"""Use neighboring tile rails as seats for a curved fairing around a molded panel."""

import json
from dataclasses import replace

from . import water
from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import bounds
from .surfaces import crossings
from .workshop import instances


def flanks(parts, shell):
    basis = shell.matrix
    rails = {}
    for i, p in enumerate(parts):
        if (
            p.part != "2431"
            or p.color != shell.color
            or abs(p.matrix[:, 0] @ basis[:, 2]) < 0.999
            or p.matrix[:, 1] @ basis[:, 1] < 0.999
        ):
            continue
        x, y, z = basis.T @ (p.xyz - shell.xyz)
        if (
            abs(abs(x) - 70) < 0.01
            and abs(y - 40) < 0.01
            and min(abs(z), abs(z + 80)) < 0.01
        ):
            rails[(1 if x > 0 else -1, round(z))] = i
    if len(rails) == 4 and len({parts[i].section for i in rails.values()}) == 1:
        return rails


def fairing(tile, basis, center, side, lift):
    def at(pid, x, h, z, yaw=0):
        return replace(
            tile,
            part=pid,
            xyz=center + basis @ [side * x * 20, -8 * h, 20 * z],
            matrix=basis @ frame(yaw=yaw)[1],
        )

    items = [at("3460", 0, h, 0, 90) for h in range(1, lift)]
    items.append(at("3034", 0.5, lift, 0, 90))
    for x in (0, 1):
        items.extend(
            [at("50950", x, lift + 3, 2.5), at("50950", x, lift + 3, -2.5, 180)]
        )
    return items + [at("3022", 0.5, lift + 1, 0), at("3068b", 0.5, lift + 2, 0)]


def curve(parts, shell):
    rails = flanks(parts, shell)
    group = [p for p in parts if p.section == shell.section]
    if not rails or sorted(p.part for p in group) != ["3001", "45705"]:
        return parts
    basis = shell.matrix
    fixed = [p for p in parts if p.section != shell.section]
    shift = [replace(q, xyz=q.xyz + 40 * basis[:, 2]) for q in group]
    if not hits(make_pose(shift), fixed, *bounds(fixed)):
        group = shift
    rest = [
        p
        for i, p in enumerate(parts)
        if p.section != shell.section and i not in rails.values()
    ] + group
    for side in (-1, 1):
        tile = parts[rails[side, 0]]
        center = tile.xyz + basis @ [0, 8, -40]
        lo, hi = bounds(rest)
        for lift in range(3, 9):
            items = fairing(tile, basis, center, side, lift)
            if not next(crossings(items), None) and not hits(
                make_pose(items), rest, lo, hi
            ):
                rest.extend(items)
                break
        else:
            return parts
    return rest


def candidate(workshop, source, dest):
    stock = json.loads((source / "parts.json").read_text())
    if "45705" not in stock["counts"] and "2577" not in stock["counts"]:
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    trial = water.rebuild(parts, stock["joints"], preserve=True)
    for shell in trial:
        if shell.part == "45705":
            shaped = curve(trial, shell)
            if shaped is not trial:
                trial = shaped
                break
    if trial is not parts and verify(workshop, dest, trial, {"surface_fit": True}):
        return dest
