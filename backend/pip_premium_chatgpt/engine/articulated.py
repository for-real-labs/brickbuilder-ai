"""Rigid subassemblies with several differently oriented connector axes.

All fixture coordinates are relative to the receiver. Neither model names,
part order, colors nor absolute poses are used to match joints.
"""

import json
from collections import Counter, defaultdict
from functools import cache
from itertools import product

import numpy as np

from . import backfill, contact, engagement, mechanical, parts
from .paths import DATA


@cache
def fixtures(*, seated=False):
    """Each collection uses the same mesh, capture and release tests."""
    name = "seated_fits.json" if seated else "articulated_fits.json"
    index = defaultdict(list)
    for row in json.loads((DATA / name).read_text()):
        index[row["host"]].append(row)
    return dict(index)


def matches(model):
    """Find exact mounted pairs before allowing a local subassembly frame."""
    buckets = defaultdict(list)
    for i, obj in enumerate(model):
        # A rounded LDraw coordinate can land on the other side of a cell
        # boundary from the calculated mount, even within the fit tolerance.
        cells = [{round(x - 1e-5), round(x + 1e-5)} for x in obj.xyz]
        for cell in product(*cells):
            buckets[obj.part, cell].append(i)
    for i, obj in enumerate(model):
        for fit in (*fixtures().get(obj.part, ()), *fixtures(seated=True).get(obj.part, ())):
            origin = obj.xyz + obj.matrix @ fit["offset"]
            candidates = buckets.get(
                (fit["part"], tuple(np.rint(origin).astype(int))), ()
            )
            for j in candidates:
                child = model[j]
                if i == j or np.max(abs(child.xyz - origin)) > 1e-5:
                    continue
                frame = obj.matrix @ np.reshape(fit["rotation"], (3, 3))
                if np.max(abs(child.matrix - frame)) > 1e-7:
                    continue
                if mechanical.signature(child.part, fit) != fit["signature"]:
                    raise ValueError("Changed connector geometry for " + child.part)
                if not engagement.verify(
                    obj.part,
                    child.part,
                    fit["kind"],
                    tuple(fit["offset"]),
                    tuple(fit["rotation"]),
                    tuple(fit["pull"]),
                ):
                    raise ValueError(f"Unverified connector {obj.part} to {child.part}")
                yield (i, j), fit


def compound(model):
    # The ball and the shaft may both be occupied. A single-host catalog
    # chain cannot represent a hub carried by an articulated axle.
    numbers = {p.part for p in model}
    if "14704" not in numbers or not ({"22484", "98585"} & numbers):
        return {}
    if not all(np.isfinite(p.xyz).all() and np.isfinite(p.matrix).all() for p in model):
        raise ValueError("Non-finite transform")
    joints = dict(matches(model))
    for (a, b), fit in joints.items():
        if fit["kind"] == "ball" and (
            any(
                child == b and link["kind"] == "bar"
                for (_, child), link in joints.items()
            )
            or any(
                host == b and link["kind"] == "axle"
                for (host, _), link in joints.items()
            )
        ):
            return joints
    return {}


@cache
def sites(number):
    """Additional mating surfaces on parts whose stock mount uses another face."""
    profile = parts.profile(number)
    studs, holes = list(profile.studs), list(profile.sockets)
    if number in {"61252", "15070", "2454", "14704"}:
        for x in (-10, 10) if number in {"2454", "14704"} else (0,):
            studs.append((x, 0, 0, 0, -1, 0))
            holes.append((x, 120 if number == "2454" else 8, 0))
    elif number in {"2654a", "11203"}:
        studs.extend((x, 0, z, 0, -1, 0) for x in (-10, 10) for z in (-10, 10))
    elif number == "4595":
        for z in (-10, 10):
            holes.append((0, 16, z))
            studs.append((0, 0, z, 0, -1, 0))
            studs.extend((10 * s, 10, z, s, 0, 0) for s in (-1, 1))
    elif number in ("6091", "13547"):
        holes.append((0, 16, 0))
    elif number == "28192":
        holes.append((0, 8, 0))
    elif number == "22385":
        holes.append((0, 8, 10))
    return np.asarray(studs).reshape(-1, 6), np.asarray(holes).reshape(-1, 3)


def keyed(point, axis):
    return tuple(np.rint(np.r_[point, axis] * 10000).astype(int))


def connect(model, joints, issue):
    studs, sockets = {}, {}
    adj = [Counter() for _ in model]
    pulls = {}
    for i, obj in enumerate(model):
        pins, holes = sites(obj.part)
        for stud in pins:
            key = keyed(obj.xyz + obj.matrix @ stud[:3], obj.matrix @ stud[3:])
            if key in studs:
                issue("double_stud", i, studs[key])
            studs[key] = i
        for hole in holes:
            key = keyed(obj.xyz + obj.matrix @ hole, -obj.matrix[:, 1])
            if key in sockets:
                issue("double_socket", i, sockets[key])
            sockets[key] = i

    def link(a, b, direction, weight):
        adj[a][b] += weight
        adj[b][a] += weight
        pulls[a, b] = direction.round(7)

    for key in studs.keys() & sockets.keys():
        a, b = studs[key], sockets[key]
        if a != b:
            d = -model[b].matrix[:, 1]
            if b not in adj[a] and not engagement.stud_fit(model[a], model[b], d):
                issue("unverified_stud_fit", a, b)
                continue
            link(a, b, d, 1)
    for (a, b), fit in joints.items():
        if b in adj[a]:
            issue("occupied_connector", a, b)
            continue
        # Hinges, captured pins and clips use the same two-point weight
        # as the existing articulated planner. Single studs count once.
        single = fit["kind"] in ("insert", "stem", "center", "stud", "back", "stud_pin")
        link(a, b, model[a].matrix @ fit["pull"], 1 if single else 2)
    return adj, pulls


