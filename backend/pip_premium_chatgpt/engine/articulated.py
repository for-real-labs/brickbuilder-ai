"""Rigid subassemblies with several differently oriented connector axes.

All fixture coordinates are relative to the receiver. Neither model names,
part order, colors nor absolute poses are used to match joints.
"""

import json
from collections import Counter, defaultdict
from functools import cache
from itertools import product

import numpy as np

from . import backfill, contact, engagement, ldraw, mechanical, parts
from .paths import DATA


def fixtures(*, seated=False):
    """Each collection uses the same mesh, capture and release tests."""
    name = "seated_fits.json" if seated else "articulated_fits.json"
    return _index(name)


@cache
def _index(name):
    index = defaultdict(list)
    for row in json.loads((DATA / name).read_text()):
        index[row["host"]].append(row)
    return dict(index)


def fits(number):
    yield from fixtures().get(number, ())
    yield from fixtures(seated=True).get(number, ())
    yield from _index("connector_fits.json").get(number, ())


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
        for fit in fits(obj.part):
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


def turntables(model):
    """Apply the ordinary turntable seat rule in the local assembly frame."""
    frames = defaultdict(list)
    for i, obj in enumerate(model):
        if obj.part in {"3680", "3679"}:
            frames[tuple(obj.xyz.round(5))].append(i)
    for group in frames.values():
        if len(group) != 2:
            raise ValueError("Incomplete or shared turntable")
        a, b = sorted(group, key=lambda k: model[k].part, reverse=True)
        base, top = model[a], model[b]
        if (
            (base.part, top.part) != ("3680", "3679")
            or not np.allclose(base.xyz, top.xyz, atol=1e-6, rtol=0)
            or not np.allclose(base.matrix[:, 1], top.matrix[:, 1], atol=1e-7, rtol=0)
        ):
            raise ValueError("Invalid turntable seat")
        yield (a, b), {"kind": "turntable", "pull": [0, -1, 0]}


def compound(model):
    # The ball and the shaft may both be occupied. A single-host catalog
    # chain cannot represent a hub carried by an articulated axle.
    numbers = {p.part for p in model}
    compound_hub = "14704" in numbers and not numbers.isdisjoint({"22484", "98585"})
    if not compound_hub and not any(
        host in numbers and any(row["part"] in numbers for row in rows)
        for host, rows in _index("connector_fits.json").items()
    ):
        return {}
    if not all(np.isfinite(p.xyz).all() and np.isfinite(p.matrix).all() for p in model):
        raise ValueError("Non-finite transform")
    joints = dict(matches(model))
    joints.update(turntables(model))
    if any(
        fit in _index("connector_fits.json").get(model[a].part, ())
        for (a, _), fit in joints.items()
    ):
        # Never route an unrelated mandatory assembly through a stud-only
        # check just because another section contains a signed connector.
        required = parts.TILTS | parts.HINGES | parts.ROLLING | parts.BALLS.keys() | {
            "14418", "3679", "3680", "60470a", "60594", "60607", "87747"
        }
        linked = {i for pair in joints for i in pair}
        if any(p.part in required and i not in linked for i, p in enumerate(model)):
            return {}
        return joints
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
    if number in {"61252", "15070", "2454", "14704", "4081b"}:
        for x in (-10, 10) if number in {"2454", "14704"} else (0,):
            studs.append((x, 0, 0, 0, -1, 0))
            holes.append((x, 120 if number == "2454" else 8, 0))
    elif number in {"3660", "3665a"}:
        # The hollow studs on the overhang start four LDU below the seating
        # plane and use a double-height stud2a primitive. The rim is at -4.
        studs = profile.studs.copy()
        studs[(studs[:, 1] == 4) & (studs[:, 2] == -20), 1] = 0
    elif number == "79389":
        studs = list(ldraw.geometry(number).studs)
        holes = [(0, 8, 0)]
    elif number == "89678":
        studs = list(ldraw.geometry(number).studs)
    elif number in {"15456", "14419", "48171"}:
        # Mechanical profiles describe the ball. The plate also has ordinary
        # top studs and matching seats one plate below each stud.
        studs = list(ldraw.geometry(number).studs)
        depth = 24 if number == "48171" else 8
        holes = [(x, depth, z) for x, _, z, *_ in studs]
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
    if number in {"3022", "15456"}:
        # A jumper stud also seats in the central underside tube.
        holes = [*holes, (0, 8, 0)]
    return np.asarray(studs).reshape(-1, 6), np.asarray(holes).reshape(-1, 3)


def keyed(point, axis):
    return tuple(np.rint(np.r_[point, axis] * 10000).astype(int))


def socket_frames(obj, holes):
    for hole in holes:
        yield obj.xyz + obj.matrix @ hole, -obj.matrix[:, 1]
    if obj.part == "41682":
        # The centered flange also has a two-stud seat perpendicular to
        # the four sockets on the main face.
        for x in (-10, 10):
            yield obj.xyz + obj.matrix @ [x, -10, 4], -obj.matrix[:, 2]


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
        for point, direction in socket_frames(obj, holes):
            key = keyed(point, direction)
            if key in sockets:
                issue("double_socket", i, sockets[key][0])
            sockets[key] = i, direction

    def link(a, b, direction, weight):
        adj[a][b] += weight
        adj[b][a] += weight
        pulls[a, b] = direction.round(7)

    for key in studs.keys() & sockets.keys():
        a, (b, d) = studs[key], sockets[key]
        if a != b:
            # A signed stud fit can describe the same seat in the reverse
            # frame. Count that clutch only once, retaining its saved pull.
            fit = joints.get((b, a))
            if fit and fit["kind"] == "stud" and np.allclose(
                model[b].matrix @ fit["pull"], -d, atol=1e-7, rtol=0
            ):
                continue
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


def ground_contacts(model, anchors, ground, issue):
    """Measure a common support plane for feet located by angled joints."""
    points = []
    for i, obj in enumerate(model):
        mesh = ldraw.geometry(obj.part).faces.reshape(-1, 3)
        heights = mesh @ obj.matrix[1] + obj.xyz[1]
        if heights.max() > ground + 0.005:
            issue("ground_interference", i)
        if i not in anchors:
            continue
        sole = mesh[np.abs(heights - ground) <= 0.005] @ obj.matrix.T + obj.xyz
        footprint = np.unique(sole[:, [0, 2]], axis=0)
        if len(footprint) < 3:
            issue("unsupported_ground_pose", i)
            continue
        center = footprint.mean(axis=0)
        # An edge or a point is not a flat foot. Inset the measured contact
        # polygon instead of using the corners of the rotated bounding box.
        if np.linalg.matrix_rank(footprint - center, tol=0.005) < 2:
            issue("unsupported_ground_pose", i)
            continue
        points.extend(map(tuple, center + 0.6 * (footprint - center)))
    return points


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
                "79389",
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
    if any(i in turned or np.max(abs(model[i].xyz - model[i].xyz.round())) > 0.001 for i in anchors):
        points = ground_contacts(model, set(anchors), ground, issue)
        margin = min(margin, physical.hull_margin(points, center))
        if margin < 0.05:
            issue("insufficient_ground_contact")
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
