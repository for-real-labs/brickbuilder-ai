"""Check movement of the actual load, including parts beyond the donor boundary."""

from dataclasses import replace

import numpy as np

from . import contact, motion, parts, physical


def bearings(model, report, graph):
    pairs = dict(report.get("joint_pairs", ()))
    for i, p in enumerate(model):
        if p.part == "3679":
            for j in graph[i]:
                if model[j].part == "3680":
                    pairs[i] = j
    return pairs


def axis(host, leaf):
    """Return a pivot, right-handed frame with X along the axle, and legal stops."""
    if leaf.part == "3938":
        x = leaf.matrix[:, 0]
        side = abs(x[2]) > 0.99
        angle = np.degrees(np.arccos(np.clip(leaf.matrix[1, 1], -1, 1)))
        if not side and leaf.matrix[2, 1] < 0:
            angle *= -1
        stops = (
            parts.ROOF_ANGLES
            if side
            else [a for a in parts.TILT_ROTATIONS if a * angle > 0]
        )
        pivot = host.xyz + parts.TILT_AXIS
    elif leaf.part in ("44567b", "60470a"):
        x = np.array([1.0, 0.0, 0.0])
        angle = np.degrees(np.arctan2(leaf.matrix[2, 1], leaf.matrix[1, 1]))
        stops = parts.HINGE_PITCHES if leaf.part == "44567b" else parts.CLIP_ROTATIONS
        pivot = leaf.xyz + leaf.matrix @ parts.CLIP_AXIS
    elif leaf.part in ("14418", "3679"):
        x = leaf.matrix[:, 1]
        pivot = (
            leaf.xyz + leaf.matrix @ parts.SOCKET_CENTER
            if leaf.part == "14418"
            else host.xyz
        )
        angle, stops = 0, (30, -30, 15, -15, 10, -10, 5, -5, 90, -90)
    else:
        return None
    return pivot, basis(x), round(float(angle), 5), list(stops)


def basis(x):
    y = np.eye(3)[np.argmin(abs(x))]
    z = np.cross(x, y)
    z /= np.linalg.norm(z)
    return np.column_stack((x, np.cross(z, x), z))


def branch(model, pairs, graph, start):
    """Cut only coaxial contacts. Any rigid bypass invalidates this motion."""
    pivot, frame, _, _ = axis(model[pairs[start]], model[start])
    aligned = {}
    for i, j in pairs.items():
        if model[i].part != model[start].part:
            continue
        point, basis, _, _ = axis(model[j], model[i])
        if (
            np.linalg.norm(np.cross(point - pivot, frame[:, 0])) < 1e-4
            and abs(basis[:, 0] @ frame[:, 0]) > 0.999999
        ):
            aligned[i] = j
    return isolate(graph, start, aligned)


def isolate(graph, start, aligned):
    seen, stack = {start}, [start]
    while stack:
        i = stack.pop()
        for j in graph[i]:
            if j not in seen and aligned.get(i) != j and aligned.get(j) != i:
                stack.append(j)
                seen.add(j)
    return seen, {i: j for i, j in aligned.items() if i in seen}


def test_motion(model, graph, pairs, start, *, expected=None):
    spec = axis(model[pairs[start]], model[start])
    if not spec:
        return None
    moving, links = branch(model, pairs, graph, start)
    return sweep(model, graph, start, moving, links, spec, expected)


