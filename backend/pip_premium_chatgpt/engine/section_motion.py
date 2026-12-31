"""Find detachable loads by graph cuts. Fit an interface without rebuilding the load."""

import json
from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import islice

import numpy as np

from . import assemblies, connector_fit, donor_fit, ldraw, motion, parts, physical


@dataclass
class Load:
    root: int
    ids: list
    points: list
    frame: np.ndarray
    label: str


def point(x):
    return tuple(x.round(5))


def ports(model):
    studs = {}
    for i, p in enumerate(model):
        try:
            profile = parts.profile(p.part)
        except (KeyError, ValueError):
            continue
        for stud in profile.studs:
            studs[point(p.xyz + p.matrix @ stud[:3]), point(p.matrix @ stud[3:])] = i
    return studs


def cut(graph, seed, blocked, maximum=None):
    seen = {seed}
    todo = [seed]
    for i in todo:
        for j in graph[i]:
            if j not in seen and (i, j) not in blocked:
                seen.add(j)
                todo.append(j)
                if maximum and len(todo) > maximum:
                    return []
    return sorted(seen)


def load_at(model, graph, studs, i):
    p = model[i]
    if not physical.axial(
        p.matrix
    ) or p.part in parts.ROLLING | parts.SIDE | parts.HINGES | parts.TILTS | {
        "3679",
        "3680",
        "14418",
        "48336",
        "60470a",
    }:
        return
    try:
        sockets = parts.profile(p.part).sockets
    except (KeyError, ValueError):
        return
    boundary = {}
    for socket in sockets:
        site = point(p.xyz + p.matrix @ socket)
        j = studs.get((site, point(-p.matrix[:, 1])))
        if j in graph[i]:
            boundary[site] = j
    if not 1 <= len(boundary) <= 6:
        return
    anchors = set(boundary.values())
    group = cut(graph, i, {(i, j) for j in anchors}, min(len(model) // 2, 240))
    if (
        len(group) < 2
        or len(group) > min(len(model) // 2, 240)
        or anchors.intersection(group)
    ):
        return
    if any(
        model[k].part in parts.ROLLING | {"3700", "3679", "3680"}
        for k in group + list(anchors)
    ):
        return
    return Load(i, group, sorted(boundary), p.matrix, p.section)


def seats(load):
    """Find 2x2 footprints sharing at least two consecutive real seats."""
    candidates = defaultdict(set)
    for s in load.points:
        for offset in parts.profile("3680").sockets:
            candidates[point(s - load.frame @ offset)].add(s)
    centroid = np.mean(load.points, axis=0)
    for origin in sorted(
        candidates, key=lambda p: (-len(candidates[p]), np.linalg.norm(p - centroid), p)
    ):
        if len(candidates[origin]) >= 2:
            yield np.array(origin)


def swivel(model, load, seat, angle, spacer=None):
    p = model[load.root]
    host = ldraw.Instance(
        "3680", parts.match("3680", p.color), seat, load.frame, p.section
    )
    from .seated_figure import rotation

    turn = load.frame @ (
        parts.rotation(angle) if isinstance(angle, str) else rotation(angle, 1)
    )
    leaf = replace(host, part="3679", color=parts.match("3679", p.color), matrix=turn)
    extra = []
    if spacer:
        shift = load.frame[:, 1] * parts.profile(spacer).sockets[0][1]
        extra = [
            replace(
                host,
                part=spacer,
                color=parts.match(spacer, p.color),
                xyz=seat + load.frame[:, 1] * 8 - shift,
            )
        ]
        host = replace(host, xyz=host.xyz - shift)
        leaf = replace(leaf, xyz=leaf.xyz - shift)
    return host, leaf, seat + load.frame[:, 1] * 8, turn @ load.frame.T, extra


def crossbars(load):
    for a in load.points:
        for b in load.points:
            delta = np.subtract(b, a)
            if np.isclose(np.linalg.norm(delta), 20):
                yield np.mean([a, b], axis=0), delta / 20


def pitches(model, load):
    if not np.allclose(load.frame[:, 1], [0, 1, 0]):
        return
    p = model[load.root]
    for center, x in crossbars(load):
        if x[0] == 1:
            for host, leaf, make, angles, yaw in [
                ("3937", "3938", parts.pivot_lid, (12, 30), "B"),
                ("3937", "3938", parts.pivot_lid, (-12, -30), "F"),
                ("48336", "60470a", parts.clipped_leaf, (0, 30), "F"),
                ("60471", "44567b", parts.locking_leaf, (22.5, 45), "B"),
            ]:
                fixed = ldraw.Instance(
                    host,
                    parts.match(host, p.color),
                    center - [0, parts.profile(host).sockets[0][1], 0],
                    parts.rotation(yaw),
                    p.section,
                )
                pair = [make(fixed, a) for a in angles]
                yield (
                    leaf,
                    angles,
                    [
                        (
                            fixed,
                            m,
                            center,
                            m.matrix @ parts.rotation("F" if leaf == "44567b" else "B"),
                        )
                        for m in pair
                    ],
                )
        elif x[2] == 1:
            for side in ("L", "R"):
                fixed = ldraw.Instance(
                    "3937",
                    parts.match("3937", p.color),
                    center - [0, 24, 0],
                    parts.rotation(side),
                    p.section,
                )
                angles = (18, 30)
                pair = [parts.roof_lid(fixed, side, a) for a in angles]
                yield (
                    "3938",
                    angles,
                    [(fixed, m, center, m.matrix @ fixed.matrix.T) for m in pair],
                )


def options(model, load):
    # A broad rail offers multiple registration choices. Try sliding away
    # from the body before fitting spacers. Never translate the donor body.
    if len(load.points) >= 3 and abs(load.frame[1, 1]) < 1e-6:
        axis = int(np.argmax(np.ptp(load.points, axis=0)))
        sign = np.sign(
            np.mean(load.points, axis=0)[axis] - np.median([p.xyz[axis] for p in model])
        )
        for distance in (0, 20, 40):
            shift = np.eye(3)[axis] * sign * distance
            for origin in islice(seats(load), 1):
                for angle in (-30, 30):
                    poses = [swivel(model, load, origin, a) for a in (0, angle)]
                    yield (
                        "3679",
                        (0, angle),
                        [(h, m, b - shift, t, e) for h, m, b, t, e in poses],
                    )
    for spacer in (None, "4032a", "3941"):
        for origin in islice(seats(load), 1 if spacer else 2):
            for direction in ("R", "L"):
                poses = [
                    swivel(model, load, origin, a, spacer) for a in ("B", direction)
                ]
                yield "3679", (0, -90 if direction == "R" else 90), poses
                if spacer == "3941" and abs(load.frame[1, 1]) < 1e-6:
                    # Re-register a side panel one row higher, using actual
                    # underside seats. The verifier must still find real clutch.
                    for shift in (-20, 20):
                        yield (
                            "3679",
                            (0, -90 if direction == "R" else 90),
                            [
                                (h, m, b - [0, shift, 0], t, e)
                                for h, m, b, t, e in poses
                            ],
                        )
    yield from pitches(model, load)
    if np.allclose(load.frame[:, 1], [0, 1, 0]):
        yield from ball_seats(model, load)


def ball_seats(model, load):
    """Move the whole load onto a socket and spin about the actual stem."""
    from .stock_assemblies import build

    p = model[load.root]
    for center, axis in crossbars(load):
        for facing in ("B", "F", "L", "R"):
            rot = parts.rotation(facing)
            if not np.allclose(rot[:, 0], axis):
                continue
            for root in ("14417", "22890"):
                base = center + rot @ parts.profile(root).sockets[0] - [0, 8, 0]
                leaf, host = build(root, base, p.color, facing, p.section, 1)
                for angles, other in connector_fit.rotations(host, leaf):
                    yield (
                        "14418",
                        angles,
                        [(host, m, center, m.matrix @ rot.T) for m in (leaf, other)],
                    )


def install(model, load, pose):
    host, leaf, base, turn, *extra = pose
    moved = connector_fit.move([model[k] for k in load.ids], base, leaf.xyz, turn)
    trial = model.copy()
    for k, p in zip(load.ids, moved, strict=True):
        trial[k] = p
    return trial + (extra[0] if extra else []) + [host, leaf]


def checked(model, moving, pairs):
    try:
        report, _, order, graph = physical.analyze(model)
    except (ValueError, KeyError):
        return
    if (
        not report["exportable"]
        or report["weak_links"]
        or not report["assembly"]["replay_verified"]
    ):
        return
    crossing = {(i, j) for i in moving for j in graph[i] if j not in moving}
    if crossing == set(pairs.items()):
        return report, order


def trial(draft, load, choice):
    kind, angles, poses = choice
    first, second = [install(draft.parts, load, p) for p in poses]
    if len(first) > 8000:
        return
    n = len(first) - 2
    moving = set(load.ids) | {n + 1}
    check = checked(first, moving, {n + 1: n})
    if check and checked(second, moving, {n + 1: n}):
        if kind == "3679" and not np.allclose(
            first[load.root].xyz, draft.parts[load.root].xyz
        ):
            # Require two distinct seats after changing the registration.
            contacts = ports([first[-1]])
            root = first[load.root]
            hits = sum(
                (point(root.xyz + root.matrix @ s), point(-root.matrix[:, 1]))
                in contacts
                for s in parts.profile(root.part).sockets
            )
            if hits < 2:
                return
        samples = sampled_path(first, load.ids + [n + 1], {n + 1: n}, second)
        if samples < 0:
            return
        report, order = check
        for k in (
            "study_adaptation",
            "figure_adaptation",
            "assembly_transfers",
            "payload_transfer",
        ):
            if k in draft.report:
                report[k] = draft.report[k]
        meta = {
            "section": load.label,
            "root": load.root,
            "offset_ldu": (first[load.root].xyz - draft.parts[load.root].xyz)
            .round(3)
            .tolist(),
            "parts": [p.part for p in first[len(draft.parts) :]],
            "angles": list(angles),
            "moving": len(load.ids),
            "samples": samples,
        }
        report["retrofits"] = draft.report.get("retrofits", []) + [meta]
        return replace(
            draft, parts=first, raw=first, report=report, order=order
        ), second


def named_load(model, root):
    p = model[root]
    ids = [i for i, q in enumerate(model) if q.section == p.section]
    return Load(root, ids, [], p.matrix, p.section)


def replay(draft, root, option, donor=None):
    if (
        not draft.ready()
        or type(root) != int
        or type(option) != int
        or not 0 <= root < len(draft.parts)
        or option < 0
    ):
        raise ValueError("Bad moving section")
    if donor is not None:
        load = named_load(draft.parts, root)
        if donor.startswith("cut/"):
            donor = donor[4:]
            graph = physical.analyze(draft.parts, planning=False)[3]
            load = load_at(draft.parts, graph, ports(draft.parts), root)
            if not load:
                raise ValueError("Lost donor load")
        choices = donor_fit.choices(draft.parts, load, assemblies.resolve(donor))
        for i, choice in enumerate(choices):
            if i == option and (result := trial(draft, load, choice)):
                result[0].report["retrofits"][-1]["donor"] = donor
                return result[0]
        raise ValueError("Donor no longer fits")
    graph = physical.analyze(draft.parts, planning=False)[3]
    load = load_at(draft.parts, graph, ports(draft.parts), root)
    if load:
        for i, choice in enumerate(options(draft.parts, load)):
            if i == option:
                fitted = trial(draft, load, choice)
                if fitted:
                    return fitted[0]
                break
    raise ValueError("Section no longer fits")


def pairs_of(model, report, graph):
    # Turntables are already tested by the planner but not included in joint_pairs.
    result = dict(report.get("joint_pairs", []))
    for i, p in enumerate(model):
        if p.part == "3679":
            for j in graph[i]:
                if model[j].part == "3680" and np.allclose(p.xyz, model[j].xyz):
                    result[i] = j
    return result


def bearing_groups(model, pairs, graph):
    # Cut all pivots to group coaxial bearings, then restore downstream links.
    blocked = set(pairs.items()) | {(j, i) for i, j in pairs.items()}
    seen = set()
    for i in pairs:
        if i in seen:
            continue
        leaves = sorted(set(cut(graph, i, blocked)) & pairs.keys())
        seen.update(leaves)
        mounts = {k: pairs[k] for k in leaves}
        moving = cut(graph, i, set(mounts.items()))
        if not set(moving).intersection(mounts.values()):
            yield mounts, moving


def rigid_axis(model, moving, pairs, other):
    """Reject translations, mixed axes and non-rigid transforms."""
    i = next(iter(pairs))
    a, b = model[i], other[i]
    r = b.matrix @ a.matrix.T
    # Compute axis and pivot from the rigid transform, including side-facing joints.
    axis = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
    if np.linalg.norm(axis) < 1e-6:
        return None
    axis /= np.linalg.norm(axis)
    angle = np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1)))
    pivot = np.linalg.lstsq(np.eye(3) - r, b.xyz - r @ a.xyz, rcond=1e-7)[0]
    if any(
        not np.allclose(other[k].xyz, pivot + r @ (model[k].xyz - pivot), atol=1e-5)
        or not np.allclose(other[k].matrix, r @ model[k].matrix)
        for k in moving
    ):
        return None
    return axis, pivot, angle


