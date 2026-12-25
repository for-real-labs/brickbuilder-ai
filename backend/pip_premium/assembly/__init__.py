"""Independent mesh-based fit and instruction planning for the Premium studio."""

import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .fit import TOL, Bodies, DualResolutionBodies, contacts, support_warning
from .order import Move, blocked_pairs, components, dismantle
from .profiles import Profiles


@dataclass
class Result:
    report: dict
    instructions: str = ""
    repairs: dict | None = None
    moves: tuple[Move, ...] = ()


def row(piece):
    transform = " ".join(format(v, ".12g") for v in (*piece.xyz, *piece.rotation.flat))
    return f"1 {piece.color} {transform} {piece.name}"


def _instruction(outward, assembly):
    motion = {
        (0, -1, 0): "down from above", (0, 1, 0): "up from below",
        (1, 0, 0): "in from the right", (-1, 0, 0): "in from the left",
        (0, 0, 1): "in from the back", (0, 0, -1): "in from the front",
    }.get(outward, "along the angled joint")
    subject = "the completed assembly " if assembly else ""
    return f"0 !BRICKBUILDER DIRECTION Slide {subject}{motion}."


def _approach(outward):
    return "0 !BRICKBUILDER APPROACH " + " ".join(format(v, ".6g") for v in outward)


def _directions(parts, moves, links, bodies, *, labels=None):
    """Emit ordinary STEP files, introducing MPD scopes only for independent builds."""
    sections = []

    def independent(i, j, direction):
        # Require a disjoint projection perpendicular to insertion. Pieces
        # shown together may be put in place in either order by the builder.
        return j not in links[i] and any(
            speed == 0 and abs(bodies.center[i, k] - bodies.center[j, k]) >= bodies.half[i, k] + bodies.half[j, k]
            for k, speed in enumerate(direction)
        )

    def emit(sequence):
        lines = []
        previous = None
        run = []
        for move in sequence:
            if move.children:
                label, metadata = (labels or {}).get(move.members, ("Assembly", []))
                name = f"{label}-{len(sections) + 1}.ldr"
                child = [f"0 FILE {name}", *metadata]
                sections.append(child)
                child.extend(emit(move.children))
                lines.append(f"1 16 0 0 0 1 0 0 0 1 0 0 0 1 {name}")
                if move.outward is None:
                    lines.append("0 !BRICKBUILDER BASE")
                else:
                    lines.append(_approach(move.outward))
                    lines.append(_instruction(move.outward, True))
                previous = None
            else:
                # Keep dependent placements on separate steps, even when
                # adjacent on the same course (e.g. a sideways stack).
                i, = move.members
                piece = parts[i]
                signature = (piece.section, move.outward, round(piece.xyz[1], 1))
                if previous == signature and len(run) < 4 and all(independent(i, j, move.outward) for j in run):
                    lines.pop()  # Continue the last step.
                else:
                    run = []
                    if move.outward and move.outward != (0, -1, 0):
                        lines.append(_approach(move.outward))
                        lines.append(_instruction(move.outward, False))
                run.append(i)
                lines.append(row(piece))
                previous = signature
            lines.append("0 STEP")
        return lines

    lines = ["0 Pip Premium", "0 Name: model.ldr", *emit(moves)]
    if sections:
        lines.insert(0, "0 FILE premium.ldr")
        for section in sections:
            lines.extend(section)
        lines.append("0 NOFILE")
    return lines.count("0 STEP"), "\r\n".join(lines) + "\r\n"


def _proposals(parts, profiles, groups):
    """Find small translations that register whole islands with the largest body.

    Suggestions only. A translation still has to clear the surrounding geometry.
    """
    # An internal joint of a module cannot be reused to connect that
    # module. Exclude occupied sites on both sides before comparing shifts.
    pairs = (("stud", "socket"), ("socket", "stud"), ("pin", "hole"), ("hole", "pin"))
    ports = {kind: [] for kind, _ in pairs}
    for k, group in enumerate(groups):
        for i in group:
            p = parts[i]
            for f in profiles.get(p.name).ports:
                if f.kind in ports:
                    # Hole profiles point into the part. Normalize to an outward
                    # normal here so registration uses the same rule as studs.
                    normal = -f.axis if f.kind == "hole" else f.axis
                    ports[f.kind].append((k, p.xyz + p.rotation @ f.point, p.rotation @ normal))
    trees = {kind: cKDTree([p for _, p, _ in sites]) for kind, sites in ports.items() if sites}
    free = {}
    pairs = [(a, b) for a, b in pairs if a in trees and b in trees]
    for kind, other in pairs:
        available = [[] for _ in groups]
        for k, at, normal in ports[kind]:
            if not any(normal @ ports[other][j][2] < -0.9999 for j in trees[other].query_ball_point(at, TOL)):
                available[k].append((at, normal))
        free[kind] = available
    proposals = {}
    for fixed, moving in pairs:
        targets = free[fixed][0]
        if not targets:
            continue
        tree = cKDTree([v for v, _ in targets])
        for k in range(1, min(129, len(groups))):
            shifts = Counter()
            for at, normal in free[moving][k]:
                for j in tree.query_ball_point(at, 22):
                    target, axis = targets[j]
                    if axis @ normal < -0.9999:
                        shifts[tuple((target - at).round(3))] += 1
            for delta in sorted(shifts, key=lambda d: (np.linalg.norm(d), -shifts[d]))[:4]:
                proposals.setdefault(k, []).append({"shift": list(delta), "aligned": shifts[delta]})
    return proposals


