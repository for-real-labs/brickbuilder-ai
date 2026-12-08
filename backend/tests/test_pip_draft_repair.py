"""Synthetic builds covering Pip's local draft repairs."""

from collections import Counter
from time import monotonic

import pytest

from fable_agent.app import Workbench
from fable_agent.detail_bonding import rebonded_courses
from fable_agent.detail_seating import draft_script
from fable_agent.draft_repair import DraftRepair
from fable_agent_support import FakeRenderer, InlineRunner, World


def workbench(tmp_path, max_parts):
    world = World(tmp_path, assembly=True)
    return Workbench.open(
        {**world.settings(), "max_parts": max_parts}, runner=InlineRunner(world), renderer=FakeRenderer()
    )


SHELF = """module("Base")
place("3020", 0, 0, 0, 0)
step()
module("Shelf")
place("3024", 4, 1, 8, 0)
"""


@pytest.mark.parametrize(
    "limit,protected,passes", [(5, {"Base"}, True), (4, {"Base"}, False), (5, {"Base", "Shelf"}, False)]
)
def test_post_reaches_airborne_shelf_within_limits(tmp_path, limit, protected, passes):
    bench = workbench(tmp_path, limit)
    original = bench.runner.run(SHELF).build
    report = bench.checker.check(original)
    assert report.floating_groups == [[1]]

    repair = DraftRepair(bench.checker, bench.shapes, bench.finder, bench.palette)
    result = repair.repair(original, report, protected)
    if not passes:
        assert result is None
        return

    fixed, checked = result
    assert checked.ok and checked.plan and checked.bounds == report.bounds
    assert fixed.placements[:2] == original.placements
    assert Counter(p.part for p in fixed.placements[2:]) == {"3005": 2, "3024": 1}
    assert all(p.module == "Shelf" and p.color == 4 for p in fixed.placements[2:])
    assert bench.runner.run(draft_script(fixed)).build == fixed


def test_rebond_keeps_two_bricks_in_the_same_volume_and_connects_the_wall(tmp_path):
    bench = workbench(tmp_path, 3)
    original = bench.runner.run("""module("Base")
place("3023", 0, 0, 0, 0)
module("Wall")
place("3004", 4, 0, 1, 0)
place("3005", 4, 1, 1, 1)
""").build
    report = bench.checker.check(original)
    assert report.floating_groups == [[2]]
    repair = DraftRepair(bench.checker, bench.shapes, bench.finder, bench.palette)
    candidates = rebonded_courses(original, report, repair, {"Base"}, monotonic() + 5)
    fixed = next(build for build in candidates if bench.checker.check(build).ok)
    assert fixed.placements[0] == original.placements[0]
    assert [(p.part, p.color) for p in fixed.placements] == [(p.part, p.color) for p in original.placements]
    assert fixed.placements[1].matrix != original.placements[1].matrix
    assert bench.checker.check(fixed).bounds == report.bounds
