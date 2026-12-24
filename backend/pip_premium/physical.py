"""Run Standard's physical checks on expanded Premium placements, without a supplier catalog."""

from pip_agent.app import Workbench
from pip_agent.checks import ModelChecker
from pip_agent.kit import Build, Placement
from pip_agent.ldraw import normalize_part_id
from pip_agent.material import MAX_REPORTED_PAIRS
from pip_agent.vehicle import vehicle_kind


def open_checker(root, prompt: str) -> ModelChecker:
    settings = {
        "ldraw_dir": str(root),
        "assembly_rules": True,
        "pip_recovery": True,
        "software_rendering": True,
        "vehicle": vehicle_kind(prompt),
        "open_palette": True,
        "max_parts": None,
    }
    return Workbench.open(settings).checker


def _location(parts, index):
    part = parts[index]
    xyz = ",".join(f"{v:.1f}" for v in part.xyz)
    return f"#{index} {part.section[:36]} {part.name} @({xyz})"


def review(checker: ModelChecker, parts) -> dict:
    # Match the precision of Premium's flat edit export. Never execute a generated script.
    def rounded(values):
        return tuple(float(f"{v:.9g}") for v in values)

    build = Build(
        placements=[
            Placement(normalize_part_id(p.name), p.color, rounded(p.xyz), rounded(p.rotation.flat))
            for p in parts
        ]
    )
    report = checker.check(build)
    issues = {}
    for issue in report.errors:
        issues.setdefault(issue.kind, []).append(issue)

    def examples(kind):
        return [
            " / ".join(_location(parts, i) for i in issue.placements[:2])
            for issue in issues.get(kind, [])[:3]
            if issue.placements
        ]

    # Standard can find an order but clear its plan because of unresolved clearances.
    order = "not reached"
    if report.plan or report.instruction_review == "order_found":
        order = "found"
    elif "sequence" in issues or report.instruction_review == "order_unresolved":
        order = "failed"
    groups = report.floating_groups
    # Put the most actionable details first, including in the smaller checkpoint snapshot.
    result = {
        "passed": report.ok,
        "solid_collisions": report.material_collisions,
        "unresolved_clearances": report.clearance_unresolved,
        "unsupported_groups": len(groups),
        "pieces_without_ground_path": sum(map(len, groups)),
        "assembly_order": order,
        "error_kinds": list(issues),
    }
    if report.material_collisions == MAX_REPORTED_PAIRS:
        result["collision_count_capped"] = True
    for kind in ("material", "duplicate"):
        if kind in issues:
            result[kind + "_pairs_ldu"] = examples(kind)
    if groups:
        result["unsupported_examples_ldu"] = [
            f"{len(g)} parts including {_location(parts, g[0])}" for g in groups[:4]
        ]
    if "overlap" in issues:
        result["clearance_pairs_ldu"] = examples("overlap")
    for kind, entries in issues.items():
        if kind not in {"material", "duplicate", "floating", "overlap"}:
            result[kind] = entries[0].message[:250]
    if report.warnings:
        result["warnings"] = [w.message[:180] for w in report.warnings[:2]]
    return result