def arc(model, moving, pairs, other):
    data = rigid_axis(model, moving, pairs, other)
    if data is None:
        return
    axis, pivot, angle = data
    y = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
    y /= np.linalg.norm(y)
    frame = np.stack((axis, y, np.cross(axis, y)))
    local = connector_fit.move(model, pivot, np.zeros(3), frame)
    try:
        return motion._check_arc(local, set(moving), pairs, np.zeros(3), angle)
    except (KeyError, ValueError):
        return None


def sampled_path(model, moving, pairs, other):
    """When conservative swept boxes overlap, test mesh crossings every 5 degrees."""
    from . import contact

    data = rigid_axis(model, moving, pairs, other)
    if data is None:
        return -1
    axis, pivot, degrees = data
    angle = np.deg2rad(degrees)
    x, y, z = axis
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    stationary = sorted(set(range(len(model))) - set(moving))
    low, high = contact.envelopes([model[k] for k in stationary])
    count = max(2, int(np.ceil(degrees / 5 - 1e-7)))
    for step in range(1, count):
        t = angle * step / count
        transform = np.eye(3) + np.sin(t) * skew + (1 - np.cos(t)) * skew @ skew
        swept = connector_fit.move([model[k] for k in moving], pivot, pivot, transform)
        lo, hi = contact.envelopes(swept)
        for k, i in enumerate(moving):
            near = ((lo[k] < high - contact.TOL) & (hi[k] > low + contact.TOL)).all(1)
            for j in np.flatnonzero(near):
                fixed = stationary[j]
                if (
                    fixed != pairs.get(i)
                    and contact.contact(swept[k], model[fixed]) == 2
                ):
                    return -1
    return count - 1


