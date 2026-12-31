"""Try real bearings under entire, previously rigid sections and replay exact fits."""

import json
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import chain, islice

import numpy as np

from . import (
    assemblies,
    brickwith,
    opportunities,
    panel_fitting,
    parts,
    physical,
    travel,
)
from .ldraw import Instance
from .paths import write_json

HOSTS = {k: v for k, v in opportunities.HOSTS.items() if k != "wheel"}
ALTERNATIVES = {
    "tilt": ("clip", "locking"),
    "locking": ("tilt", "clip"),
    "clip": ("tilt", "locking"),
    "ball": ("tilt", "clip"),
}
MECHANISMS = (
    parts.ROLLING
    | parts.HINGES
    | parts.TILTS
    | set(parts.BALLS)
    | {"14418", "3679", "3680", "60470a"}
)


def split(model, name):
    load, core = [], []
    for piece in model:
        (load if piece.section == name else core).append(piece)
    if (
        not core
        or not load
        or len(load) > 160
        or len(model) > 7997
        or any(p.part in MECHANISMS for p in load)
    ):
        raise ValueError("Expected an independent rigid load")
    return core, load


def sites(model, sockets=False):
    for p in model:
        spec = parts.profile(p.part)
        for pt in spec.sockets if sockets else spec.studs:
            normal = -p.matrix[:, 1] if sockets else p.matrix @ pt[3:]
            if np.array_equal(normal, physical.UP):
                yield physical.joint(p.xyz + p.matrix @ pt[:3])


def seat_pairs(points, heading):
    delta = parts.rotation(heading)[:, 0] * 10
    for p in points:
        if tuple(p + 2 * delta) in points:
            yield tuple(p + delta)


def receiver(key, number):
    """Take the first matching bearing from a verified multi-bearing branch.
    Keep its exact stop, clocking and common pivot. The load is independently drawn.
    """
    module = assemblies.resolve(key)
    if not module.leaves or module.pieces[0].part != number:
        raise ValueError("Incompatible donor")
    host = module.pieces[0]
    for leaf in module.pieces[module.roots : module.roots + module.leaves]:
        spec = travel.axis(host, leaf)
        if spec and np.linalg.norm(leaf.xyz - host.xyz) < 65:
            return host, leaf
    raise ValueError("No registered pivot")


def fixture(method, heading, center, color, rise, name, donor=""):
    """Build the receiver from its lower clutch datum. Return the payload frame."""
    frame = parts.rotation(heading)
    bracket = "Mount / " + name
    extra = []
    if rise:
        extra.append(
            Instance(
                "3023b", parts.match("3023b", color), center - [0, 8, 0], frame, bracket
            )
        )
        center = extra[0].xyz
    number = HOSTS[method]
    height = parts.profile(number).sockets[0][1]
    host = Instance(
        number, parts.match(number, color), center - [0, height, 0], frame, bracket
    )
    if donor:
        root, leaf = receiver(donor, number)
        transform = frame @ root.matrix.T
        fitted = replace(
            leaf,
            xyz=host.xyz + transform @ (leaf.xyz - root.xyz),
            matrix=transform @ leaf.matrix,
            section=bracket,
        )
        return extra + [host, fitted], fitted.xyz, fitted.matrix
    if method == "side":
        target = host.xyz + frame @ [0, 10, -10]
        turn = frame @ parts.tilt_rotation(90).round()
        return extra + brickwith.expand(host), target, turn
    if method == "tilt":
        if heading in ("L", "R"):
            leaf = parts.roof_lid(host, heading, 18)
        else:
            leaf = parts.pivot_lid(host, 12 if heading == "B" else -12)
    elif method == "locking" and heading == "B":
        leaf = parts.locking_leaf(host, 22.5)
    elif method == "clip" and heading == "F":
        leaf = parts.clipped_leaf(host, 0)
    elif method == "spin":
        leaf = Instance("3679", 71, host.xyz, frame, bracket)
    elif method == "ball":
        rotation = frame @ parts.tilt_rotation(-90).round() @ parts.rotation("R")
        pivot = host.xyz + frame @ parts.BALLS[host.part]
        leaf = Instance(
            "14418",
            parts.match("14418", color),
            pivot - rotation @ parts.SOCKET_CENTER,
            rotation,
            bracket,
        )
    else:
        raise ValueError("Unsupported bearing orientation")
    return extra + [host, leaf], leaf.xyz, leaf.matrix


