"""Automatic fitting for a requested tilt joint whose load is still fixed.

Only try bearings already mounted on the core. Use a compatible retrieved
assembly's hinge pose, substituting the generated payload for its original load.
"""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from . import assemblies, parts, physical


def split(model, request):
    groups = defaultdict(list)
    for p in model:
        groups[p.section].append(p)
    terms = assemblies.words(request["requested_host"]) & assemblies.words(
        request["intent"]
    )
    labels = {name for name in groups if name and name.split()[0].lower() in terms}
    if not labels:
        raise ValueError("No labeled payload in common with the mount request")
    # A prop explicitly described as part of the rigid fallback cannot turn with the load.
    fallback = assemblies.words(request.get("proposed_alternative", ""))
    removed = set()
    for name in labels:
        group = groups[name]
        if any(p.part in parts.SIDE | parts.ROLLING for p in group) or (
            len(group) > 1
            and len({tuple(p.xyz[::2]) for p in group}) <= 2
            and assemblies.words(name) - terms
            and (assemblies.words(name) - terms) & fallback
        ):
            removed.add(name)
    load = [p for p in model if p.section in labels - removed]
    base = [
        p for p in model if p.section not in labels and p.section != request["section"]
    ]
    if not load or not base or len(load) < sum(len(groups[n]) for n in removed):
        raise ValueError("No dominant movable payload")
    return base, load, sorted(removed)


def seats(payload, hosts):
    # Align the bottom clutch plane to the leaf studs. All bearings share an axis.
    points = set()
    for p in payload:
        if not np.isclose(p.matrix[1, 1], 1):
            continue
        for socket in parts.profile(p.part).sockets:
            points.add(tuple(p.xyz + p.matrix @ socket))
    if not points:
        return
    low = max(y for _, y, _ in points)
    offsets = {
        tuple(h.xyz - hosts[0].xyz + s[:3])
        for h in hosts
        for s in parts.profile("3938").studs
    }
    first = min(offsets)
    anchors = []
    for socket in points:
        if socket[1] != low:
            continue
        origin = np.subtract(socket, first)
        if all(tuple(origin + offset) in points for offset in offsets):
            anchors.append(tuple(origin))
    yield from sorted(
        anchors, key=lambda pos: (np.linalg.norm(hosts[0].xyz - pos), pos)
    )


def fit(draft, request, key):
    module = assemblies.resolve(key)
    if (
        not draft.ready()
        or module.pieces[0].part != "3937"
        or module.pieces[module.roots].part != "3938"
        or request["part"] != "3937"
    ):
        raise ValueError("Requires a verified core and matching tilt hinge")
    group = [p for p in draft.parts if p.section == request["section"]]
    hosts = [p for p in group if p.part == request["part"]]
    if (
        not hosts
        or len(group) != 2 * len(hosts)
        or sum(p.part == "3938" for p in group) != len(hosts)
        or any(not np.allclose(h.xyz[1:], hosts[0].xyz[1:]) for h in hosts)
    ):
        raise ValueError("Expected isolated coaxial bearing pairs")
    graph = physical.analyze(draft.parts, planning=False)[3]
    if any(
        len(graph[i]) != 1
        for i, p in enumerate(draft.parts)
        if p.section == request["section"] and p.part == "3938"
    ):
        raise ValueError("A hinge is already carrying a load")
    base, payload, removed = split(draft.parts, request)
    if len(base) + len(payload) + len(group) < 0.95 * len(draft.parts):
        raise ValueError("Too much of the existing design would be lost")
    angle = next(
        (
            a
            for a in parts.TILT_ANGLES
            if np.allclose(
                parts.pivot_lid(hosts[0], a).matrix, module.pieces[module.roots].matrix
            )
        ),
        None,
    )
    if not angle:
        raise ValueError("Unsupported source pitch")
    pitches = sorted({min(parts.TILT_ANGLES), angle})
    if (
        module.tested_angles
        and angle in module.tested_angles
        and all(a in parts.TILT_ANGLES for a in module.tested_angles)
    ):
        pitches = sorted(set(module.tested_angles))
    if len(pitches) < 2:
        raise ValueError("Expected two distinct poses")
    for origin in list(seats(payload, hosts))[:3]:
        poses = []
        for pitch in pitches:
            leaves = [parts.pivot_lid(h, pitch) for h in hosts]
            turn = leaves[0].matrix
            moved = [
                replace(
                    p,
                    xyz=leaves[0].xyz + turn @ (p.xyz - origin),
                    matrix=turn @ p.matrix,
                )
                for p in payload
            ]
            model = base + hosts + leaves + moved
            result = assemblies.verified(model)
            if not result:
                break
            report, order = result
            # All payload pieces must be reachable from the moving leaves after
            # cutting just the pivot edges. Reject rigid bypass connections.
            boundary = len(base) + len(hosts)
            graph = physical.analyze(model, planning=False)[3]
            moving = set(range(boundary, len(model)))
            crossing = {(i, j) for i in moving for j in graph[i] if j not in moving}
            if crossing != {(boundary + i, len(base) + i) for i in range(len(hosts))}:
                break
            report["payload_transfer"] = {
                "source": key,
                "degrees": pitch,
                "tested_angles": pitches,
                "pieces": len(payload),
                "removed_sections": removed,
                "bearings": len(hosts),
            }
            poses.append(
                replace(draft, parts=model, order=order, report=report, raw=model)
            )
        if len(poses) == 2:
            return poses
    raise ValueError("No pair of verified payload poses")


