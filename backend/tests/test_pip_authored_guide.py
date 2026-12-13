from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from fable_agent.app import Workbench
from fable_agent.authored_guide import APPROACH, FINAL, Motion
from fable_agent.guide_reach import GuideReach
from fable_agent.kit import IDENTITY, Placement, to_ldraw
from fable_agent.ldraw import default_library_dir
from fable_agent.steering_fit import spindle_seated
from src.utils.pip_source_model import flat_view, import_source, read_source_build

# Spindle placement relative to its cup in the articulated steering column.
STEERING = np.array(
    [
        [0.85998023, -0.02976196, -0.50945908],
        [-0.02976244, 0.9936743, -0.10828887],
        [0.50945928, 0.10828903, 0.85365369],
    ]
)
QUARTER = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
DOWN = FINAL + " 0 1 0"
HELD = "0 // Guide page 2 | Keep it supported through motion 3."
RELEASE = "0 // Guide page 3 | Release them once this connection holds the pieces together."


def row(y, name="3005.dat", x=0, color=4, matrix=IDENTITY):
    return f"1 {color} {x} {y} 0 " + " ".join(map(str, matrix)) + f" {name}"


def at(name, pos=(0, 0, 0), matrix=IDENTITY):
    return Placement(name, 4, tuple(pos), tuple(np.ravel(matrix)))


@pytest.fixture(scope="module")
def bench():
    if not (default_library_dir() / "parts" / "92906.dat").is_file():
        pytest.skip("Full LDraw library required")
    return Workbench.open(
        {"assembly_rules": True, "pip_recovery": True, "software_rendering": True, "open_palette": True}
    )


def check(bench, lines):
    source = "\n".join(lines) + "\n"
    build = read_source_build(source, 100)
    return build, bench.checker.check(build)


@pytest.mark.parametrize(
    "offset,rotation,expected",
    [
        ((0, 0, 0), np.eye(3), True),
        ((0, 0, 2), STEERING, True),
        ((0, 0, 3), STEERING, False),
        ((1, 0, 2), STEERING, False),
        ((0, 0, 2), STEERING @ QUARTER, False),
        ((0, 0, 2), np.diag((1, -1, -1)), False),
        ((0, 0, 2), [[0.5, 0, 0.8660254], [0, 1, 0], [-0.8660254, 0, 0.5]], False),
    ],
)
def test_steering_requires_captured_ball_engaged_lugs_and_clear_neck(bench, offset, rotation, expected):
    # Check in an arbitrary common orientation and away from the world origin.
    centre = np.array([20, 30, -17])
    cup = at("92906", centre, QUARTER)
    driver = at("32494", centre + QUARTER @ offset, QUARTER @ rotation)
    assert spindle_seated(driver, cup) is expected
    found = bench.checker._assembly.measure([cup, driver])
    assert ((0, 1) in found.fits) is expected
    assert ((0, 1) in found.connectors.steering_misfits) is (not expected)


def test_preserves_repeated_benches_colors_steps_and_local_axes(bench):
    # Two copies built in their own local coordinates, then placed in a rotated tower.
    rotation = tuple(QUARTER.flat)
    source = (
        "\n".join(
            [
                "0 FILE main.ldr",
                row(0, "bench.ldr", color=1, matrix=rotation),
                "0 STEP",
                FINAL + " -1 0 0",
                row(0, "bench.ldr", x=48, color=4, matrix=rotation),
                "0 FILE bench.ldr",
                row(0, color=16),
                "0 STEP",
                DOWN,
                row(-24, color=16),
            ]
        )
        + "\n"
    )
    script, supplied = import_source(source.encode(), 4)
    build = read_source_build(supplied, 4)
    report = bench.checker.check(build)
    assert report.ok, report.to_text()
    assert report.plan.step_count == 6 and report.plan.motions == 6
    assert source == to_ldraw(build, plan=report.plan)
    assert [p.color for p in build.placements] == [1, 1, 4, 4]
    assert flat_view(source).count(".dat") == script.count("place_ldu") == 4
    assert build.guide.matches(build.placements)
    assert not build.guide.matches([replace(build.placements[0], position=(1, 0, 0)), *build.placements[1:]])
    assert not build.guide.matches([replace(build.placements[0], color=14), *build.placements[1:]])


def test_pip_refuses_a_printed_arrow_that_would_cross_engaged_studs(bench):
    _, report = check(bench, [row(0), "0 STEP", FINAL + " 1 0 0", row(-24)])
    assert not report.ok and "cannot seat the engaged studs" in report.to_text()


def test_six_parts_on_one_printed_step_are_refused(bench):
    lines = [row(0), "0 STEP"]
    for i in range(1, 7):
        lines.extend([DOWN, row(-24 * i)])
    _, report = check(bench, lines)
    assert not report.ok and "too many placements" in report.to_text()


