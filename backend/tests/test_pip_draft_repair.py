"""Synthetic builds covering Pip's local draft repairs."""

from collections import Counter
from time import monotonic

import pytest

from pip_agent.app import Workbench
from pip_agent.checks import Issue, Report
from pip_agent.detail_bonding import rebonded_courses
from pip_agent.detail_seating import draft_script
from pip_agent.draft_repair import DraftRepair, _improves
from pip_agent_support import FakeRenderer, InlineRunner, World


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


@pytest.mark.parametrize(
    "remaining, improves", [([5, 9], True), ([2, 5, 9], False), ([0, 9], False)],
)
def test_partial_repair_may_add_a_loose_connector_only_if_it_seats_original_pieces(remaining, improves):
    before = Report(parts=9, floating_groups=[[2, 5, 7]], overlap_pairs={(1, 2)})
    after = Report(parts=10, floating_groups=[remaining])
    assert _improves(before, after) is improves


def test_overlap_reseating_continues_when_the_draft_also_has_a_sequence_error(tmp_path):
    bench = workbench(tmp_path, 2)
    model = bench.runner.run(
        'module("Base")\nplace("3020", 0, 0, 0, 0)\nmodule("Trim")\nplace("3005", 4, 0, 0, 0)'
    ).build
    report = bench.checker.check(model)
    assert report.overlap_pairs
    report.errors.append(Issue("sequence", "Some pieces cannot be inserted", (1,)))

    repair = DraftRepair(bench.checker, bench.shapes, bench.finder, bench.palette)
    fixed, checked = repair.repair(model, report, {"Base"})
    assert checked.ok and checked.plan
    assert fixed.placements[0] == model.placements[0]


def test_support_hints_ignore_studs_on_other_floating_groups(tmp_path):
    from pip_agent.detail_support import support_hints

    bench = workbench(tmp_path, 10)
    model = bench.runner.run(SHELF + '\nmodule("Top")\nplace("3024", 4, 1, 13, 0)').build
    groups = bench.checker.check(model).floating_groups
    assert len(groups) == 2
    # The grounded base is too far below Top. Only the loose shelf is close.
    assert not support_hints(model.placements, groups, "Top", bench.shapes)
    assert "gap 7 plates" in support_hints(model.placements, groups, "Shelf", bench.shapes)


def test_smooth_sill_below_a_stranded_stack_gets_one_matching_plate(tmp_path):
    bench = workbench(tmp_path, 16)
    model = bench.runner.run("""
place("3020", 0, 0, 0, 0)
module("Sill")
place("3070b", 4, 0, 1, 0)
place("3024", 0, 2, 1, 0)
module("Facade")
for y in range(2, 17, 3):
    place("3005", 4, 2, y, 0)
    if y in (2, 11):
        place("3005", 4, 0, y, 0)
        place("3005", 4, 1, y, 0)
    else:
        place("3004", 4, 0, y, 0)
place("3010", 4, 0, 17, 0)
""").build
    report = bench.checker.check(model)
    assert report.unplaced and [e.kind for e in report.errors] == ["sequence"]
    repair = DraftRepair(bench.checker, bench.shapes, bench.finder, bench.palette)
    fixed, checked = repair.repair(model, report)
    assert checked.ok and checked.plan and checked.bounds == report.bounds
    assert fixed.placements[1].part == "3024" and fixed.placements[1].color == 4
    assert fixed.placements[2:] == model.placements[2:]
    assert repair.repair(model, report, {"Sill"}) is None


def test_locked_loose_piece_gets_a_bridge_instead_of_moving(tmp_path):
    bench = workbench(tmp_path, 10)
    model = bench.runner.run("""
place("3020", 0, 0, 0, 0)
place("3024", 4, 3, 1, 0)
place("3024", 4, 4, 1, 0)
place("3005", 0, 0, 1, 0)
""").build
    report = bench.checker.check(model)
    assert report.floating_groups == [[2]]
    repair = DraftRepair(bench.checker, bench.shapes, bench.finder, bench.palette, locked=frozenset({2}))
    fixed, checked = repair.repair(model, report)
    assert checked.ok and checked.plan
    assert fixed.placements[:-1] == model.placements
    assert fixed.placements[-1].part == "3023"
