"""Decide when a workshop edit is worth attempting and when a change earned its place."""

import json

from .paths import write_json


def fit(check):
    """Only directly comparable, visible features have an ordinal score."""
    status = check.get("status")
    if status == "partial":
        return check.get("fit", 2)
    return {"match": 4, "missing": 0}.get(status)


def observed(target):
    return target.get("priority") != "optional" and target.get("source") not in ("set", "inference")


def issues(plan, grade):
    """An ID must be both an actual requirement and a visible unresolved problem."""
    goals = {r["id"]: r for r in plan if observed(r)}
    requested = set(grade.get("repair_ids", [])) | set(grade.get("reopen", []))
    rows = []
    for check in grade.get("checks", []):
        k = check["id"]
        score = fit(check)
        if k not in goals or score is None or score == 4:
            continue
        if k in requested or score == 0 or (goals[k]["priority"] == "essential" and score <= 2):
            rows.append(k)
    return rows


def diagnosed(plan, grade):
    required = {f["id"] for f in plan if observed(f)}
    return any(r["id"] in required and fit(r) is not None for r in grade.get("checks", []))


def equivalent_supports(trial, base, grades, records):
    """A pure stock change may save pieces without claiming a visual repair."""
    if not trial or trial.get("kind") != "continuous" or trial.get("base") != base:
        return False
    before, after = grades[base], grades["stock"]
    if not before.get("scores") or after.get("scores") != before["scores"]:
        return False
    if not before.get("checks") or records["stock"]["parts"] >= records[base]["parts"]:
        return False
    original = {r["id"]: fit(r) for r in before["checks"]}
    return any(v is not None for v in original.values()) and original == {
        r["id"]: fit(r) for r in after.get("checks", [])
    }


def improvement(plan, focus, base, edit):
    """Compare both builds in the SAME ballot. No apparent gain from a hidden feature."""
    before = {r["id"]: fit(r) for r in base.get("checks", [])}
    after = {r["id"]: fit(r) for r in edit.get("checks", [])}
    gains, lost, hidden = [], [], []
    for goal in plan:
        k = goal["id"]
        if not observed(goal) or before.get(k) is None:
            continue
        if after.get(k) is None:
            if goal["priority"] == "essential" and before[k] == 4:
                hidden.append(k)
            continue
        if after[k] < before[k] and (goal["priority"] == "essential" or k in focus):
            lost.append(k)
        if after[k] > before[k] and k in focus:
            gains.append(k)
    if lost:
        reason = "A priority feature regressed"
    elif hidden:
        reason = "A previously matched essential feature could no longer be verified"
    elif not gains:
        reason = "No visible improvement on a requested repair"
    else:
        reason = "Improved a requested repair with no essential regression"
    return {
        "proven": bool(gains and not lost and not hidden),
        "improved": gains,
        "regressed": lost,
        "obscured": hidden,
        "reason": reason,
    }


def request(plan, grade, others=()):
    focus = issues(plan, grade)
    shared = set(focus)
    for other in others:
        shared.intersection_update(issues(plan, other))
    return {
        "focus": sorted(focus, key=lambda k: k not in shared),
        "shared": sorted(shared) if others else [],
        "reopen": [k for k in grade.get("reopen", []) if k in focus],
        "note": grade.get("note", ""),
        "checks": [r for r in grade.get("checks", []) if r["id"] in focus],
    }


def save_vote(design, number):
    """Archive each ballot before another call replaces the convenient latest view."""
    ballot = {}
    for name in ("selection", "selection-inputs", "selection-prompt", "ranking"):
        src = design.path / (name + ".json")
        if src.exists():
            ballot[name] = json.loads(src.read_text())
            write_json(design.path / "rounds" / str(number) / src.name, ballot[name])
    return ballot
