"""Check the same rounded, flattened placements used by Standard edits."""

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
    def checker(self):
        return Workbench.open({
            "ldraw_dir": self.root, "assembly_rules": True, "open_palette": True,
            "software_rendering": True, "max_parts": None, "replay_instructions": True,
        }).checker

    def plan(self, parts):
        script, flat = editable(parts)
        build = read_source_build(flat, None)
        if len(build.placements) != len(parts):
            raise ValueError("Use only standard physical LDraw parts.")
        validate_transforms(build)
        report = self.checker.check(build, instruction_upload=True)
        if not report.ok or not report.plan:
            issues = ["No verified building order. Fix and check again. World origins in LDU:"]
            for error in report.errors[:6]:
                locations = []
                for index in error.placements[:3]:
                    p = parts[index]
                    xyz = ", ".join(f"{v:g}" for v in p.xyz)
                    locations.append(f"#{index} {p.section[:60]} {p.name} ({xyz})")
                issues.append(f"{error.kind} {' '.join(locations)}: {error.message}")
            raise ValueError("\n".join(issues))
        return script, to_ldraw(build, plan=report.plan), report.plan.step_count
