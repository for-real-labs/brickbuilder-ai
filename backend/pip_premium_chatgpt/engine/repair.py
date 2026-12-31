"""Localized repairs. Never publish a disconnected result or silently discard major assemblies."""

from .bond import bind_courses, reinforce, seam, widen
from .build import Draft, Plan, direction, integer, volume
from .parts import BALLS, ROLLING, colors, profile, rectangles, standard
from .physical import UP, analyze, axial, components, ints
from .sandbox import interpret


def _lattice(parts, groups):
    occupied = set()
    tops, bots = {}, {}
    for group, indices in enumerate(groups):
        for i in indices:
            p = parts[i]
            spec = profile(p.part)
            if p.part in ROLLING or ints(-p.matrix[:, 1]) != UP or not axial(p.matrix):
                continue

            def coord(pt, p=p):
                x, y, z = ints(p.xyz + p.matrix @ pt)
                return (x // 20, z // 20, -y // 8)

            for stud in spec.studs:
                if ints(p.matrix @ stud[3:]) == UP:
                    tops[coord(stud[:3])] = group, i
            for socket in spec.sockets:
                bots[coord(socket)] = group, i
            a = ints(p.xyz + p.matrix @ spec.low)
            b = ints(p.xyz + p.matrix @ spec.high)
            x, z, y = (
                (min(a[0], b[0]) + 10) // 20,
                (min(a[2], b[2]) + 10) // 20,
                -max(a[1], b[1]) // 8,
            )
            w, d = round(abs(b[0] - a[0]) / 20), round(abs(b[2] - a[2]) / 20)
            occupied.update(volume(x, z, y, w, d, spec.height))
    return (
        occupied,
        {k: v for k, v in tops.items() if k not in occupied},
        {k: v for k, v in bots.items() if (k[0], k[1], k[2] - 1) not in occupied},
    )


def ties(parts, groups):
    """Search in both directions from disconnected components for empty plate runs."""
    occupied, tops, bots = _lattice(parts, groups)
    candidates = []
    for top, surface in ((True, tops), (False, bots)):
        for (x, z, y), (g, i) in surface.items():
            if not g:
                continue
            if not top:
                for depth in range(1, 8):
                    t = (x, z, y - depth)
                    if t in occupied:
                        break
                    if t in tops:
                        other, j = tops[t]
                        if other != g:
                            candidates.append(
                                (0.75 * depth, g, other, t, (1, 1, depth), parts[i].color)
                            )
                        break
            level = y if top else y - 1
            if level < 0:
                continue
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for length in range(2, 7):
                    a, b = x + dx * (length - 1), z + dz * (length - 1)
                    if (a, b, level) in occupied:
                        break
                    near = surface.get((a, b, y))
                    if not near or near[0] == g:
                        continue
                    w, d = 1 + abs(x - a), 1 + abs(z - b)
                    if ("plate", w, d) not in rectangles():
                        continue
                    c = parts[i].color
                    penalty = (
                        (length - 1) * 1.1
                        + (0.35 if top else 0)
                        + (0.2 if c != parts[near[1]].color else 0)
                    )
                    candidates.append(
                        (penalty, g, near[0], (min(a, x), min(b, z), level), (w, d, 1), c)
                    )
    roots = list(range(len(groups)))

    def root(k):
        while k != roots[k]:
            k = roots[k]
        return k

    results = []
    for _cost, g, other, (x, z, y), (w, d, h), color in sorted(candidates):
        if root(g) == root(other) or any(k in occupied for k in volume(x, z, y, w, d, h)):
            continue
        roots[root(g)] = root(other)
        occupied.update(volume(x, z, y, w, d, h))
        while h:
            k = "brick" if h >= 3 else "plate"
            number, dr = rectangles()[k, w, d]
            results.append(standard(number, x, z, y, color, dr, "Tie"))
            step = profile(number).height
            h -= step
            y += step
    return results


def remedy(parts, changes, prior=None):
    assessed = prior or analyze(parts)
    result, groups, order, _ = assessed
    if any(e[0] not in ("disconnected", "balance") for e in result["errors"]):
        return parts, result, order
    if len(groups) > 1 or result["weak_links"]:
        parts, result, groups, order = reinforce(parts, changes, prior=assessed, passes=5)
    if result["valid"]:
        return parts, result, order
    if all(e[0] in ("disconnected", "balance") for e in result["errors"]):
        for _ in range(3):
            extra = ties(parts, groups)
            if not extra:
                break
            if len(extra) > min(600, len(parts) * 0.4 + 8):
                break
            trial = parts + extra
            test, grp, seq, _ = analyze(trial)
            reject = {
                i
                for e in test["errors"]
                if e[0] in ("collision", "surface_collision", "blocked_stud", "stud_collision")
                for i in e[1:]
                if i >= len(parts)
            }
            if reject:
                trial = [p for i, p in enumerate(trial) if i not in reject]
                test, grp, seq, _ = analyze(trial)
            if len(grp) >= len(groups) or any(
                e[0] not in ("disconnected", "balance") for e in test["errors"]
            ):
                break
            changes.append(
                dict(
                    action="bridge",
                    added=len(trial) - len(parts),
                    examples=[p.line() for p in trial[len(parts) : len(parts) + 5]],
                )
            )
            parts, result, groups, order = trial, test, grp, seq
            if result["valid"]:
                break
        if len(groups) > 1:
            lose = set(i for g in groups[1:] for i in g)
            if len(lose) <= min(
                max(40, min(80, 0.015 * len(parts))), 0.045 * len(parts)
            ) and not any(parts[i].part in ROLLING or parts[i].part in BALLS for i in lose):
                kept = [p for j, p in enumerate(parts) if j not in lose]
                check, _, seq, _ = analyze(kept)
                if check["valid"]:
                    changes.append(
                        dict(
                            action="remove loose details",
                            count=len(lose),
                            removed=[parts[i].line() for i in sorted(lose)],
                        )
                    )
                    return kept, check, seq
    return parts, result, order


ARCH_FIXTURES = {
    "archLip",
    "archPair",
    "wheelFlare",
    "archFlare",
    "archCurve",
    "closeFlare",
    "offsetFlare",
    "slenderFlare",
    "layeredFlare",
}

# Preserve eye assemblies even when another part obstructs their outward face.
# An unresolved conflict must reach the revision step, never turn into a blank wall.
EYES = {
    "recessedPupil",
    "pupils",
    "eye",
    "iris",
    "ring",
    "songbird",
    "glint",
    "amber",
    "brightEye",
    "insetEye",
    "flushEye",
    "framedEye",
}


def clear_eye_studs(plan, ids, errors):
    """Tile a plain ledge directly below a flush eye without changing its shape."""
    blocked = {ids[e[2]] for e in errors if e[0] == "blocked_stud"}
    count = 0
    for stamp in sorted(blocked - {None}):
        kind, args = plan.requests[stamp]
        if kind != "face" or args[5] not in ("flushEye", "framedEye"):
            continue
        x, z, y = map(integer, args[:3])
        x += 1 if direction(args[3]) == "R" else -1
        d = 6 if args[5] == "framedEye" else 4
        ledge = list(volume(x, z, y - 1, 1, d, 1))
        if any(key not in plan.cells or key in plan.where for key in ledge):
            continue
        if any((a, b, h + 1) in plan.cells for a, b, h in ledge):
            continue
        # Sidewalls can transition from a dark nape to a pale cheek.
        # Cover each color run with the longest available matching tiles.
        tiles = []
        i = 0
        while i < d:
            color, section = plan.cells[ledge[i]]
            for n in range(d - i, 0, -1):
                tile = rectangles().get(("tile", 1, n))
                if (
                    tile
                    and color in colors(tile[0])
                    and all(plan.cells[k][0] == color for k in ledge[i : i + n])
                ):
                    tiles.append((section, z + i, n, color))
                    i += n
                    break
            else:
                break
        if i < d:
            continue
        for section, start, length, color in tiles:
            plan.section = section
            plan.command("tile", x, start, y - 1, 1, length, color)
        count += 1
    return count


def construct(source, repair=True, *, methods=None):
    cmds = interpret(source, methods=methods)
    seats = [c for c in cmds if c[0] == "seatSection"]
    if seats:
        from .section_motion import replay

        if (
            len(seats) > 6
            or cmds[-len(seats) :] != seats
            or len(cmds) == len(seats)
            or any(
                len(c) not in (3, 4) or (len(c) == 4 and not isinstance(c[3], str))
                for c in seats
            )
        ):
            raise ValueError("Expected one to six final section placements")
        draft = _with_payload(cmds[: -len(seats)], repair)
        for _, *placement in seats:
            draft = replay(draft, *placement)
        return draft
    return _with_payload(cmds, repair)


def _with_payload(cmds, repair):
    if cmds and cmds[-1][0] == "carryPayload":
        from . import assembly_payload, assemblies

        if (
            len(cmds) < 2
            or len(cmds[-1]) < 2
            or cmds[-1][2:] not in ([], ["close"])
            or not isinstance(cmds[-1][1], str)
        ):
            raise ValueError("Expected one payload reference")
        module = assemblies.resolve(cmds[-1][1])
        original = _with_grafts(cmds[:-1], repair)
        poses = assembly_payload.candidates(original, [module.describe()])
        if not poses:
            raise ValueError("Could not replay attached payload")
        if len(cmds[-1]) == 3:
            from .closure import rebuild

            result = rebuild(poses[0])
            if not result:
                raise ValueError("Cannot replay closed cover")
            return result
        return poses[0]
    return _with_grafts(cmds, repair)


def _with_grafts(cmds, repair):
    grafts = [cmd for cmd in cmds if cmd[0] == "graft"]
    core = [cmd for cmd in cmds if cmd[0] != "graft"]
    if not core:
        raise ValueError("Build an assembly support first")
    draft = _compile(core, repair)
    if repair and any(e[0] == "unseated_ball" for e in draft.report["errors"]):
        from .joint_repair import reconnect

        draft = reconnect(draft)
    if grafts:
        from .assemblies import install

        return install(draft, grafts)
    return draft


def _compile(cmds, repair):
    if cmds[0][0] == "editStudy":
        from .study_edits import compile_edits

        return compile_edits(cmds)
    if cmds[0][0] == "adaptFigure":
        from .figure_edits import compile_edits

        return compile_edits(cmds)
    if any(cmd[0] == "reviewedModel" for cmd in cmds):
        from .reviewed_build import compile_model

        if len(cmds) != 1:
            raise ValueError("reviewedModel already builds a complete assembly")
        return compile_model(cmds[0][1:])
    if any(cmd[0] == "seatedFigure" for cmd in cmds):
        from .figure_draft import compile_figure

        if len(cmds) != 1:
            raise ValueError("seatedFigure builds a complete model including its seat")
        return compile_figure(cmds[0][1:])
    if cmds and cmds[-1] == ["fitStock", "continuous"]:
        from .continuous import compact

        original = _requested(cmds[:-1], repair)
        if not original.ready():
            raise ValueError("Only pack an eligible original assembly")
        parts = compact(original.parts)
        saved = len(original.parts) - len(parts)
        if not saved:
            raise ValueError("No compatible runs of supports")
        report, _, order, _ = analyze(parts)
        changes = [*original.changes, {"action": "pack continuous supports", "saved": saved}]
        return Draft(parts, report, order, changes, original.before, original.raw)
    return _requested(cmds, repair)


def _requested(cmds, repair):
    if not any(cmd[0] in ("preferPart", "flagMount") for cmd in cmds):
        return _core(cmds, repair)
    from .stock_choices import apply

    section = "Main"
    requests, core = [], []
    inside = 0
    for cmd in cmds:
        if cmd[0] == "mount":
            inside += 1
        elif cmd[0] == "endpanel":
            inside -= 1
        elif cmd[0] == "section" and not inside:
            section = " ".join(str(cmd[1]).split())[:65]
        elif cmd[0] in ("preferPart", "flagMount"):
            if inside or len(requests) >= 8:
                raise ValueError("Use up to eight preferred details outside panels")
            requests.append((section, cmd[0], cmd[1:]))
            continue
        core.append(cmd)
    return apply(_core(core, repair), requests)


def _without_tilt_trim(cmds):
    """Remove only optional square face overlays, preserving the underlying wall."""
    result = []
    depth = 0
    tilted = False
    for cmd in cmds:
        if cmd[0] == "mount":
            if depth == 0:
                tilted = len(cmd) == 8 and cmd[4] in ("D", "H")
            depth += 1
        elif cmd[0] == "endpanel":
            depth -= 1
        elif depth == 1 and tilted and cmd[0] == "face" and cmd[6] == "square":
            continue
        result.append(cmd)
    return result


def _build_with_bearings(cmds, plan, repair):
    try:
        draft = _build(plan, repair)
    except ValueError as exc:
        if (
            not repair
            or not plan.bearings
            or not str(exc).startswith("Invalid rotation on part ")
        ):
            raise
        trimmed = _without_tilt_trim(cmds)
        if len(trimmed) == len(cmds):
            raise
        plan = Plan(trimmed, repair_loads=True)
        plan.events["remove unsupported angled square trim"] += len(cmds) - len(trimmed)
        draft = _build(plan, repair)
        return plan, draft
    if (
        repair
        and plan.bearings
        and not draft.ready()
        and any(
            e[0] in ("missing_pivot", "disconnected") for e in draft.report["errors"]
        )
    ):
        try:
            bonded = Plan(cmds, repair_loads=True)
            if bonded.events["bond moving load before rotation"]:
                alternate = _build(bonded, repair)
                if alternate.ready():
                    return bonded, alternate
        except (ValueError, KeyError):
            pass
    return plan, draft


def _core(cmds, repair):
    edit = cmds.pop()[1:] if cmds and cmds[-1][0] == "fitStock" else None
    plan, draft = _build_with_bearings(cmds, Plan(cmds), repair)
    if plan.bearings:
        present = {p.line() for p in draft.parts}
        for key, label, hardware in plan.bearings:
            if not all(p.line() in present for p in hardware):
                raise ValueError("Reserved bearing lost during repair")
            draft.changes.append(
                {
                    "action": "reserved bearing",
                    "key": key,
                    "section": label,
                    "parts": [p.part for p in hardware],
                }
            )
    if edit is None:
        return draft
    if len(edit) != 5 or not draft.ready():
        raise ValueError("Surface fitting requires an eligible original assembly")
    from .materials import replace

    section, kind, old, new, axis = edit
    parts = replace(draft.parts, section, kind, integer(old), integer(new), integer(axis))
    report, _, order, _ = analyze(parts)
    change = dict(
        action="fit wider stock",
        section=section,
        profile=kind,
        original=old,
        color=new,
        saved=len(draft.parts) - len(parts),
    )
    return Draft(parts, report, order, [*draft.changes, change], draft.before, draft.raw)


def _build(plan, repair):
    initial, ids = plan.compile()
    snapshot = analyze(initial)
    before, _, order, _ = snapshot
    events = [dict(action=k, count=v) for k, v in plan.events.items()]
    draft = Draft(initial, before, order, events, before, initial)
    firstids = ids
    if (before["valid"] and not before["weak_links"]) or not repair:
        return draft

    def rank(q):
        r = q.report
        return (
            r["valid"],
            -len(r["errors"]),
            r["group_sizes"][0] / r["parts"],
            -len(r["weak_links"]),
        )

    best = draft
    protected = {
        i
        for i, (op, args) in enumerate(plan.requests)
        if op == "face" and args[5] in EYES and i in plan.fixed
    }
    marked = {id(plan.fixed[i][0][-1]) for i in protected}
    tiled = clear_eye_studs(plan, firstids, before["errors"]) if protected else 0
    # A conflict with the edge of a door must not silently turn a pair
    # of projecting wheel arches into flat wall fill. Keep both quarters.
    for i, (op, args) in enumerate(plan.requests):
        if op == "face" and i in plan.fixed and args[5] in ARCH_FIXTURES:
            protected.add(i)
            marked.update(id(p) for p in plan.fixed[i][0] if p.part in {"76795", "27507"})
    if tiled:
        events.append(dict(action="tile ledge below flush eyes", count=tiled))
    # First keep exact placements. Only progressively release conflicting stamps.
    for mode in (0, 1, 2):
        drop = set()
        for _ in range(4):
            reuse = mode == 0 and not drop and not tiled
            parts, ids = (initial, firstids) if reuse else plan.compile(mode, drop)
            changes = events.copy()
            if mode:
                changes.append(dict(action="repack seams and clear tires", variant=mode))
            if drop:
                changes.append(
                    dict(
                        action="replace obstructed fixtures with fill",
                        commands=[i + 1 for i in sorted(drop)],
                    )
                )
            fixed, report, order = remedy(parts, changes, snapshot if reuse else None)
            if marked and not marked.issubset(id(p) for p in fixed):
                break
            if report["valid"] and report["weak_links"]:
                stronger = strengthen(fixed, changes)
                if stronger is not fixed:
                    fixed = stronger
                    report, _, order, _ = analyze(fixed)
            candidate = Draft(fixed, report, order, changes, before, initial)
            if candidate.ready():
                return candidate
            if rank(candidate) > rank(best):
                best = candidate
            new = set()
            stamps = {id(piece): index for piece, index in zip(parts, ids) if index is not None}
            for err in report["errors"]:
                if err[0] not in (
                    "collision",
                    "surface_collision",
                    "blocked_stud",
                    "stud_collision",
                    "double_socket",
                    "double_stud",
                    "insertion_cycle",
                ):
                    continue
                # Favor retaining wheels. Suppress the protruding decorative mount.
                options = [
                    stamp
                    for i in err[1:]
                    if (stamp := stamps.get(id(fixed[i]))) is not None
                    and stamp not in protected
                    and plan.requests[stamp][0] in ("face", "piece")
                ]
                if options:
                    # Prefer clearing a decorative side stud. Preserve its host wall.
                    new.add(min(options, key=lambda k: plan.requests[k][0] != "face"))
            if not new - drop or len(drop | new) > max(5, len(plan.fixed) * 0.12):
                break
            drop.update(new)
    return best


def strap(p, changes):
    """Cut weak links virtually and look for a second load path."""
    for _ in range(5):
        v, _, _, a = analyze(p, planning=False)
        if v["errors"] or not v["weak_links"]:
            return p
        for i, j, _ in v["weak_links"]:
            del a[i][j], a[j][i]
        g = components(a)
        extra = ties(p, g)
        if not extra:
            return p
        for _ in range(5):
            s = analyze(p + extra, planning=False)[0]
            if s["valid"]:
                break
            bad = {i - len(p) for e in s["errors"] for i in e[1:] if i >= len(p)}
            if not bad or len(bad) == len(extra):
                return p
            extra = [e for i, e in enumerate(extra) if i not in bad]
        if s["errors"] or len(s["weak_links"]) >= len(v["weak_links"]):
            return p
        changes.append(dict(action="bridge single-stud sections", added=len(extra)))
        p = p + extra
    return p


def strengthen(parts, changes, *, plan=True):
    """Trial revisions stay local until full fit, path and step checks pass."""
    edits = []
    trial = strap(parts, edits)
    prev = analyze(trial, planning=False)[0]
    for _ in range(3):
        if not prev["valid"] or not prev["weak_links"]:
            break
        extended = widen(trial, prev["weak_links"])
        if not any(a is not b for a, b in zip(extended, trial, strict=True)):
            break
        for _ in range(3):
            check = analyze(extended, planning=False)[0]
            if check["valid"]:
                break
            for err in check["errors"]:
                for i in err[1:]:
                    extended[i] = trial[i]
        if not check["valid"] or len(check["weak_links"]) >= len(prev["weak_links"]):
            break
        edits.append(
            dict(
                action="widen single-stud supports",
                count=sum(a is not b for a, b in zip(extended, trial, strict=True)),
            )
        )
        trial = strap(extended, edits)
        prev = analyze(trial, planning=False)[0]
    if prev["valid"] and prev["weak_links"]:
        trial, prev = bind_courses(trial, edits)
    if prev["valid"] and prev["weak_links"]:
        for method in ("widen", "seam"):
            if method == "widen":
                candidate = widen(trial, prev["weak_links"])
            else:
                candidate = seam(trial, prev, analyze(trial, planning=False)[-1])
            check = analyze(candidate, planning=False)[0]
            if check["valid"] and len(check["weak_links"]) < len(prev["weak_links"]):
                edits.append(
                    dict(
                        action="retie narrow supports",
                        method=method,
                        additional_parts=len(candidate) - len(trial),
                    )
                )
                trial, prev = candidate, check
                if not prev["weak_links"]:
                    break
    if (
        edits
        and prev["valid"]
        and not prev["weak_links"]
        and (not plan or analyze(trial)[0]["exportable"])
    ):
        changes.extend(edits)
        return trial
    return parts