def test_held_parts_require_a_retainer_before_advancing_the_step(bench):
    # One 1x2 brick joins the two temporarily separate 1x1 bricks underneath it.
    lines = [row(0), "0 STEP", HELD, DOWN, row(0, x=20), RELEASE, DOWN, row(-24, "3004.dat", x=10)]
    _, good = check(bench, lines)
    assert good.ok, good.to_text()
    _, previous_step = check(bench, [*lines[:5], "0 STEP", *lines[5:]])
    assert not previous_step.ok and "same step" in previous_step.to_text()
    _, unsecured = check(bench, [line for line in lines if line != RELEASE])
    assert not unsecured.ok and "unsecured" in unsecured.to_text()


def test_both_legs_of_staged_entry_check_all_previously_installed_parts(bench):
    # A third brick blocks the horizontal first leg at the specified staging height.
    pieces = [at("3005"), at("3005", (80, -48, 0))]
    paths = GuideReach(bench.library, pieces, SimpleNamespace())
    motion = Motion(1, (0, 1, 0), (1, 0, 0), 48)
    assert paths.obstacle({0}, {1}, motion, [set(), set()]) == 1
    assert paths.obstacle({0}, {1}, replace(motion, approach=(-1, 0, 0)), [set(), set()]) is None
    # A blocker strictly between the staged and final heights is caught on the final leg.
    pieces[1] = at("3005", (0, -48, 0))
    paths = GuideReach(bench.library, pieces, SimpleNamespace())
    assert paths.obstacle({0}, {1}, replace(motion, distance=100), [set(), set()]) == 1


def test_flexible_tyre_requires_matching_free_rim_and_seated_offset(bench):
    def wheel(rim, offset=(0, 0, 0)):
        parts = [at(rim), at("15413", offset)]
        connectors = bench.checker._assembly.measure(parts).connectors
        return GuideReach(bench.library, parts, connectors).tyre_on_rim(1, 0)

    assert wheel("56145")
    assert not wheel("56145", (0, 0, 5))
    assert not wheel("4624")


@pytest.mark.parametrize(
    "invalid", [FINAL + " 0 0 0", APPROACH + "1 0 0 to a staging point -8 LDU from the seated position."]
)
def test_malformed_guide_directions_are_rejected(invalid):
    with pytest.raises(ValueError, match="Invalid guide"):
        read_source_build("\n".join([row(0), "0 STEP", DOWN, invalid, row(-24)]), 2)


def test_an_edit_replays_its_recolored_bench_at_the_existing_mount(bench):
    source = "\n".join([
        "0 FILE main.ldr",
        row(0, "3003.dat"),
        "0 STEP",
        DOWN,
        row(-24, "bench.ldr"),
        "0 FILE bench.ldr",
        "0 // Guide page 1 | bench 1 | Set the red brick down.",
        row(0),
        "0 STEP",
        DOWN,
        row(-24),
    ])
    original = read_source_build(source, 100)
    edited = replace(original, placements=[original.placements[0],
                     replace(original.placements[2], color=1), original.placements[1]])
    report = bench.checker.check(edited)
    assert report.ok and report.plan and report.plan.source
    assert report.plan.motions == len(original.guide.operations)
    assert "0 FILE bench.ldr" in report.plan.source
    assert "Install the highlighted piece." in report.plan.source
    exported = read_source_build(report.plan.source, 100)
    assert [part.color for part in exported.placements] == [4, 4, 1]
    assert bench.checker.check(exported).ok


def test_draft_recovery_restores_the_missing_bench_mount_and_keeps_an_unrelated_edit():
    from fable_agent.guide_edits import restore_detached_bench

    original = read_source_build("\n".join([
        "0 FILE main.ldr",
        row(0, "3003.dat"),
        "0 STEP",
        DOWN,
        row(-24, "3004.dat"),
        "0 STEP",
        DOWN,
        row(-48, "bench.ldr"),
        "0 STEP",
        DOWN,
        row(-24, "3005.dat", x=20),
        "0 FILE bench.ldr",
        row(0, "3005.dat"),
    ]), 100)
    first, mount, bench_part, decoration = original.placements
    edited = replace(original, placements=[first, replace(bench_part, part="3002"),
                                           replace(decoration, color=1)])

    def measure(parts):
        return {(0, 1), (1, 2), (0, 3)} if len(parts) == 4 else {(0, 2)}

    repaired = restore_detached_bench(original.guide, edited, measure)
    assert repaired is not None
    assert repaired.placements == [first, replace(decoration, color=1), mount, bench_part]
    assert restore_detached_bench(original.guide, edited, lambda parts: {(0, 1)}) is None
