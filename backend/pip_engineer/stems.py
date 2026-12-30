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
