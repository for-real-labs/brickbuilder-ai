"""Match rigid round-stem templates and transfer their existing end attachments."""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from .surfaces import crossings
from .workshop import instances


def stalks(workshop, parts):
    sections = defaultdict(list)
    for i, p in enumerate(parts):
        sections[p.section].append(i)
    trial = list(parts)
    edits = []
    for indices in sections.values():
        names = [parts[i].part for i in indices]
        if "35480" not in names or names.count("3937") != 2:
            continue
        rise = names.index("35480")
        if (
            names[rise + 1 : rise + 3] != ["3937", "3938"]
            or "3937" not in names[rise + 3 :]
        ):
            continue
        reach = names.index("3937", rise + 3) - rise - 3
        if not (2 <= rise <= 48 and 1 <= reach <= 48):
            continue
        first = parts[indices[0]]
        original = workshop.runner.run(f"bend(0,0,0,{rise},{reach},0)")
        if original.error or not original.build:
            continue
        old = instances(original.build)
        if names[: len(old)] != [p.part for p in old]:
            continue
        origin = first.xyz - first.matrix @ old[0].xyz
        if any(
            not np.allclose(parts[i].xyz, origin + first.matrix @ p.xyz, atol=0.01)
            or not np.allclose(parts[i].matrix, first.matrix @ p.matrix, atol=0.0001)
            for i, p in zip(indices, old)
        ):
            continue
        result = workshop.runner.run("sweep(0,0,0,0)")
        if result.error or not result.build:
            continue
        template = instances(result.build)
        end = parts[indices[len(old) - 1]]
        candidates = []
        for n in range(max(1, rise - 3), rise + 1):
            start = parts[indices[n - 1]].xyz
            group = [
                replace(
                    first,
                    part=p.part,
                    xyz=start + first.matrix @ p.xyz,
                    matrix=first.matrix @ p.matrix,
                )
                for p in template
            ]
            rotation = group[-1].matrix @ end.matrix.T
            displacement = group[-1].xyz - end.xyz
            top = group[-1].xyz
            for i in indices[len(old) :]:
                p = parts[i]
                group.append(
                    replace(
                        p,
                        xyz=top + rotation @ (p.xyz - end.xyz),
                        matrix=rotation @ p.matrix,
                    )
                )
            candidates.append((np.linalg.norm(displacement), n, group))
        # Preserve the straight run if it still fits under the new curve.
        for _, n, group in sorted(candidates, key=lambda row: (row[1] != rise, row[0])):
            remove = set(indices[n:])
            rest = [p for i, p in enumerate(trial) if i not in remove and p is not None]
            if (
                next(crossings(group), None) is not None
                or next(crossings(group + rest, set(range(len(group)))), None)
                is not None
            ):
                continue
            for i in remove:
                trial[i] = None
            trial.extend(group)
            edits.append([first.section, n])
            break
    return [p for p in trial if p is not None], edits


def curve_columns(workshop, parts):
    """Bend a tall straight round stem, keeping its entire cap on the last stud."""
    from .frames import frame

    groups = defaultdict(list)
    for i, p in enumerate(parts):
        groups[p.section].append(i)
    for indices in groups.values():
        start = parts[indices[0]]
        if start.part != "3062b" or not np.allclose(start.matrix[:, 1], (0, 1, 0)):
            continue
        rise = 0
        for i in indices:
            p = parts[i]
            if (
                p.part != "3062b"
                or p.color != start.color
                or not np.allclose(p.xyz, start.xyz - [0, 24 * rise, 0])
            ):
                break
            rise += 1
        if not 11 <= rise <= 48 or not 3 <= len(indices) - rise <= 24:
            continue
        cap = parts[indices[rise]]
        if cap.part != "4032a" or not np.allclose(
            cap.xyz, parts[indices[rise - 1]].xyz - [0, 8, 0]
        ):
            continue
        model = workshop.runner.run("sweep(0,0,0,0)")
        if model.error or not model.build:
            continue
        elbow = instances(model.build)
        for drop in (8, 7, 6, 5):
            n = rise - drop
            origin = parts[indices[n - 1]].xyz
            remove = set(indices[n:])
            rest = [p for i, p in enumerate(parts) if i not in remove]
            basis = start.matrix
            curved = [
                replace(
                    start,
                    part=p.part,
                    xyz=origin + basis @ p.xyz,
                    matrix=basis @ p.matrix,
                )
                for p in elbow
            ]
            end = curved[-1]
            rot = end.matrix @ frame(yaw=-90)[1] @ start.matrix.T
            joint = parts[indices[rise - 1]].xyz
            for i in indices[rise:]:
                p = parts[i]
                curved.append(
                    replace(
                        p, xyz=end.xyz + rot @ (p.xyz - joint), matrix=rot @ p.matrix
                    )
                )
            if next(crossings(curved), None) is not None:
                continue
            touched = set(range(len(curved)))
            conflicts = {i - len(curved) for i, _ in crossings(curved + rest, touched)}
            if conflicts:
                reduced = clip_tip(rest, conflicts)
                if (
                    not reduced
                    or next(crossings(curved + reduced, touched), None) is not None
                ):
                    continue
                rest = reduced
            return rest + curved, {
                "stem": start.section,
                "drop": drop,
                "trimmed": bool(conflicts),
            }
    return parts, None


def clip_tip(parts, conflicts):
    """Shorten a neighboring cone-tipped stalk by up to three round bricks."""
    p = parts[min(conflicts)]
    if any(
        parts[i].section != p.section
        or parts[i].part not in {"3062b", "59900"}
        or not np.allclose(parts[i].xyz[[0, 2]], p.xyz[[0, 2]])
        for i in conflicts
    ):
        return None
    column = sorted(
        (
            i
            for i, q in enumerate(parts)
            if q.section == p.section and np.allclose(q.xyz[[0, 2]], p.xyz[[0, 2]])
        ),
        key=lambda i: parts[i].xyz[1],
    )
    tip = parts[column[0]]
    if tip.part != "59900" or not np.allclose(tip.matrix[:, 1], (0, 1, 0)):
        return None
    n = max(column.index(i) for i in conflicts) + 1
    if n > 3 or n + 1 >= len(column):
        return None
    if any(
        parts[i].part != "3062b"
        or not np.allclose(parts[i].xyz, tip.xyz + [0, k * 24, 0])
        for k, i in enumerate(column[1 : n + 2], 1)
    ):
        return None
    remove = set(column[1 : n + 1])
    return [
        replace(q, xyz=q.xyz + [0, n * 24, 0]) if q is tip else q
        for i, q in enumerate(parts)
        if i not in remove
    ]
