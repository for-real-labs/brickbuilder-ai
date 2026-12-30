"""Offer mechanically checked alternatives for the skin of a validated design."""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from .fit import pivot_groups, turn, verify
from .individual import templates, variants
from .relief import relief
from .sculpture import cover_layout
from .surfaces import crossings
from .workshop import instances


def panels(parts):
    """Find broad, aligned sheets faced with a removable layer of curved strips."""
    sheets = defaultdict(dict)
    for i, p in enumerate(parts):
        if p.part not in ("3666", "3460"):
            continue
        # Group in the sheet's local frame. Ignore the order of the placements.
        x, y, z = p.matrix.T @ p.xyz
        key = (p.color, tuple(p.matrix.round(4).flat), round(x, 2), round(y, 2))
        sheets[key][round(z, 2)] = i
    for rows in sheets.values():
        if len(rows) < 8:
            continue
        for edge in sorted(rows, reverse=True):
            if not all(round(edge - 20 * j, 2) in rows for j in range(8)):
                continue
            base = parts[rows[edge]]
            skin = set()
            for i, p in enumerate(parts):
                if p.color != base.color or p.part not in {
                    "93273",
                    "11477",
                    "54200",
                    "3020",
                    "3710",
                    "3023",
                }:
                    continue
                if not np.allclose(p.matrix[:, 1], base.matrix[:, 1]):
                    continue
                x, y, z = base.matrix.T @ (p.xyz - base.xyz)
                if abs(x) <= 50.01 and -160.01 <= z <= 0.01 and -24.01 <= y <= 0.01:
                    skin.add(i)
            if sum(parts[i].part == "93273" for i in skin) >= 4:
                yield base, skin
                break


def shell(base, wide=False, angle=0, lift=0, overhang=2):
    """Build a paired, ten-stud tapered cover with an optional round plate pivot."""
    result = []
    origin = base.xyz + base.matrix @ np.array([0.0, 0.0, overhang * 20.0])

    def add(pid, x, z, h, vertical=False):
        matrix = base.matrix
        if vertical:
            matrix = matrix @ np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
        result.append(
            replace(
                base,
                part=pid,
                section=base.section + " cover",
                xyz=origin + base.matrix @ np.array([20 * x, -8 * h, 20 * z]),
                matrix=matrix,
            )
        )

    if angle and lift < 1:
        raise ValueError("A rotating cover requires a pivot")
    for i in range(lift):
        add("4073", -0.5, -4, i + 1)
    for pid, dx, h, dz, yaw in cover_layout(wide):
        add(pid, dx, dz, lift + h, vertical=yaw == 90)
    if angle:
        add("3020", 0, -0.5, lift + 5)
        result = turn(result, lift - 1, range(lift, len(result)), angle)
        # Fair both sides of the pedestal with curved strips fixed to the sheet.
        for x in (-2.5, -1.5, 1.5, 2.5):
            for z in (-1.5, -5.5):
                add("93273", x, z - overhang, 0)
    return result


def rims(workshop, parts, pairs):
    """Swap in curved rims on shorter repeated projections. Preserve the longest tips."""
    groups = []
    for a, g in pivot_groups(parts, pairs):
        if any(parts[i].part in ("43710", "43711") for i in g):
            groups.append((a, g))
    if len(groups) < 3:
        return parts, []
    models = templates(workshop)
    trial = list(parts)
    changed = []
    for a, g in groups[:20]:
        group = [parts[i] for i in sorted(g)]
        length = next(
            (
                k
                for (k, _, curved), model in models.items()
                if not curved and [p.part for p in model] == [p.part for p in group]
            ),
            None,
        )
        if not length or length == 12 or any(trial[i] is None for i in g):
            continue
        for params, mod in sorted(
            variants(group, models), key=lambda row: abs(row[0][1])
        ):
            if params[0] != length or not params[2] or abs(params[1]) > 12:
                continue
            rest = [p for i, p in enumerate(trial) if p is not None and i not in g]
            if next(crossings(mod + rest, set(range(len(mod)))), None) is None:
                changed.append((a, params))
                for i in g:
                    trial[i] = None
                trial.extend(mod)
                break
    return [p for p in trial if p is not None], changed


def covers(parts):
    eligible = next(panels(parts), None)
    if not eligible:
        return
    base, skin = eligible
    rest = [p for i, p in enumerate(parts) if i not in skin]
    for name, options in [
        ("broad", [{"wide": True}, {"wide": False}]),
        (
            "swept",
            [
                {"angle": a, "lift": n, "overhang": d}
                for d in (1, 2)
                for n in (2, 3, 4)
                for a in (12, -12)
            ],
        ),
    ]:
        for config in options:
            top = shell(base, **config)
            if next(crossings(top), None) is not None:
                continue
            if next(crossings(top + rest, set(range(len(top)))), None) is None:
                yield name, rest + top, config
                break


def finishes(workshop, folder):
    """Read a validated script and propose alternative treatments of its surfaces."""
    import json

    source = folder / ("seated.py" if (folder / "seated.py").exists() else "build.py")
    result = workshop.runner.run(source.read_text())
    if result.error or not result.build:
        return []
    parts = instances(result.build)
    pairs = json.loads((folder / "parts.json").read_text())["joints"]
    moved, edits = rims(workshop, parts, pairs)
    choices = []
    selected, details = parts, {}
    for name, group, config in covers(moved):
        dest = folder / name
        if verify(workshop, dest, group, {"cover": config, "rims": edits}):
            choices.append(dest)
            selected, details = group, {"cover": config, "rims": edits}
    if not choices and edits:
        dest = folder / "rims"
        if verify(workshop, dest, moved, {"rims": edits}):
            choices.append(dest)
            selected, details = moved, {"rims": edits}
    raised = relief(selected)
    if len(raised) > len(selected):
        dest = folder / "relief"
        if verify(
            workshop,
            dest,
            raised,
            {**details, "raised_parts": len(raised) - len(selected)},
        ):
            choices.append(dest)
    return choices
