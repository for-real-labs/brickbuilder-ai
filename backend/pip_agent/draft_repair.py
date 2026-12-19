"""Try small physical repairs, keeping only progress confirmed by the publication checker."""

from dataclasses import dataclass
from itertools import islice
from time import monotonic

from .catalog import PartFinder
from .checks import ModelChecker
from .kit import MAX_PLACEMENTS
from .palette import Palette
from .shape import ShapeLibrary
from .detail_bonding import rebonded_courses
from .detail_seating import reseated_details
from .detail_support import studded_supports, support_columns

_REPAIRABLE = {"overlap", "material", "floating", "sequence"}
_MAX_CHECKS = 64
_MAX_SECONDS = 120


@dataclass
class DraftRepair:
    checker: ModelChecker
    shapes: ShapeLibrary
    finder: PartFinder
    palette: Palette
    locked: frozenset[int] = frozenset()

    def _proposals(self, build, report, preserved, deadline):
        if report.overlap_pairs or report.floating_groups:
            moved = reseated_details(build, report, self, preserved, deadline)
            if moved is not None:
                yield moved
        if report.floating_groups and not report.overlap_pairs:
            yield from islice(rebonded_courses(build, report, self, preserved, deadline), 24)
        if report.unplaced and not report.overlap_pairs:
            yield from islice(studded_supports(build, report, self, preserved, deadline), 4)
        if (report.floating_groups or report.unplaced) and not report.overlap_pairs:
            yield from support_columns(build, report, self, preserved, deadline)

    def repair(self, build, report, preserved=frozenset()):
        """Keep an improving draft for Pip; only a complete, passing report qualifies for publication."""
        if (
            report.ok
            or len(report.overlap_pairs) > 48
            or len(report.floating_groups) > 48
            or build.links
            or build.required_joints
            or build.guide
            or build.credits
            or any(p.allow_overlap for p in build.placements)
            or any(issue.kind not in _REPAIRABLE for issue in report.errors)
        ):
            return None
        original = build
        count = len(original.placements)
        maximum = min(MAX_PLACEMENTS, count + min(48, max(4, count // 8)))
        deadline = monotonic() + _MAX_SECONDS
        tried_columns = set()
        checks = 0
        while checks < _MAX_CHECKS and monotonic() < deadline:
            for candidate in self._proposals(build, report, preserved, deadline):
                if monotonic() >= deadline or checks >= _MAX_CHECKS:
                    break
                if len(candidate.placements) > maximum:
                    continue
                if any(candidate.placements[i] != original.placements[i] for i in self.locked):
                    continue
                # The same unreachable column can be proposed at several consecutive assembly stops.
                if candidate.placements[: len(build.placements)] == build.placements:
                    additions = tuple(candidate.placements[len(build.placements) :])
                    if additions in tried_columns:
                        continue
                    tried_columns.add(additions)
                checked = self.checker.check(candidate)
                checks += 1
                if checked.ok or _improves(report, checked):
                    build, report = candidate, checked
                    break
            else:
                break
            if report.ok:
                break
        return (build, report) if build is not original else None


def _improves(before, after):
    if any(issue.kind not in _REPAIRABLE for issue in after.errors):
        return False
    old_loose = {i for group in before.floating_groups for i in group}
    new_loose = {i for group in after.floating_groups for i in group}
    if not after.overlap_pairs <= before.overlap_pairs:
        return False
    # A newly added connector can remain loose until its group is braced. Keep
    # the candidate only if it reduces the loose count and keeps seated pieces seated.
    if any(i < before.parts and i not in old_loose for i in new_loose):
        return False
    if new_loose - old_loose and len(new_loose) >= len(old_loose):
        return False
    if after.overlap_pairs < before.overlap_pairs or len(new_loose) < len(old_loose):
        return True
    # The newly added supports must themselves fit into the verified build order.
    return bool(before.unplaced and after.unplaced and len(after.unplaced) < len(before.unplaced))
