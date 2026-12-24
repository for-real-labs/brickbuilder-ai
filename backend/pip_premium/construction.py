"""Check the same rounded, flattened placements used by Standard edits."""

from collections import Counter
from functools import cached_property

from pip_agent.app import Workbench
from pip_agent.kit import to_ldraw
from src.utils.instruction_generator import validate_transforms
from src.utils.pip_source_model import import_source, read_source_build


def editable(parts):
    # Strip guest code, comments, custom directives and untrusted step boundaries.
    rows = []
    for p in parts:
        transform = " ".join(format(n, ".12g") for n in (*p.xyz, *p.rotation.flat))
        rows.append(f"1 {p.color} {transform} {p.name}")
    return import_source("\n".join(rows).encode())


class Construction:
    def __init__(self, root):
        self.root = root

    @cached_property
    def bench(self):
        return Workbench.open({
            "ldraw_dir": self.root, "assembly_rules": True, "open_palette": True,
            "software_rendering": True, "max_parts": None,
            "pip_recovery": True, "replay_instructions": True,
        })

    def plan(self, parts, *, diagnostics=None):
        script, flat = editable(parts)
        build = read_source_build(flat, None)
        if len(build.placements) != len(parts):
            raise ValueError("Use only standard physical LDraw parts.")
        validate_transforms(build)
        report = self.bench.checker.check(build, instruction_upload=True)
        if not report.ok or not report.plan:
            if diagnostics is not None:
                diagnostics.update(repair_map(parts, report))
            raise ValueError(repair_summary(parts, report))
        return script, to_ldraw(build, plan=report.plan), report.plan.step_count


def repair_map(parts, report):
    """Give sandbox scripts all measured relationships, even when issue text is capped."""
    return {
        "parts": [[p.section[:120], p.name, p.color, *p.xyz.round(5).tolist()] for p in parts],
        "joints": sorted(report.upload_pairs),
        "overlaps": sorted(report.overlap_pairs),
        "floating": report.floating_groups,
        "unplaced": list(report.unplaced),
    }


def repair_summary(parts, report):
    issues = []
    conflicts = Counter(tuple(sorted((parts[i].name, parts[j].name))) for i, j in report.overlap_pairs)
    if conflicts:
        common = ", ".join(f"{a}/{b} x{n}" for (a, b), n in conflicts.most_common(4))
        issues.append(f"{len(report.overlap_pairs)} conflicts: {common}")
    if report.floating_groups:
        sizes = [len(group) for group in report.floating_groups]
        issues.append(f"{len(sizes)} detached groups ({sum(sizes)} parts), largest {max(sizes)}.")
    # A repeated collision can otherwise hide every detached assembly in the tool response.
    by_kind = {}
    for error in report.errors:
        by_kind.setdefault(error.kind, error)
    for error in by_kind.values():
        locations = []
        for index in error.placements[:3]:
            p = parts[index]
            xyz = ", ".join(f"{v:g}" for v in p.xyz)
            locations.append(f"#{index} {p.section[:60]} {p.name} ({xyz})")
        issues.append(f"{error.kind} {' '.join(locations)}: {error.message[:240]}")
    return "\n".join(issues) or "No verified building order."
