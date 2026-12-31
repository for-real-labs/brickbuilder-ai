"""Inspect the actual exported geometry independently of script-supplied hints."""

from collections import Counter
from dataclasses import dataclass, replace
from time import monotonic

import numpy as np

from pip_agent.detail_seating import draft_script, reseated_details
from pip_agent.draft_repair import DraftRepair
from pip_agent.instruction_replay import replay
from pip_agent.kit import to_ldraw
from pip_agent.runner import KitSettings, SubprocessScriptRunner
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB, write_json
from pip_premium_chatgpt.engine.render import render
from src.utils.instruction_generator import (
    Workbench,
    plan_instructions,
    read_source_build,
)
from src.utils.ldraw_upload import normalize_ldraw_upload

from .inventory import check
from .rebond import exchange
from .seating import components, snap
from .surfaces import crossings

LIMIT = 3000


@dataclass
class Review:
    feedback: str
    count: int = 0
    guide: str = ""
    steps: int = 0
    faults: int = 100000


def instances(build):
    return [
        Instance(
            p.part,
            p.color,
            np.array(p.position),
            np.reshape(p.matrix, (3, 3)),
            p.module,
        )
        for p in build.placements
    ]


def diagnose(parts, report):
    def label(index):
        p = parts[index]
        x, y, z = p.xyz
        return f"{index}:{p.section}/{p.part}@({x / 20:g},{-y / 8:g},{z / 20:g})"

    groups = components(len(parts), report.upload_pairs)
    collisions = sorted(report.overlap_pairs)
    lines = [
        f"{len(parts)} pieces. {len(groups)} components. {len(collisions)} overlaps.",
        "Coordinates below = world LDraw ORIGIN in stud,plate,stud (y up, often TOP).",
    ]
    lines += [error.message[:400] for error in report.errors[:5]]
    for group in groups[1:26]:
        lines.append(
            f"Detached {len(group)}: " + " ".join(map(label, sorted(group)[:3]))
        )
    for i, j in collisions[:35]:
        lines.append(f"Clash {label(i)} with {label(j)}")
    return "\n".join(lines), len(collisions) + len(groups) - 1 + len(report.errors)