def _single_stud_mounts(parts, moves, links, sites):
    # Examine the finished build. A module attached with one stud during
    # construction may be tied into the frame by later placements.
    for move in moves:
        if len(move.members) < 20:
            continue
        members = set(move.members)
        edges = [(i, j) for i in members for j in links[i] if j not in members]
        if len(edges) == 1:
            i, j = edges[0]
            if len(sites.get((min(i, j), max(i, j)), ())) == 1:
                yield (f"{len(members)} pieces in {parts[i].section[:45]} supported by one stud "
                       f"between #{i} and #{j}. Add a second spaced anchor or brace.")


def inspect(profiles: Profiles, parts, validate=None, *, dual=False):
    """An accepted result owns the exact instruction text to publish."""
    report = {
        "parts": len(parts),
        "shapes": len({p.name for p in parts}),
        "colors": len({p.color for p in parts}),
        "sections": len({p.section for p in parts}),
    }
    if not parts:
        return Result({**report, "error": "Empty assembly."})
    poses = set()
    for i, p in enumerate(parts):
        if p.name not in profiles.library.titles or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*\.dat", p.name):
            return Result({**report, "error": f"unknown library part #{i} {p.name[:80]}"})
        if p.color not in profiles.library.colors or p.color in (16, 24):
            return Result({**report, "error": f"#{i} {p.name} needs an explicit library color after inheritance."})
        if not np.allclose(p.rotation.T @ p.rotation, np.eye(3), atol=1e-5, rtol=0) or np.linalg.det(p.rotation) < 0:
            return Result({**report, "error": f"#{i} {p.name} in {p.section} needs a rotation without reflection or shear."})
        pose = (p.name, *p.xyz.round(4), *p.rotation.round(5).flat)
        if pose in poses:
            return Result({**report, "error": f"Duplicate #{i} {p.name} in {p.section} at {p.xyz.tolist()}"})
        poses.add(pose)
    if validate:
        try:
            validate(parts)
        except ValueError as exc:
            return Result({**report, "error": str(exc)[:1000]})
    bodies = (DualResolutionBodies if dual else Bodies)(parts, profiles)
    if len(parts) > 1:
        for name in {p.name for p in parts}:
            if not len(profiles.get(name).samples):
                return Result({**report, "error": f"Unable to measure plastic for {name}. Try another part."})
    hits = list(bodies.collisions())
    stud_sites = {}
    links = contacts(parts, profiles, stud_sites)
    groups = components(links)
    report.update(components=len(groups), collisions=len(hits), joined_pairs=sum(map(len, links)) // 2)
    stuck = []
    blockers = []
    if not hits and len(groups) == 1:
        moves, stuck = dismantle(links, bodies)
        if moves:
            weak = list(_single_stud_mounts(parts, moves, links, stud_sites))
            if weak:
                report["mount_warnings"] = weak[:5]
            warning = support_warning(bodies)
            if warning:
                report["display_warning"] = warning
            count, text = _directions(parts, moves, links, bodies)
            return Result({"steps": count, **report}, text, moves=tuple(moves))

    def label(i):
        p = parts[i]
        return f"#{i} {p.section[:45]} {p.name} at {p.xyz.round(2).tolist()}"

    problems = []
    solutions = {}
    if hits:
        patterns = Counter(tuple(sorted([parts[i].name, parts[j].name])) for i, j in hits)
        problems.append(f"{len(hits)} plastic conflicts. Most frequent pairs {patterns.most_common(3)}.")
        problems.extend(f"{label(i)} intersects {label(j)}." for i, j in hits[:2])
    if len(groups) > 1:
        solutions = _proposals(parts, profiles, groups)
        for options in solutions.values():
            options.sort(key=lambda item: (np.linalg.norm(item["shift"]), -item["aligned"]))
        problems.append(f"{len(groups)} disconnected assemblies. Main group has {len(groups[0])} pieces.")
        for k, group in enumerate(groups[1:4], 1):
            problems.append(f"Group {k} ({len(group)} pieces) includes {label(group[0])}.")
            if k in solutions:
                problems.append(f"Trial translation in world LDU {solutions[k][0]['shift']}. Recheck clearance.")
    if stuck:
        blockers = blocked_pairs(links, bodies, stuck)
        problems.append(f"No clear insertion sequence for {len(stuck)} pieces.")
        if blockers:
            i, j = blockers[0]
            problems.append(f"{label(j)} blocks withdrawal of {label(i)}.")
            if (j, i) in blockers:
                problems.append("They obstruct each other. Recess or replace one of them.")
        else:
            problems.append(f"Check {label(stuck[0])} and change the mounting axis.")
    repairs = {
        "parts": [[p.section[:80], p.name, *p.xyz.round(4).tolist()] for p in parts],
        "groups": groups, "conflicts": hits, "translations": solutions, "locked": stuck, "blockers": blockers,
    }
    return Result({"error": " ".join(problems), **report}, repairs=repairs)