def proposals(model, name, method, donor=""):
    core, load = split(model, name)
    occupied = set(sites(core, True))
    exposed = set(sites(core)) - occupied
    bottom = set(sites(load, True)) - set(sites(load))
    contacts = bottom & exposed
    if not contacts:
        return
    center = np.mean(sorted(contacts), axis=0)
    exposed = {s for s in exposed if np.max(abs(s - center)) < 80}
    bottom = {s for s in bottom if np.max(abs(s - center)) < 100}

    def near(points):
        return sorted(points, key=lambda p: (np.linalg.norm(center - p), p))[:8]

    sample = np.array([p.xyz for p in load[:: max(1, len(load) // 12)]])
    anchors = {yaw: near(seat_pairs(bottom, yaw)) for yaw in "BFLR"}
    variants = []
    headings = {"clip": "F", "locking": "B", "spin": "B"}.get(method, "BFLR")
    if donor:
        host, _ = receiver(donor, HOSTS[method])
        headings = [d for d in headings if np.allclose(host.matrix, parts.rotation(d))]
    for direction in headings:
        hosts = near(seat_pairs(exposed, direction))
        if method == "spin":
            hosts = [
                tuple(np.add(p, [0, 0, 10]))
                for p in hosts
                if tuple(np.add(p, [0, 0, 20])) in hosts
            ]
        for origin in hosts:
            if abs(center[1] - origin[1]) > 8 or np.linalg.norm(center - origin) > 55:
                continue
            for rise in (0,) if method == "spin" else (0, 1):
                _, target, frame = fixture(
                    method,
                    direction,
                    np.array(origin),
                    load[0].color,
                    rise,
                    name,
                    donor,
                )
                for yaw in "BFLR":
                    rot = frame @ parts.rotation(yaw).T
                    for anchor in anchors[yaw]:
                        if method == "spin":
                            anchor = tuple(anchor + parts.rotation(yaw)[:, 2] * 10)
                        # Prefer a small displacement of the endpoints, not just the pivot.

                        shift = np.linalg.norm(
                            (sample - anchor) @ rot.T + target - sample, axis=1
                        )
                        if shift.max() > 80 or shift.mean() > 56:
                            continue
                        score = (
                            shift.mean()
                            + rise * 5
                            + np.linalg.norm(center - origin) * 0.1
                        )
                        variants.append(
                            (
                                score,
                                [name, method, direction, yaw, rise, *origin, *anchor],
                            )
                        )
    for _, args in sorted(variants):
        yield [v.item() if isinstance(v, np.generic) else v for v in args] + (
            [donor] if donor else []
        )


def upright(draft, args):
    donor = ""
    if len(args) == 12 and isinstance(args[-1], str):
        args, donor = args[:-1], args[-1]
    if not draft.ready() or len(args) != 11:
        raise ValueError("Invalid section fit")
    name, method, direction, yaw, rise, *coords = args
    if (
        not isinstance(name, str)
        or method not in HOSTS
        or direction not in parts.DIRS
        or yaw not in parts.DIRS
        or rise not in (0, 1)
        or not all(isinstance(x, (int, float)) for x in coords)
    ):
        raise ValueError("Invalid mounting parameters")
    core, load = split(draft.parts, name)
    hardware, target, frame = fixture(
        method, direction, np.array(coords[:3]), load[0].color, rise, name, donor
    )
    turn = frame @ parts.rotation(yaw).T
    moved = [
        replace(p, xyz=target + turn @ (p.xyz - coords[3:]), matrix=turn @ p.matrix)
        for p in load
    ]
    model = core + hardware + moved
    return model, set(range(len(core) + len(hardware) - 1, len(model)))


def apply(draft, args):
    if not draft.ready() or len(args) < 2:
        raise ValueError("Expected a verified core and mounting parameters")
    method = args[1]
    if method == "pivot":
        graph = physical.analyze(draft.parts, planning=False)[3]
        model, expected = panel_fitting.install(draft.parts, args, graph)
        last = len(model) - 1
    else:
        model, expected = upright(draft, args)
        last = min(expected)
    report, _, order, graph = physical.analyze(model)
    if not report["exportable"] or not report["assembly"]["replay_verified"]:
        raise ValueError("Unbuildable attachment")
    if method == "side":
        if not any(i > last for i in graph[last]):
            raise ValueError("No side connection")
    else:
        pairs = travel.bearings(model, report, graph)
        if last not in pairs or not travel.test_motion(
            model, graph, pairs, last, expected=expected
        ):
            raise ValueError("No verified travel for complete payload")
    for k in (
        "study_adaptation",
        "figure_adaptation",
        "assembly_transfers",
        "payload_transfer",
    ):
        if k in draft.report:
            report[k] = draft.report[k]
    return replace(draft, parts=model, report=report, order=order, raw=model)


def replay(draft, commands):
    for args in commands:
        draft = apply(draft, args)
    return draft


def terms(label):
    names = {word.removesuffix("s") for word in assemblies.words(label)}
    for word in tuple(names):
        for prefix in ("fore", "hind", "upper", "lower", "left", "right"):
            if word.startswith(prefix) and len(word) >= len(prefix) + 4:
                names.add(word[len(prefix) :])
    return names - {
        "left",
        "right",
        "front",
        "back",
        "upper",
        "lower",
        "main",
        "side",
        "rear",
        "new",
    }


def assessment(name, plans):
    labels = terms(name)
    options = [(len(labels & terms(p["section"])), p) for p in plans]
    score, plan = max(options, key=lambda row: row[0], default=(0, None))
    if (
        name.strip()
        .lower()
        .startswith(("fixed:", "scene:", "mount /", "adapter /", "assembly /"))
    ):
        return {"method": "rigid", "reason": "Preserve fixed section"}
    if score:
        return {k: plan[k] for k in ("id", "method", "reason", "explicit") if k in plan}
    return opportunities.construction({"section": name})


def moves(draft):
    _, _, _, graph = physical.analyze(draft.parts, planning=False)
    return list(travel.inspect(draft.parts, draft.report, graph))


def evidence(draft, checks, graph=None, motion=()):
    """Only count real mates from the validated model. Indices are in Lua order."""
    report, model = draft.report, draft.parts
    if graph is None:
        graph = physical.analyze(model, planning=False)[3]
    contacts = defaultdict(Counter)
    measured = {}
    if report["surfaces"].get("mechanical_fits"):
        from . import articulated

        measured = articulated.compound(model)
        for (i, j), fit in measured.items():
            for name in {model[i].section, model[j].section}:
                contacts[name][fit["kind"]] += 1
    for i, j in travel.bearings(model, report, graph).items():
        if (j, i) in measured:
            continue
        family = {
            "44567b": "locking",
            "3938": "tilt",
            "60470a": "clip",
            "14418": "ball",
            "3679": "spin",
        }.get(model[i].part, "handle")
        for name in {model[i].section, model[j].section}:
            contacts[name][family] += 1
    for i, p in enumerate(model):
        if p.part in parts.SIDE:
            for j in graph[i]:
                if abs(p.matrix[:, 1] @ model[j].matrix[:, 1]) < 1e-6:
                    contacts[model[j].section]["side"] += 1
        if p.part in parts.TIRES:
            contacts[p.section]["wheel"] += 1
    for row in checks:
        name = row["section"]
        row["connections"] = dict(contacts[name])
        row["moved_by"] = [
            m["leaf_index"] for m in motion if m["verified"] and name in m["sections"]
        ]
    return {
        k: report[k]
        for k in (
            "tilt_hinges",
            "locking_hinges",
            "clip_hinges",
            "ball_joints",
            "pivots",
            "wheel_sets",
            "mechanical_connections",
        )
        if k in report
    }


def carries_section(model, group, name, total):
    return 2 * sum(model[i].section == name for i in group) >= total


def automate(design, chosen, draft, records):
    from .review import eligible, stage

    root = design.path
    plans = [
        dict(
            id=f["id"],
            section=f["section"],
            explicit=bool(f.get("construction")),
            **opportunities.construction(f),
        )
        for f in design.target or []
    ]
    sections = defaultdict(list)
    for piece in draft.parts:
        sections[piece.section].append(piece.part)
    checks = []
    for name, numbers in sections.items():
        checks.append(
            dict(section=name, pieces=len(numbers), **assessment(name, plans))
        )
    graph = physical.analyze(draft.parts, planning=False)[3]
    before = list(travel.inspect(draft.parts, draft.report, graph))
    record = {
        "before": chosen,
        "sections": checks,
        "motion": before,
        "installed": [],
        "verified": evidence(draft, checks, graph, before),
    }
    current = draft
    options = root / "assembly-options.json"
    offered = json.loads(options.read_text()) if options.is_file() else []
    donors = {}
    for item in offered:
        n = item["ids"][0]
        if n not in HOSTS.values() or n in donors:
            continue
        try:
            receiver(item["key"], n)
        except (ValueError, KeyError, OSError):
            continue
        donors[n] = item["key"]
    remaining = 28 if len(draft.parts) <= 1200 else 0
    labels = {row["section"]: row for row in checks}
    mounted = set()
    # A broad panel may expose dozens of similar seats. Give intended
    # movements priority and share the search across independent loads.
    panels = panel_fitting.panels(draft.parts, graph)
    attempts = Counter()
    carried = {i for m in before if m["verified"] for i in m["indices"]}

    def priority(candidate):
        index, group, _ = candidate
        row = labels[draft.parts[index].section]
        return (not row.get("explicit"), "id" not in row, -len(group))

    for index, group, center in sorted(panels, key=priority):
        if index in mounted or attempts[index] >= 4 or group & carried:
            continue
        name = draft.parts[index].section
        row = labels[name]
        if any(
            labels[draft.parts[j].section]["reason"] == "Preserve fixed section"
            or (
                labels[draft.parts[j].section].get("explicit")
                and labels[draft.parts[j].section]["method"] == "rigid"
            )
            for j in group
        ):
            continue
        # A badge, end cap or knob can be a real movable branch while the
        # named load stays fixed. Require the section, or one paired half.
        if not carries_section(draft.parts, group, name, len(sections[name])):
            continue
        if not row.get("explicit") and len(group) < 6 and "id" in row:
            continue
        if row["method"] not in ("spin", "clip", "tilt", "locking", "ball"):
            # Probe unsupported overhangs on a compact interface, even on
            # older designs that supplied no construction intent.
            reach = max(np.linalg.norm(draft.parts[j].xyz - center) for j in group)
            centroid = np.mean([draft.parts[j].xyz for j in group], axis=0)
            if (
                row.get("explicit")
                or row["method"] != "rigid"
                or len(sections[name]) > 160
                or reach < 80
                or np.linalg.norm(centroid - center) < 40
            ):
                continue
            row["probe"] = "long lateral overhang"
        if not remaining or len(record["installed"]) >= 4:
            break
        args = [name, "pivot", index, *map(float, center)]
        remaining -= 1
        attempts[index] += 1
        row["panel_trials"] = row.get("panel_trials", 0) + 1
        try:
            trial = apply(current, args)
        except ValueError:
            continue
        current = trial
        record["installed"].append(args)
        mounted.add(index)

    for row in sorted(checks, key=lambda r: not r.get("explicit")):
        name, method = row["section"], row["method"]
        if (
            method not in HOSTS
            or not name
            or row.get("panel_trials")
            or any(current.parts[j].section == name for j in mounted)
            or len(sections[name]) > 160
            or len(sections) == 1
            or set(sections[name]) & MECHANISMS
        ):
            continue
        if any(name in m.get("sections", ()) for m in before):
            continue
        if len(record["installed"]) >= 4 or not remaining or len(draft.parts) > 1200:
            row["result"] = "search limit"
            continue
        row["trials"] = 0
        for kind in (method, *ALTERNATIVES.get(method, ())):
            candidates = proposals(current.parts, name, kind)
            if key := donors.get(HOSTS[kind]):
                candidates = chain(
                    islice(proposals(current.parts, name, kind, key), 2), candidates
                )
            for args in islice(candidates, min(6, remaining)):
                remaining -= 1
                row["trials"] += 1
                try:
                    trial = apply(current, args)
                except ValueError:
                    continue
                record["installed"].append(args)
                current = trial
                break
            else:
                continue
            break
    if record["installed"]:
        code = (root / chosen / "design.lua").read_text()
        for args in record["installed"]:
            code += "\nfitSection(" + json.dumps(args, ensure_ascii=False)[1:-1] + ")\n"
        fitted, info = stage(root, "mounted", code)
        if (
            fitted
            and eligible(info)
            and [p.line() for p in fitted.parts] == [p.line() for p in current.parts]
        ):
            after = moves(fitted)
            preserved = [m["sections"] for m in after if m["verified"]]
            prior = Counter(
                (m["leaf"], tuple(m["sections"])) for m in before if m["verified"]
            )
            now = Counter(
                (m["leaf"], tuple(m["sections"])) for m in after if m["verified"]
            )
            if (
                prior <= now
                and now.total()
                >= prior.total() + sum(a[1] != "side" for a in record["installed"])
                and all(
                    a[1] == "side" or any(a[0] in names for names in preserved)
                    for a in record["installed"]
                )
            ):
                records["mounted"] = info
                record["motion"] = after
                record["verified"] = evidence(fitted, checks, motion=after)
                write_json(root / "section-fitting.json", record)
                return "mounted", fitted
        record["rejected"] = record.pop("installed")
        record["installed"] = []
    write_json(root / "section-fitting.json", record)
    return chosen, draft
