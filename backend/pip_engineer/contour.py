"""Sculpt alternative rounded surfaces at the mounts of existing assemblies."""

import json
from collections import Counter
from dataclasses import replace

import numpy as np

from .accents import branches
from .frames import frame
from .individual import match_plume, templates
from .points import points
from .sculpture import blade_layout
from .surfaces import crossings


def fans(workshop, parts, pairs):
    groups = branches(parts, pairs)
    if not groups:
        return parts, []
    models = templates(workshop)
    trial = list(parts)
    changes = []
    for a, g in list(groups.items())[:32]:
        if any(trial[i] is None for i in g):
            continue
        group = [parts[i] for i in sorted(g)]
        matched = match_plume(group, models)
        if not matched or matched[0] < 10:
            continue
        n, s, origin = matched
        root = group[0]
        edge = next((p.color for p in group if p.color != root.color), root.color)
        rest = [p for i, p in enumerate(trial) if p is not None and i not in g]
        for offset in (0, 3, -3, 6, -6, 9, -9):
            basis = root.matrix @ np.array(frame(yaw=offset)[1])
            change = []

            def place(
                pid, color, local, root=root, origin=origin, basis=basis, change=change
            ):
                pos, matrix = local
                change.append(
                    replace(
                        root,
                        part=pid,
                        color=color,
                        xyz=origin + basis @ pos,
                        matrix=basis @ matrix,
                    )
                )

            blade_layout(n, s, root.color, edge, place, frame, frame())
            if (
                next(crossings(change + rest, set(range(len(change)))), None)
                is not None
            ):
                continue
            changes.append((a, n, offset))
            for i in g:
                trial[i] = None
            trial.extend(change)
            break
    return [p for p in trial if p is not None], changes


def arch(parts, root, cluster):
    """Span seven parallel plates with two three-stud curves and a tiled ridge."""
    for z in range(-60, 61, 20):
        i = cluster.get((0, 0, z))
        if (
            i is None
            or parts[i].part != "3710"
            or not np.allclose(parts[i].matrix, root.matrix)
        ):
            return None
    covering = {(x, 0, z): "15068" for x in (-20, 20) for z in (-50, -10, 30)}
    covering.update({(x, 0, 60): "54200" for x in (-30, -10, 10, 30)})
    if any(
        pos not in cluster or parts[cluster[pos]].part != pid
        for pos, pid in covering.items()
    ):
        return None
    remove = {cluster[pos] for pos in covering}
    rest = [p for i, p in enumerate(parts) if i not in remove]
    change = [
        replace(
            root,
            part="50950",
            xyz=root.xyz + root.matrix @ [x, -24, z],
            matrix=root.matrix @ np.array(frame(yaw=180 if z > 0 else 0)[1]),
        )
        for x in (-30, -10, 10, 30)
        for z in (-40, 40)
    ]
    change.extend(
        replace(
            root,
            part="2431" if h == 24 else "3710",
            xyz=root.xyz + root.matrix @ [0, -h, 0],
        )
        for h in (8, 16, 24)
    )
    if next(crossings(change + rest, set(range(len(change)))), None) is None:
        return rest + change
    return None


def rounded_cap(parts):
    """Find a three-row stepped cap and bridge the step with a curved roof."""
    for root in parts:
        if root.part != "3710":
            continue
        cluster = {
            tuple(np.round(root.matrix.T @ (p.xyz - root.xyz), 2)): i
            for i, p in enumerate(parts)
            if p.section == root.section and p.color == root.color
        }

        roof = arch(parts, root, cluster)
        if roof:
            return roof, root.section

        def matches(pid, x, y, z, cluster=cluster):
            i = cluster.get((x, y, z))
            return i is not None and parts[i].part == pid

        if not all(matches("3710", 0, 0, z) for z in (20, 40)):
            continue
        if not all(
            matches("15068", x, 0, 10) and matches("3069b", x, -8, 40)
            for x in (-20, 20)
        ):
            continue
        if not all(matches("54200", x, 24, -20) for x in (-30, -10, 10, 30)):
            continue
        remove = {cluster[x, y, z] for x in (-20, 20) for y, z in ((0, 10), (-8, 40))}
        remove.update(cluster[x, 24, -20] for x in (-30, -10, 10, 30))
        change = [
            replace(root, xyz=root.xyz + root.matrix @ [0, h, -20]) for h in (16, 8, 0)
        ]
        for x in (-20, 20):
            for z, yaw in ((-10, 0), (30, 180)):
                change.append(
                    replace(
                        root,
                        part="15068",
                        xyz=root.xyz + root.matrix @ [x, 0, z],
                        matrix=root.matrix @ np.array(frame(yaw=yaw)[1]),
                    )
                )
        rest = [p for i, p in enumerate(parts) if i not in remove]
        if next(crossings(change + rest, set(range(len(change)))), None) is None:
            return rest + change, root.section
    return parts, None