def sweep(model, graph, start, moving, links, spec, expected=None):
    pivot, frame, angle, stops = spec
    if (
        moving & set(links.values())
        or len(moving) <= len(links)
        or expected is not None
        and moving != expected
    ):
        return None
    # Reframe into the axle's local X so the interval enclosure applies
    # equally to sideways pivots, turntables and socket rotation about a stem.
    local = [
        replace(p, xyz=frame.T @ (p.xyz - pivot), matrix=frame.T @ p.matrix)
        for p in model
    ]
    targets = sorted(
        (a for a in stops if abs(a - angle) >= 5),
        key=lambda a: abs(abs(a - angle) - 30),
    )
    # Quarter turns can be the only registered alternate frame for
    # assemblies carrying side studs. Always try both when available.
    for target in dict.fromkeys(
        [*targets[:8], *(a for a in targets if abs(a - angle) == 90)]
    ):
        delta = target - angle
        sampled = set()

        def refine(i, j, sampled=sampled, delta=delta):
            # A swept box may enclose air. For ambiguous pairs only, check
            # real triangles at half-degree intervals; never claim continuity.
            if (i, j) in sampled:
                return True
            if len(sampled) >= 24:
                return False
            sampled.add((i, j))
            for step in np.linspace(0, delta, int(np.ceil(abs(delta) * 2)) + 1):
                r = parts.tilt_rotation(step)
                p = local[i]
                pose = replace(p, xyz=r @ p.xyz, matrix=r @ p.matrix)
                if contact.contact(local[j], pose) == 2:
                    return False
            return True

        try:
            intervals = motion._check_arc(
                local, moving, links, np.zeros(3), delta, refine=refine
            )
            turn = frame @ parts.tilt_rotation(delta) @ frame.T
            other = [
                replace(p, xyz=pivot + turn @ (p.xyz - pivot), matrix=turn @ p.matrix)
                if i in moving
                else p
                for i, p in enumerate(model)
            ]
            check, _, _, adj = physical.analyze(other)
        except ValueError:
            continue
        if not check["exportable"] or adj != graph:
            continue
        return {
            "leaf": model[start].part,
            "bearings": len(links),
            "moving": len(moving),
            "sections": sorted({model[i].section for i in moving - links.keys()}),
            "travel_deg": delta,
            "sweep_intervals": intervals,
            "mesh_sampled_pairs": len(sampled),
            "alternate_replayed": True,
            "axis": frame[:, 0].tolist(),
            "pivot": pivot.tolist(),
            "indices": sorted(moving),
        }
    return None


def registered_axes(host, leaf, kind, fixtures):
    """Infer a pure rotation between two measured mounts of the same pair.

    Solve (I - R) p = t in the host frame. Reject translation along the
    axis, distant axes and nearly identical or opposite orientations.
    The ordinary physical checker must still recognize the other endpoint.
    """
    for entry in fixtures:
        if entry["kind"] != kind or entry["part"] != leaf.part:
            continue
        turn = np.reshape(entry["rotation"], (3, 3)) @ (host.matrix.T @ leaf.matrix).T
        offset = entry["offset"] - turn @ host.matrix.T @ (leaf.xyz - host.xyz)
        delta = np.degrees(np.arccos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))
        if not 4 <= delta <= 90:
            continue
        identity = np.eye(3) - turn
        point = np.linalg.lstsq(identity, offset, rcond=1e-6)[0]
        if (
            np.linalg.norm(point) > 50
            or np.linalg.norm(identity @ point - offset) > 1e-5
        ):
            continue
        skew = turn - turn.T
        x = np.array([skew[2, 1], skew[0, 2], skew[1, 0]])
        x = host.matrix @ x
        yield (
            host.xyz + host.matrix @ point,
            basis(x / np.linalg.norm(x)),
            0,
            [float(delta)],
        )


def measured(model, graph):
    from . import articulated

    for (j, i), fit in articulated.compound(model).items():
        kind = fit["kind"]
        if kind not in {"hinge", "clip", "bar", "snap", "ball", "axle", "pin"}:
            continue
        host, leaf = model[j], model[i]
        fixtures = [
            *articulated.fixtures().get(host.part, ()),
            *articulated.fixtures(seated=True).get(host.part, ()),
        ]
        moving, links = isolate(graph, i, {i: j})
        if len(moving) > len(model) // 2:
            moving = set(range(len(model))) - moving
            i, j = j, i
            links = {i: j}
        for pivot, frame, angle, stops in registered_axes(host, leaf, kind, fixtures):
            if model[i] is host:
                stops = [-stops[0]]
            spec = pivot, frame, angle, stops
            if result := sweep(model, graph, i, moving, links, spec):
                yield {"leaf_index": i, "verified": True, "kind": kind, **result}
                break


def inspect(model, report, graph, limit=10):
    pairs = bearings(model, report, graph)
    visited = set()
    for i in sorted(pairs):
        if i in visited or not axis(model[pairs[i]], model[i]):
            continue
        _, links = branch(model, pairs, graph, i)
        visited.update(links)
        result = test_motion(model, graph, pairs, i)
        yield {
            "leaf_index": i,
            "leaf": model[i].part,
            "verified": bool(result),
            **(result or {}),
        }
        limit -= 1
        if not limit:
            return
    if report.get("surfaces", {}).get("mechanical_fits"):
        from itertools import islice

        yield from islice(measured(model, graph), limit)