def candidates(draft, rows, *, attempts=None):
    requests = [
        r
        for r in draft.changes
        if r.get("action") == "mount request" and r.get("part") == "3937"
    ]
    for row in rows:
        for request in requests:
            if row["ids"][0] != request["part"]:
                continue
            try:
                poses = fit(draft, request, row["key"])
            except ValueError as exc:
                if attempts is not None:
                    attempts.append(
                        {
                            "key": row["key"],
                            "section": request["section"],
                            "parts": row["ids"],
                            "reason": str(exc),
                        }
                    )
                continue
            if attempts is not None:
                attempts.append(
                    {
                        "key": row["key"],
                        "section": request["section"],
                        "parts": row["ids"],
                        "reason": "verified two poses",
                    }
                )
            return poses
    return []


def main():
    """Create a separate proposal. Never overwrite the selected model."""
    import argparse
    import json
    from pathlib import Path

    from . import audit, export, repair
    from .paths import write_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draft = repair.construct((args.run / "final/design.lua").read_text())
    rows = json.loads((args.run / "assembly-options.json").read_text())
    poses = candidates(draft, rows)
    if not poses:
        raise SystemExit("No compatible moving payload found")
    args.output.mkdir(parents=True, exist_ok=False)
    for pose in poses:
        meta = pose.report["payload_transfer"]
        directory = args.output / str(meta["degrees"])
        directory.mkdir()
        export.export(pose, directory, display="Payload fitting experiment", size=720)
        audit.verify(directory)
        write_json(directory / "transfer.json", meta)
        print(meta)


def available(draft):
    """Try approved geometry first, then matching pivots from any indexed category."""
    from . import assembly_library, opportunities

    if not any(
        item.get("action") == "mount request" and item.get("part") == "3937"
        for item in draft.changes
    ):
        return
    seen = set()
    for m in assembly_library.snapshot().values():
        if m.leaves and m.pieces[0].part == "3937":
            pose = m.tested_angles or tuple(m.pieces[m.roots].matrix.flat)
            if pose not in seen:
                seen.add(pose)
                yield m.describe()
    for row in opportunities.catalog():
        if row["ids"][0] != "3937":
            continue
        try:
            module = assemblies.resolve(row["key"])
        except (ValueError, KeyError, OSError):
            continue
        if not module.leaves:
            continue
        pose = tuple(module.pieces[module.roots].matrix.flat)
        if pose not in seen and assemblies.preflight(module):
            seen.add(pose)
            yield module.describe()


def automate(root, chosen, draft, records):
    """Evaluate the load before publishing. Any failure preserves the verified original."""
    import json

    from .paths import write_json
    from .review import eligible, stage

    attempts = []
    poses = candidates(draft, available(draft), attempts=attempts)
    if attempts:
        write_json(
            root / "payload-fit.json",
            {"before": chosen, "attempts": attempts, "status": "no replayed fit"},
        )
    if not poses:
        return chosen, draft
    meta = poses[0].report["payload_transfer"]
    source = (root / chosen / "design.lua").read_text()
    code = source + "\ncarryPayload(" + json.dumps(meta["source"]) + ")\n"
    fitted, info = stage(root, "fitted", code)
    if not fitted or not eligible(info) or not fitted.ready():
        return chosen, draft
    if [p.line() for p in fitted.parts] != [p.line() for p in poses[0].parts]:
        return chosen, draft
    records["fitted"] = info
    write_json(
        root / "payload-fit.json",
        {
            "before": chosen,
            "poses": [p.report["payload_transfer"] for p in poses],
            "attempts": attempts,
            "status": "installed",
        },
    )
    return "fitted", fitted


if __name__ == "__main__":
    main()
