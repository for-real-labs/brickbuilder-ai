"""Recover disconnected payloads before asking the designer to redraw them."""

from dataclasses import replace

import numpy as np

from . import parts, physical
from . import section_motion as sm
from .ldraw import Instance


def offsets(model, group, socket, frame, origin):
    """Match exposed sockets on the load to at least two studs on the spindle."""
    holes, pins = set(), set()
    for k in group:
        if k == socket:
            continue
        p = model[k]
        if not np.array_equal(p.matrix[:, 1], frame[:, 1]):
            return []
        spec = parts.profile(p.part)
        holes.update(physical.joint(p.xyz + p.matrix @ r) for r in spec.sockets)
        pins.update(physical.joint(p.xyz + p.matrix @ r[:3]) for r in spec.studs)
    seats = holes - pins
    studs = [frame @ s[:3] for s in parts.profile("3679").studs]
    centers = {tuple(pt - s) for pt in seats for s in studs}
    candidates = []
    for c in centers:
        shift = origin - c
        if np.linalg.norm(shift) > 40:
            continue
        matches = sum(tuple(c + s) in seats for s in studs)
        if matches >= 2:
            candidates.append((np.linalg.norm(shift), -matches, tuple(shift)))
    return [np.array(t) for _, _, t in sorted(candidates)]


def reconnect(draft):
    """Seat an intact socket assembly first. If it faces out instead of in,
    preserve its geometry with a side-stud bracket and a rotating bearing.
    """
    model = draft.parts
    if not 2 <= draft.report.get("components", 0) <= 5 or len(model) > 1200:
        return draft
    _, groups, _, _ = physical.analyze(model, planning=False)
    hosts = {e[1] for e in draft.report["errors"] if e[0] == "unseated_ball"}
    if not hosts or not hosts <= set(groups[0]) or len(hosts) != len(groups) - 1:
        return draft
    matches = []
    for group in groups[1:]:
        sockets = [j for j in group if model[j].part == "14418"]
        if len(sockets) != 1 or not 2 <= len(group) <= 160:
            return draft
        j = sockets[0]
        q = model[j]
        point = q.xyz + q.matrix @ parts.SOCKET_CENTER

        def pivot(i):
            p = model[i]
            return p.xyz + p.matrix @ parts.BALLS[p.part]

        i = min(hosts, key=lambda k: (np.linalg.norm(pivot(k) - point), k))
        if np.linalg.norm(pivot(i) - point) > 40:
            return draft
        matches.append((group, i, j, pivot(i) - point))
        hosts.remove(i)

    for adapter, offset, rank in [
        (None, 0, 0),
        ("73825", -12, 0),
        ("73825", -12, 1),
        ("36841", 10, 0),
        ("36841", 10, 1),
    ]:
        trial = list(model)
        loads = []
        for group, i, j, delta in matches:
            p, q = model[i], model[j]
            if not adapter:
                if not np.any(delta):
                    break
                loads.append((j, set(group)))
            else:
                normal = -p.matrix[:, 2]
                if p.part != "14417" or not np.array_equal(normal, -q.matrix[:, 1]):
                    break
                frame = p.matrix @ parts.tilt_rotation(90).round()
                center = p.xyz + normal * 22 + [0, offset, 0]
                choices = offsets(model, group, j, frame, center)
                if rank >= len(choices):
                    break
                delta = choices[rank]
                trial[i] = Instance(
                    adapter,
                    parts.match(adapter, p.color),
                    p.xyz - 10 * p.matrix[:, 0],
                    p.matrix,
                    p.section,
                )
                trial.append(replace(trial[i], xyz=p.xyz + 10 * p.matrix[:, 0]))
                trial[j] = Instance(
                    "3680", parts.match("3680", q.color), center, frame, q.section
                )
                trial.append(
                    Instance(
                        "3679", parts.match("3679", q.color), center, frame, q.section
                    )
                )
                group = set(group) - {j}
                loads.append((len(trial) - 1, group | {len(trial) - 1}))
            for k in group:
                trial[k] = replace(model[k], xyz=model[k].xyz + delta)
        else:
            report, _, order, graph = physical.analyze(trial)
            if not report["exportable"]:
                continue
            pairs = sm.pairs_of(trial, report, graph)
            if not all(
                i in pairs and test_motion(trial, graph, pairs, i, expected=group)
                for i, group in loads
            ):
                continue
            for field in ("study_adaptation", "figure_adaptation"):
                if field in draft.report:
                    report[field] = draft.report[field]
            if meta := report.get("study_adaptation"):
                # Keep the original source accounting and distinguish requested
                # inserts from the pieces actually seated after the repair.
                report["study_adaptation"] = dict(
                    meta,
                    requested_additions=meta["added"],
                    added=[[p.part, p.color] for p in trial[meta["retained"] :]],
                )
            change = {
                "action": "reseat payload",
                "loads": len(loads),
                "adapter": adapter,
                "joint": "3679" if adapter else "14418",
                "replaced": [[i, j] for _, i, j, _ in matches] if adapter else [],
            }
            return replace(
                draft,
                parts=trial,
                report=report,
                order=order,
                changes=[*draft.changes, change],
            )
    return draft


def test_motion(model, graph, pairs, i, expected):
    for mounts, ids in sm.bearing_groups(model, pairs, graph):
        if i in mounts and set(ids) == set(expected):
            for _, b in sm.connector_fit.rotations(model[mounts[i]], model[i]):
                orig = model[i]
                updated = model.copy()
                for k, p in zip(
                    ids,
                    sm.connector_fit.move(
                        [model[j] for j in ids],
                        orig.xyz,
                        b.xyz,
                        b.matrix @ orig.matrix.T,
                    ),
                    strict=True,
                ):
                    updated[k] = p
                if (
                    sm.checked(updated, set(ids), mounts)
                    and sm.sampled_path(model, ids, mounts, updated) >= 0
                ):
                    return True
    return False