def measure(draft, graph, limit=8, *, paths=None, features=()):
    model = draft.parts
    from . import functional

    pairs = pairs_of(model, draft.report, graph)
    observations = []
    retrofits = {}
    end = len(model)
    for change in reversed(draft.report.get("retrofits", [])):
        retrofits[end - 1] = change["angles"]
        end -= len(change["parts"])
    for mounts, ids in bearing_groups(model, pairs, graph):
        i = next(iter(mounts))
        host, leaf = model[mounts[i]], model[i]
        row = {
            "section": leaf.section,
            "parts": [host.part, leaf.part],
            "bearings": len(mounts),
            "moving": len(ids) - len(mounts),
            "proof": "connection only",
        }
        observations.append(row)
        if i in retrofits:
            limit = max(limit, 1)
        if row["moving"] <= 0 or limit <= 0:
            continue
        preferred = retrofits[i][1] if i in retrofits else 30

        labels = set().union(
            *(functional.words(model[k].section) for k in ids if k not in mounts)
        )
        goals = functional.goals_for(features, labels)
        lifting = "lift" in goals and leaf.part == "3938" and i not in retrofits
        if lifting:
            # The closest stop can show travel while barely raising the load.
            if np.allclose(leaf.matrix, parts.TILT_ROTATIONS[35]):
                preferred = 12
            elif np.allclose(leaf.matrix, parts.TILT_ROTATIONS[12]):
                preferred = 35
        options = (
            connector_fit.rotations(host, leaf, preferred, near_preferred=True)
            if lifting
            else connector_fit.rotations(host, leaf, preferred)
        )
        if i in retrofits and leaf.part in {"3679", "14418"}:
            desired = retrofits[i]
            options = sorted(options, key=lambda item: item[0] != desired)
        payload = draft.report.get("payload_transfer", {})
        if (
            leaf.part == "3938"
            and payload.get("pieces") == row["moving"]
            and payload.get("tested_angles")
        ):
            a, b = payload["tested_angles"]
            target = b if payload["degrees"] == a else a
            options = [([payload["degrees"], target], parts.pivot_lid(host, target))]
        check_fold = "fold" in goals
        # Left and right leaves often stow in opposite directions. Only count
        # an endpoint after it has also passed the ordinary clearance checks.
        fallback = None
        for angles, other in options:
            if limit <= 0:
                break
            limit -= 1
            posed = model.copy()
            moved = connector_fit.move(
                [model[k] for k in ids],
                leaf.xyz,
                other.xyz,
                other.matrix @ leaf.matrix.T,
            )
            for k, p in zip(ids, moved, strict=True):
                posed[k] = p
            if checked(posed, set(ids), mounts):
                intervals = arc(model, ids, mounts, posed)
                samples = 0 if intervals else sampled_path(model, ids, mounts, posed)
                if samples < 0:
                    row["proof"] = "intermediate collision"
                    continue
                updates = {k: posed[k] for k in ids}
                proof = {
                    "angles": angles,
                    "proof": "sweep"
                    if intervals
                    else "sampled"
                    if samples
                    else "two poses",
                    "intervals": intervals,
                    "samples": samples,
                }
                if (
                    check_fold
                    and functional.fold_check(model, mounts, updates)[0] != "passed"
                ) or (
                    lifting
                    and functional.check("lift", model, (mounts, updates, proof))[0] != "passed"
                ):
                    if fallback is None:
                        fallback = (updates, proof)
                    continue
                fallback = updates, proof
                break
        if fallback is not None:
            updates, proof = fallback
            row.update(proof)
            if paths is not None:
                paths.append((mounts, updates, row))
    return observations


