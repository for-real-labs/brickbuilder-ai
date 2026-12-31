"""Test the requested end states against the carried load, independent of the prompt claims."""

import numpy as np

from . import assemblies, closure, connector_fit, opportunities, parts


def words(label):
    return {w.rstrip("s") for w in assemblies.words(label)} - {
        "main",
        "section",
        "assembly",
        "custom",
        "side",
        "front",
        "rear",
        "top",
    }


def goals_for(features, labels):
    return {
        opportunities.goal(f) for f in features or [] if words(f["section"]) & labels
    }


def requires_closure(features, draft):
    transfer = draft.report["payload_transfer"]
    labels = set().union(
        *(words(p.section) for p in draft.parts[-transfer["pieces"] :])
    )
    return "close" in goals_for(features, labels)


def revolve(model, mounts, moving):
    from .section_motion import checked, sampled_path

    i = next(iter(mounts))
    if model[i].part != "3679":
        return "unverified", "unsupported axle"
    pivot = model[i].xyz
    frame = model[i].matrix
    turn = frame @ parts.rotation("R") @ frame.T
    pose = model
    for step in range(4):
        other = pose.copy()
        for k, p in zip(
            moving,
            connector_fit.move([pose[k] for k in moving], pivot, pivot, turn),
            strict=True,
        ):
            other[k] = p
        if (
            not checked(other, set(moving), mounts)
            or sampled_path(pose, moving, mounts, other) < 0
        ):
            return "failed", f"interference or invalid pose in quarter {step + 1}"
        pose = other
    return "passed", "360 degrees, sampled every 5 degrees"


def check(goal, model, path):
    from .section_motion import checked, sampled_path

    mounts, updates, row = path
    moving = list(updates)
    if goal == "revolve":
        return revolve(model, mounts, moving)
    if goal == "close":
        flat = closure.neutral(model, mounts, moving)
        if not flat:
            return "unverified", "unsupported closure plane"
        frame = closure.rim(flat, set(moving), flat[next(iter(mounts.values()))])
        if not frame:
            return "unverified", "no measurable tiled rim"
        if not closure.seams(flat, moving, frame):
            return "failed", "gap at closed position"
        if not checked(flat, set(moving), mounts):
            return "failed", "invalid closed assembly"
        opened = model
        i = next(iter(mounts))
        if np.allclose(model[i].matrix, flat[i].matrix):
            opened = [updates.get(k, p) for k, p in enumerate(model)]
        if sampled_path(flat, moving, mounts, opened) < 0:
            return "failed", "blocked travel"
        return (
            "passed",
            "seated on front and both side rails, open pose and sampled path clear",
        )
    carried = [k for k in moving if k not in mounts]
    if goal == "lift":
        dy = abs(np.mean([model[k].xyz[1] - updates[k].xyz[1] for k in carried]))
        return (
            "passed" if dy >= 20 else "failed"
        ), f"load center travel {dy:.1f} LDU vertically"
    if goal == "fold":
        fixed = [p.xyz for i, p in enumerate(model) if i not in updates]

        def reach(pose):
            return max(
                min(np.linalg.norm(np.array(fixed) - pose[i].xyz, axis=1))
                for i in carried
            )

        a, b = sorted([reach(model), reach(updates)])
        return (
            "passed" if a <= 40 and b - a >= 20 else "unverified"
        ), f"nearest support reach {a:.1f} to {b:.1f} LDU"
    return "passed", row["proof"]


def carries_section(model, ids, name):
    # A single half of a symmetric pair can move independently.
    if name in ("Main", "Custom assembly", ""):
        return True
    total = sum(p.section == name for p in model)
    return total > 0 and 2 * sum(model[i].section == name for i in ids) >= total


def verify(draft, features, paths):
    result = []
    cache = {}
    carried = {i for mounts, updates, _ in paths for i in updates if i not in mounts}
    for f in features or []:
        goal = opportunities.goal(f)
        if goal == "none":
            continue
        target = words(f["section"])
        matches = []
        for path in paths:
            mounts, updates, row = path
            labels = set().union(
                *(words(p.section) for i, p in updates.items() if i not in mounts)
            )
            if not target & labels:
                continue
            names = {
                p.section
                for i, p in updates.items()
                if i not in mounts and words(p.section) & target
            }
            if not any(carries_section(draft.parts, carried, name) for name in names):
                matches.append(
                    {
                        "section": row["section"],
                        "status": "unverified",
                        "evidence": "only a fragment of the named section moves",
                    }
                )
                continue
            key = goal, tuple(mounts)
            if key not in cache:
                cache[key] = check(goal, draft.parts, path)
            status, reason = cache[key]
            matches.append(
                {"section": row["section"], "status": status, "evidence": reason}
            )
        result.append(
            {
                "section": f["section"],
                "goal": goal,
                "checks": matches,
                "status": "failed"
                if any(m["status"] == "failed" for m in matches)
                else "passed"
                if matches and all(m["status"] == "passed" for m in matches)
                else "unverified",
            }
        )
    return result