class Workshop:
    allowed_ids = None

    def __init__(self):
        self.runner = SubprocessScriptRunner(
            KitSettings(
                str(LIB), open_palette=True, engineer=True, max_placements=LIMIT
            )
        )
        self.bench = Workbench.open(
            {
                "assembly_rules": True,
                "pip_recovery": True,
                "open_palette": True,
                "software_rendering": True,
                "max_parts": LIMIT,
            }
        )

    def review(self, code, folder):
        return self._review(code, folder, allow_exchange=True)

    def _review(self, code, folder, *, allow_exchange):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "build.py").write_text(code)
        outcome = self.runner.run(code)
        if outcome.error:
            return Review(f"Script line {outcome.line}: {outcome.error}")
        if not outcome.build or not outcome.build.placements:
            return Review("No parts placed")
        parts = instances(outcome.build)
        outside = check(self.allowed_ids, parts)
        if outside:
            return Review(
                "Replace every unlisted part. Colors and quantities are flexible. Unlisted IDs with counts: "
                + str(dict(outside))[:1600],
                len(parts),
                faults=sum(outside.values()) + 1000,
            )
        raw = "0 Pip Engineer draft\n" + "\n".join(p.line() for p in parts) + "\n"
        (folder / "draft.ldr").write_text(raw)
        build = read_source_build(raw, LIMIT, instruction_upload=True)
        build.placements = [
            replace(p, module=source.section)
            for p, source in zip(build.placements, parts, strict=True)
        ]
        report = self.bench.checker.check(build, instruction_upload=True)
        if len(parts) >= 12 and not report.ok:
            fixed = self.reseat(build, report)
            if fixed is not None and not check(self.allowed_ids, fixed[0].placements):
                build, report = fixed
                (folder / "seated.py").write_text(draft_script(build))
                parts = instances(build)
        from itertools import islice

        from .clearance import adjust, leaf_sockets

        hits = list(islice(crossings(parts), 101))
        if hits and report.ok and report.plan:
            moved = leaf_sockets(parts, hits, self.allowed_ids) or adjust(
                parts, report.upload_pairs, hits
            )
            if moved:
                trial = replace(
                    build,
                    placements=[
                        replace(
                            p,
                            part=q.part,
                            position=tuple(q.xyz),
                            matrix=tuple(q.matrix.flatten()),
                        )
                        for p, q in zip(build.placements, moved, strict=True)
                    ],
                )
                # Validate the serialized script, including its rounded coordinates.
                script = draft_script(trial)
                replayed = self.runner.run(script)
                if not replayed.error and replayed.build:
                    trial = replayed.build
                    checked = self.bench.checker.check(trial, instruction_upload=True)
                    if (
                        checked.ok
                        and checked.plan
                        and next(crossings(instances(trial)), None) is None
                    ):
                        build, report, parts, hits = (
                            trial,
                            checked,
                            instances(trial),
                            [],
                        )
                        (folder / "seated.py").write_text(script)
        for name, view in [("front", (180, 12)), ("angle", (150, 22))]:
            render(parts, view, size=1100).save(folder / (name + ".png"))
        # Count mesh faults on imperfect drafts too. Otherwise a blocked
        # instruction sequence hides collisions and beats every order repair.
        write_json(
            folder / "parts.json",
            {
                "counts": dict(Counter(p.part for p in parts)),
                "sections": {
                    section: dict(
                        Counter(p.part for p in parts if p.section == section)
                    )
                    for section in sorted({p.section for p in parts})
                },
                "joints": sorted(report.upload_pairs),
                "overlaps": sorted(report.overlap_pairs),
                "surface_crossings": hits,
            },
        )
        feedback, faults = diagnose(parts, report)
        if hits:

            def describe(i):
                p = parts[i]
                x, y, z = p.xyz
                return f"{p.section}/{p.part} origin ({x / 20:.2f},{-y / 8:.2f},{z / 20:.2f})"

            feedback += "\nAdditional transverse mesh intersections in rotated parts (must fix):\n"
            feedback += "\n".join(
                f"{describe(i)} vs {describe(j)}" for i, j in hits[:25]
            )
            feedback += "\nCheck half-stud grid phase, angle signs, and nearby pivot columns. A sloped cap must align with the stud under its high end."
            return Review(feedback, len(parts), faults=faults + len(hits))
        if not report.ok or not report.plan:
            return Review(feedback, len(parts), faults=max(1, faults))
        try:
            guide = to_ldraw(build, "Pip Engineer", report.plan)
            if self.allowed_ids:
                from pip_premium_chatgpt.engine.ldraw import load

                export = folder / "checked.ldr"
                export.write_text(guide)
                try:
                    illegal = check(self.allowed_ids, load(export))
                finally:
                    export.unlink()
                if illegal:
                    return Review(
                        "Unlisted IDs in instruction export: " + str(dict(illegal)),
                        len(parts),
                        faults=1000,
                    )
            printed = replay(
                guide, build.placements, report.plan.order, report.upload_pairs
            )
            normal = normalize_ldraw_upload(
                "model.ldr", guide.encode(), instructions=True
            )
            plan_instructions(normal, "Pip Engineer")
        except ValueError as exc:
            if allow_exchange:
                swapped = exchange(build, str(exc))
                if swapped:
                    import shutil

                    trial, indices = swapped
                    alt = folder / "seam"
                    result = self._review(
                        draft_script(trial), alt, allow_exchange=False
                    )
                    if result.guide and not (alt / "seated.py").exists():
                        for name in ("parts.json", "front.png", "angle.png"):
                            shutil.copyfile(alt / name, folder / name)
                        shutil.copyfile(alt / "build.py", folder / "seated.py")
                        write_json(folder / "seam.json", {"swapped": indices})
                        return result
            return Review(
                feedback + "\nInstruction failure: " + str(exc), len(parts), faults=1
            )
        return Review(feedback, len(parts), guide, printed, 0)

    def reseat(self, build, report):
        """Try small stud-aligned moves or bridging plates, with full upload verification."""
        bench = self.bench
        repair = DraftRepair(bench.checker, bench.shapes, bench.finder, bench.palette)
        candidate = reseated_details(
            build, report, repair, frozenset(), monotonic() + 4
        )
        if candidate and len(candidate.placements) <= LIMIT:
            checked = bench.checker.check(candidate, instruction_upload=True)
            if checked.ok and checked.plan:
                return candidate, checked
        return snap(bench, build, report, monotonic() + 8)