def patches(parts):
    """Add a lighter curved surround to a round inset if matching tiles allow it."""
    hues = Counter(p.color for p in parts)
    trial = list(parts)
    changes = []
    for eye in parts:
        if eye.part != "4073" or eye.color != 0 or eye.matrix[2, 1] < 0.999:
            continue
        nearby = {}
        for i, p in enumerate(parts):
            if np.linalg.norm(p.xyz - eye.xyz) < 90:
                nearby[tuple(np.rint(eye.matrix.T @ (p.xyz - eye.xyz)).astype(int))] = i

        def get(x, y, z, nearby=nearby):
            i = nearby.get((x, y, z))
            return parts[i] if i is not None else None

        cap = get(0, -8, 0)
        if cap is None or cap.part != "98138" or cap.color != 0:
            continue
        for side in (-1, 1):
            tiles = [get(k * side, 0, 0) for k in (20, 40)]
            if (
                any(p is None or p.part != "3070b" for p in tiles)
                or tiles[0].color != tiles[1].color
            ):
                continue
            base = tiles[0].color
            # Restrict highlights to related hues already prominent in this build.
            palette = {
                272: (321, 1, 322),
                1: (322, 323),
                288: (2, 6),
                320: (4,),
                70: (28, 19),
                72: (71,),
            }
            highlight = next((c for c in palette.get(base, ()) if hues[c] >= 10), None)
            if highlight is None or tiles[0].section != tiles[1].section:
                continue
            change = replace(
                tiles[0],
                part="11477",
                color=highlight,
                xyz=eye.xyz + eye.matrix @ [30 * side, 8, 0],
                matrix=eye.matrix @ np.array(frame(yaw=-90 * side)[1]),
            )
            idx = nearby[20 * side, 0, 0]
            other = nearby[40 * side, 0, 0]
            trial[idx] = change
            trial[other] = None
            trial[nearby[0, 0, 0]] = replace(eye, color=highlight)
            for i in nearby.values():
                p = trial[i]
                if (
                    p is not None
                    and p.section == tiles[0].section
                    and p.part == "3070b"
                    and p.color == base
                ):
                    trial[i] = replace(p, color=highlight)
            changes.append(eye.section)
            break
    return [p for p in trial if p is not None], changes


def add_candidate(workshop, source, dest):
    """Try one additional surface treatment in the same photo comparison."""
    from .fit import verify
    from .workshop import instances

    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return None
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    original = instances(result.build)
    trial, edits = fans(workshop, original, pairs)
    trial, cap = rounded_cap(trial)
    trial, insets = patches(trial)
    trial, tips = points(trial)
    if not (edits or cap or insets or tips):
        return None
    if verify(
        workshop,
        dest,
        trial,
        {
            "source": source.name,
            "blades": edits,
            "cap": cap,
            "insets": insets,
            "tips": tips,
        },
    ):
        return dest
    # Deeper vanes can trap an otherwise accessible stud. Keep independent
    # surface edits eligible only after a complete new instruction replay.
    if edits and (cap or insets or tips):
        simple, cap = rounded_cap(original)
        simple, insets = patches(simple)
        simple, tips = points(simple)
        fallback = dest.with_name(dest.name + "-local")
        if (cap or insets or tips) and verify(
            workshop,
            fallback,
            simple,
            {
                "source": source.name,
                "blades": [],
                "cap": cap,
                "insets": insets,
                "tips": tips,
            },
        ):
            return fallback
    return None