def evaluate(draft, features):
    """Schedule safe, useful interfaces without requiring a flagMount call."""
    from . import opportunities

    model = draft.parts
    graph = physical.analyze(model, planning=False)[3]
    studs = ports(model)
    rows = {}
    candidates = []
    pivots = pairs_of(model, draft.report, graph)
    occupied = set(pivots) | set(pivots.values())
    for i, p in enumerate(model):
        name = p.section or "Main"
        if name not in rows:
            roles = opportunities.section_roles(name, features or [])
            rows[name] = {
                "functions": sorted(roles),
                "pieces": 0,
                "sideways": 0,
                "attempts": 0,
                "decision": "keep rigid geometry",
            }
        row = rows[name]
        row["pieces"] += 1
        row["sideways"] += int(abs(p.matrix[1, 1]) < 1e-5)
        if i in occupied:
            row["decision"] = "preserve existing connection"
        roles = set(row["functions"])
        side = abs(p.matrix[1, 1]) < 1e-6
        if not side and not roles.intersection({"pose", "pivot", "swivel"}):
            continue
        if not any(
            model[j].section != p.section
            or np.dot(model[j].matrix[:, 1], p.matrix[:, 1]) < 0.99
            for j in graph[i]
        ):
            continue
        load = load_at(model, graph, studs, i)
        if not load or len(load.ids) < 4 or occupied.intersection(load.ids):
            continue
        # Opposite vertical panels with real receivers can pivot on matching
        # side turntables even when the donor was catalogued as rigid.
        if side and not any(model[j].part in parts.SIDE for j in graph[i]):
            continue
        if len(load.points) < 2:
            continue
        if side and not roles.intersection({"pose", "swivel", "pivot"}):
            # A centered compact ornament gains little from spinning in place.
            center = np.mean(load.points, axis=0)
            span = max(
                np.max(abs((load.frame.T @ (model[k].xyz - center))[[0, 2]]))
                for k in load.ids
            )
            if span <= 40:
                continue
        candidates.append(load)
    return rows, candidates, graph