def analyze(model, joints, planning, replay):
    """Check an articulated build in world coordinates, including saved moves."""
    from . import physical
    from .assembly import NoSequence, Planner, Sequence
    from .oriented import Body

    errors = []

    def issue(reason, *indices):
        if len(errors) < 100:
            errors.append([reason, *indices])

    bodies, boxes, normals = [], [], []
    turned, fixed = set(), set()
    occupied = set()
    linked = {k for pair in joints for k in pair}
    for i, obj in enumerate(model):
        r = obj.matrix
        if np.max(abs(obj.xyz)) > 10000:
            raise ValueError("Invalid placement on part " + str(i))
        if (
            not np.allclose(r.T @ r, np.eye(3), atol=1e-7, rtol=0)
            or np.linalg.det(r) < 0
        ):
            raise ValueError("Invalid rotation on part " + str(i))
        pose = (obj.part, tuple(obj.xyz.round(5)), tuple(r.round(7).flat))
        if pose in occupied:
            issue("duplicate_placement", i)
        occupied.add(pose)
        if obj.color not in parts.colors(obj.part):
            issue("unverified_color", i)
        body = Body.from_profile(obj, parts.profile(obj.part))
        bodies.append(body)
        boxes.append(tuple(np.concatenate(body.box()).round(3).tolist()))
        normals.append(physical.joint(-r[:, 1]))
        if not physical.axial(r):
            turned.add(i)
        if obj.part in parts.ROLLING:
            issue("unsupported_bearing_pose", i)
        if mechanical.has_profile(obj.part) and obj.part not in parts.APPROVED:
            fixed.add(i)
            if i not in linked and obj.part not in {
                "15070",
                "2454",
                "2654a",
                "11203",
                "14704",
                "61252",
            }:
                issue("missing_backfill_support", i)

    adj, pulls = connect(model, joints, issue)
    groups = physical.components(adj)
    if len(groups) != 1:
        issue("disconnected", *(g[0] for g in groups[1:9]))
    ground, anchors, center, margin = physical.support(
        model,
        boxes,
        bodies,
        turned,
        {i for i, p in enumerate(model) if p.part in backfill.FOUNDATIONS},
        fixed,
        normals,
        issue,
    )
    for i in anchors:
        root = model[i]
        if i in turned or np.max(abs(root.xyz - root.xyz.round())) > 0.001:
            issue("unsupported_ground_pose", i)
    weak = physical.bridges(adj) if len(groups) == 1 else []
    surfaces = plan = None
    order = []
    if not errors:
        surfaces = contact.inspect(
            model, {tuple(sorted(pair)) for pair in joints}, issue
        )
        surfaces["mechanical_fits"] = len(joints)
    if planning and not errors:
        try:
            solver = Planner(
                model, adj, pulls, {}, {}, {}, range(len(model)), pulls=pulls
            )
            moves = solver.plan() if replay is None else replay
            plan = solver.verify(moves)
            order = Sequence(moves)
            if replay is not None and order != list(range(len(model))):
                issue("invalid_replay_order")
        except NoSequence as exc:
            issue("no_connected_sequence", *exc.args)

    kinds = Counter(row["kind"] for row in joints.values())
    report = {
        "valid": not errors,
        "exportable": bool(not errors and not weak and plan and surfaces),
        "surfaces": surfaces,
        "assembly": plan,
        "parts": len(model),
        "types": len({(p.part, p.color) for p in model}),
        "components": len(groups),
        "group_sizes": [len(g) for g in groups[:20]],
        "joints": len(pulls),
        "stud_contacts": len(pulls) - len(joints),
        "clutch_points": sum(map(sum, (a.values() for a in adj))) // 2,
        "mechanical_connections": dict(kinds),
        "locking_hinges": kinds["snap"],
        "clip_hinges": kinds["clip"],
        "tilt_hinges": kinds["hinge"],
        "lattice_frames": 0,
        "ball_joints": kinds["ball"],
        "joint_pairs": [(b, a) for (a, b), fit in joints.items() if fit["kind"] in {"ball", "hinge", "clip", "snap"}],
        "pivots": 0,
        "leaf_sprays": 0,
        "vertical_rotors": 0,
        "min_arch_clearance_ldu": None,
        "wheel_sets": 0,
        "ground_y_ldu": ground,
        "support_parts": len(anchors),
        "center_xz_ldu": [round(k, 2) for k in center],
        "stability_margin_ldu": round(margin, 2),
        "weak_links": weak,
        "errors": errors,
    }
    return report, groups, order, adj