def compatible(model, paths):
    """Check independent motions at all corners for small groups, pairwise beyond three."""
    from itertools import combinations

    if len(paths) < 2:
        return True
    if len(paths) > 3:
        return all(compatible(model, [a, b]) for a, b in combinations(paths, 2))
    seen = set()
    for mounts, update, _ in paths:
        if seen.intersection(update):
            return False
        seen.update(update)
    poses = {0: model}
    for mask in range(1, 1 << len(paths)):
        i = mask.bit_length() - 1
        pose = model_with_pose(poses[mask ^ (1 << i)], paths[i][1])
        if not assemblies.verified(pose):
            return False
        poses[mask] = pose
        for k, (bearings, updates, _) in enumerate(paths):
            if (
                mask & (1 << k)
                and sampled_path(poses[mask ^ (1 << k)], list(updates), bearings, pose)
                < 0
            ):
                return False
    return True


def propose(
    draft,
    rows,
    candidates,
    *,
    prior=(),
    evidence=None,
    features=(),
    donors=(),
    decisions=None,
):
    from . import functional

    pairs = defaultdict(list)
    for c in candidates:
        pairs[c.label].append(c)
    remaining = 48
    accepted = []
    retained = list(prior)
    occupied = set()

    def priority(item):
        label, loads = item
        roles = rows[label or "Main"]["functions"]
        return (
            not bool(set(roles) & {"pivot", "pose", "swivel"}),
            -max(len(load.ids) for load in loads),
        )

    for label, loads in sorted(pairs.items(), key=priority):
        row = rows[label or "Main"]
        goals = set(row["functions"])
        requirements = functional.goals_for(features, functional.words(label)) - {
            "none",
            "travel",
        }
        lateral = any(abs(l.frame[1, 1]) < 1e-6 for l in loads)
        if (
            (lateral or goals.intersection({"pose", "pivot", "swivel"}))
            and len(loads) == 2
            and abs(np.dot(loads[0].frame[:, 1], loads[1].frame[:, 1])) > 0.99
            and len(loads[0].ids) == len(loads[1].ids)
            and not set(loads[0].ids).intersection(loads[1].ids)
        ) or (goals.intersection({"swivel", "pivot", "pose"}) and len(loads) == 1):
            group = loads
        else:
            continue
        if len(group) + len(accepted) > 6 or any(
            occupied.intersection(load.ids) for load in group
        ):
            row["decision"] = "overlap or placement budget"
            continue
        if remaining <= 0:
            break
        row["decision"] = "retain original after fit checks"
        # Paired loads install atomically. Count both halves, excluding unrelated attachments.
        carried = {i for load in group for i in load.ids}
        if not functional.carries_section(draft.parts, carried, label):
            row["decision"] = "only a fragment of the named section moves"
            continue
        fitted = draft
        edits = []
        tested = []
        for load in group:
            opts = list(enumerate(options(fitted.parts, load))) if load.points else []
            if tested:
                # Prefer a matched pair of carriers instead of an asymmetric extension.
                first = fitted.report["retrofits"][-1]
                opts = [
                    (j, c)
                    for j, c in opts
                    if c[0] == first["parts"][-1]
                    and [p.part for p in (c[2][0][4] if len(c[2][0]) == 5 else [])]
                    == first["parts"][:-2]
                ]
            if "pose" in goals and not lateral:
                opts.sort(key=lambda opt: opt[1][0] != "14418")
            elif "pivot" in goals and not lateral:
                opts.sort(key=lambda opt: opt[1][0] == "3679")
            # Spread the budget across families and directions on long rails.
            by_kind = defaultdict(list)
            for j, choice in opts:
                by_kind[choice[0]].append((j, choice))
            if not lateral:
                opts = [
                    batch[k]
                    for k in range(len(opts))
                    for batch in by_kind.values()
                    if len(batch) > k
                ]
            borrowed = []
            from .donor_fit import FAMILIES

            for module in donors:
                role = FAMILIES[module.pieces[0].part]
                if role not in goals or (
                    tested and module.pieces[module.roots].part != first["parts"][-1]
                ):
                    continue
                proposed = list(donor_fit.choices(fitted.parts, load, module))
                if decisions is not None:
                    decisions.append(
                        {
                            "key": module.key,
                            "section": label,
                            "root": load.root,
                            "reason": "available, not tried"
                            if proposed
                            else "no compatible seat or independent load",
                        }
                    )
                for j, choice in enumerate(proposed):
                    borrowed.append(((j, module.key), choice))
            # Rotate sources before spending the placement allowance on offsets.
            borrowed.sort(key=lambda item: item[0][0])
            for j, choice in islice(borrowed[:6] + opts, min(remaining, 13)):
                remaining -= 1
                row["attempts"] += 1
                attempt = {
                    "section": label,
                    "root": load.root,
                    "parts": [p.part for p in choice[2][0][:2]],
                    "angles": list(choice[1]),
                    "reason": "assembly or travel check failed",
                }
                if isinstance(j, tuple):
                    attempt["key"] = j[1]
                if decisions is not None:
                    decisions.append(attempt)
                result = trial(fitted, load, choice)
                if not result:
                    continue
                candidate, second = result
                leaf = len(second) - 1
                path = (
                    {leaf: leaf - 1},
                    {k: second[k] for k in load.ids + [leaf]},
                    {"section": load.label},
                )
                if any(
                    functional.check(goal, candidate.parts, path)[0] != "passed"
                    for goal in requirements
                ):
                    attempt["reason"] = "functional goal missed"
                    row["goal_misses"] = row.get("goal_misses", 0) + 1
                    continue
                if not compatible(candidate.parts, retained + tested + [path]):
                    attempt["reason"] = "conflicts with another moving section"
                    row["conflicts"] = row.get("conflicts", 0) + 1
                    continue
                attempt["reason"] = "passed locally, pending group replay"
                tested.append(path)
                fitted = candidate
                if isinstance(j, tuple):
                    candidate.report["retrofits"][-1]["donor"] = j[1]
                    edits.append(
                        (load.root, j[0], ("cut/" if load.points else "") + j[1])
                    )
                else:
                    edits.append((load.root, j))
                break
            else:
                break
        if len(edits) == len(group):
            row["decision"] = "installed"
            draft = fitted
            retained.extend(tested)
            accepted.extend(edits)
            occupied.update(k for load in group for k in load.ids)
            if evidence is not None:
                evidence.append(
                    {
                        "group": label,
                        "mechanisms": len(retained),
                        "scope": "all corners" if len(retained) <= 3 else "pairs",
                    }
                )
    return draft, accepted


def model_with_pose(model, updates):
    return [updates.get(i, p) for i, p in enumerate(model)]


def finish(root, chosen, draft, records, features):
    from . import functional
    from .paths import write_json
    from .review import eligible, stage

    before = len(draft.parts)
    changed = False
    source = root / chosen / "design.lua"
    code = source.read_text() if source.exists() else ""
    if (
        draft.report.get("payload_transfer")
        and functional.requires_closure(features, draft)
        and code.strip().endswith('")')
    ):
        from .closure import rebuild

        try:
            repaired = rebuild(draft)
        except (ValueError, KeyError):
            repaired = None
        if repaired:
            draft = repaired
            code = code.rstrip()[:-1] + ',"close")'
            changed = True
    rows, candidates, graph = evaluate(draft, features)
    decisions = []
    donors = donor_fit.offered(root, decisions)
    if donors:
        for label, row in rows.items():
            if (
                2 <= row["pieces"] <= 160
                and label not in {"Main", "Custom assembly"}
                and row["decision"] == "keep rigid geometry"
                and set(row["functions"]) & {"pose", "pivot", "swivel"}
                and not any(c.label == label for c in candidates)
            ):
                i = next(i for i, p in enumerate(draft.parts) if p.section == label)
                candidates.append(named_load(draft.parts, i))
    evidence = []
    original = draft
    if not draft.report.get("retrofits"):
        prior = []
        if candidates:
            measure(draft, graph, paths=prior, features=features)
        candidate, edits = propose(
            draft,
            rows,
            candidates,
            prior=prior,
            evidence=evidence,
            features=features,
            donors=donors,
            decisions=decisions,
        )
        if edits or changed:
            code = (
                code
                + "\n"
                + "\n".join(
                    "seatSection(" + json.dumps(edit, ensure_ascii=False)[1:-1] + ")"
                    for edit in edits
                )
                + "\n"
            )
            fitted, info = stage(root, "motion", code)
            if (
                fitted
                and eligible(info)
                and fitted.ready()
                and [p.line() for p in candidate.parts]
                == [p.line() for p in fitted.parts]
            ):
                chosen, draft = "motion", fitted
                records[chosen] = info
                graph = physical.analyze(draft.parts, planning=False)[3]
            else:
                if changed:
                    raise ValueError("Closure replay mismatch")
                evidence.clear()
                for row in rows.values():
                    if row["decision"] == "installed":
                        row["decision"] = "retained original after replay mismatch"
    from .figure import BASIC

    for row in rows.values():
        row["basic"] = 0
    for p in original.parts:
        rows[p.section or "Main"]["basic"] += int(p.part in BASIC)
    paths = []
    connections = measure(
        draft,
        graph,
        limit=8 + len(draft.report.get("retrofits", [])),
        paths=paths,
        features=features,
    )
    installed = draft.report.get("retrofits", [])
    for attempt in decisions:
        if attempt["reason"] == "passed locally, pending group replay":
            attempt["reason"] = (
                "installed"
                if any(
                    r["root"] == attempt["root"]
                    and r.get("donor") == attempt.get("key")
                    for r in installed
                )
                else "group or replay rejected"
            )
    report = {
        "attempts": [
            a
            for a in decisions
            if a["reason"] != "available, not tried"
            or not any(
                b.get("root") == a["root"] and b.get("key") == a["key"] and "parts" in b
                for b in decisions
            )
        ],
        "sections": rows,
        "combinations": evidence,
        "cover": draft.report.get("payload_transfer"),
        "functional_goals": functional.verify(draft, features, paths),
        "opportunities": len(candidates),
        "before": before,
        "after": len(draft.parts),
        "installed": draft.report.get("retrofits", []),
        "connections": connections,
        "wheel_sets": draft.report.get("wheel_sets", 0),
    }
    write_json(root / "section-fits.json", report)
    return chosen, draft
