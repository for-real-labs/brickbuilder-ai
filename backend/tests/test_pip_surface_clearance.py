from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from pip_agent.clearance import SurfaceClearance
from pip_agent.kit import Placement
from pip_agent.ldraw import LDrawError, LDrawLibrary

IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1)
QUARTER = (0, 0, 1, 0, 1, 0, -1, 0, 0)


def cuboid(lo, hi):
    vertices = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    faces = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]]
    return np.array([vertices[[f[0], f[i], f[i + 1]]] for f in faces for i in (1, 2)], dtype=float)


def at(part, pos=(0, 0, 0), matrix=IDENTITY):
    return Placement(part, 4, pos, matrix)


def test_clearance_uses_all_columns_and_keeps_containment_and_thin_penetration():
    walls = np.concatenate([cuboid((-12, -3, -4), (-4, 4, 4)), cuboid((4, -3, -4), (12, 4, 4))])
    shapes = {"walls": walls, "solid": cuboid((-8, -8, -8), (8, 8, 8)), "pin": cuboid((-1, -1, -1), (1, 1, 1))}
    check = SurfaceClearance(SimpleNamespace(complete_surface=shapes.__getitem__)).separates
    assert check(at("walls", (20, 0, 20), QUARTER), at("pin", (20, 0, 20)))
    assert check(at("solid"), at("pin", (9, 0, 0)))
    assert not check(at("solid"), at("pin", (8.998, 0, 0)))
    assert not check(at("solid"), at("pin"))
    assert not check(at("walls"), at("pin", (-6, 0, 0)))
    assert not check(at("pin"), at("pin"))


def test_underneath_path_checks_the_space_between_the_two_endpoints():
    shapes = {"bar": cuboid((-2, -2, -2), (2, 2, 2))}
    check = SurfaceClearance(SimpleNamespace(complete_surface=shapes.__getitem__)).separates
    sweep = SurfaceClearance(SimpleNamespace(complete_surface=shapes.__getitem__)).clear_from_below
    assert check(at("bar"), at("bar", (0, 20, 0)))
    assert not sweep(at("bar"), at("bar", (0, 20, 0)))
    assert sweep(at("bar"), at("bar", (5, 20, 0)))


def test_open_face_cannot_clear_a_part_inside_and_unavailable_data_fails_closed():
    mesh = cuboid((-10, -10, -10), (10, 10, 10))

    def surface(part):
        if part == "open":
            return mesh[:-2]
        if part == "pin":
            return mesh / 10
        raise LDrawError("missing part")

    check = SurfaceClearance(SimpleNamespace(complete_surface=surface)).separates
    assert not check(at("open"), at("pin", (0, 0, 8)))
    assert not check(at("unknown"), at("pin", (20, 20, 20)))


@pytest.mark.parametrize("bad", ["1 16 0 0 0 1 0 0 0 1 0 0 0 1 missing.dat", "3 16 0 0"])
def test_nested_incomplete_ldraw_can_render_but_cannot_clear_a_collision(tmp_path: Path, bad):
    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "child.dat").write_text("3 16 0 0 0 10 0 0 0 10 0\n" + bad)
    (parts / "model.dat").write_text("1 16 0 0 0 1 0 0 0 1 0 0 0 1 child.dat")
    library = LDrawLibrary(tmp_path)
    assert len(library.surface("model")) == 1
    with pytest.raises(LDrawError, match="Incomplete"):
        library.complete_surface("model")


def test_closed_axle_hole_checks_the_actual_stud_seat_and_allows_a_legal_order():
    from pip_agent.checks import StudContact
    from pip_agent.stud_order import BlockedStudPlacement, StudMounts
    from pip_agent.threaded_seats import threaded_stud_stops

    from pip_agent.ldraw import Port
    x, up = (1, 0, 0), (0, -1, 0)
    geometry = {"axle": [Port("axle", (0, 0, 0), x)], "beam": [Port("axle_hole", (0, 0, 0), x)], "plate": []}
    library = SimpleNamespace(ports=geometry.__getitem__, geometry=lambda part: SimpleNamespace(
        studs=[] if part == "axle" else [(0, 0, 0, *up)], triangles=np.zeros((1, 3, 3))))
    placements = [at("plate"), at("axle"), at("beam")]
    contacts = [StudContact(0, 2, up)]
    stops = threaded_stud_stops(library, placements, {1: [(0, 2)]}, contacts)
    assert stops == {2: {(1, 0)}}
    mounted = StudMounts(3, [(0, 2, up)], threaded_stops=stops)
    neighbors = [{1, 2}, {0, 2}, {0, 1}]
    with pytest.raises(BlockedStudPlacement):
        mounted.verify([0, 1, 2], {}, neighbors, {0})
    mounted.verify([0, 2, 1], {}, neighbors, {0})
    order, _ = mounted.arrange([0, 1, 2], neighbors, {0}, 5, lambda *_: False, lambda _: {})
    assert order == [0, 2, 1]
    # A coarse probe that missed the socket cannot establish an insertion axis.
    assert not threaded_stud_stops(library, [at("plate", (2, 0, 0)), *placements[1:]], {1: [(0, 2)]}, contacts)
    geometry["beam"][0] = Port("clip", (0, 0, 0), x)
    assert not threaded_stud_stops(library, placements, {1: [(0, 2)]}, contacts)


def test_seam_split_preserves_real_edges_and_cancels_exact_t_junctions():
    from pip_agent.clearance import _split_seams
    points = np.array([(0, 0, 0), (2, 0, 0), (1, 0, 0), (0, 1, 0)], float)
    edges = np.array([(0, 1), (0, 2), (1, 2), (0, 3)])
    assert _split_seams(points, edges).tolist() == [[0, 3]]


def test_real_mustang_bracket_and_plate_clear_without_exempting_the_pair():
    from pip_agent.app import Workbench
    from pip_agent.kit import Build
    from pip_agent.ldraw import default_library_dir

    root = default_library_dir()
    if not root or not (Path(root) / "parts" / "73825.dat").is_file():
        pytest.skip("Full LDraw parts library required for the Mustang fixture")
    bench = Workbench.open(
        {"ldraw_dir": str(root), "assembly_rules": True, "pip_recovery": True, "software_rendering": True}
    )
    bracket = at("73825", matrix=(0, 0, -1, 0, 1, 0, 1, 0, 0))
    for y, cleared in ((-16, 1), (-4, 0)):
        report = bench.checker.check(Build([bracket, at("3023b", (0, y, 10), QUARTER)]))
        assert report.to_dict()["overlap_review"] == {"candidates": 1, "cleared": cleared, "unresolved": 1 - cleared}
        assert ("overlap" in {i.kind for i in report.errors}) == (cleared == 0)


def test_only_the_mated_stud_is_removed_from_a_headlight_brick():
    from pip_agent.app import Workbench
    from pip_agent.ldraw import default_library_dir

    if not (default_library_dir() / "parts" / "85984.dat").is_file():
        pytest.skip("Full LDraw parts library required")
    bench = Workbench.open({"assembly_rules": True, "pip_recovery": True, "software_rendering": True})
    check = SurfaceClearance(bench.library, bench.connectors)
    brick = at("4070")
    slope = at("85984", (10, 10, -6), (1, 0, 0, 0, 0, -1, 0, 1, 0))
    # Use the LDraw stud frame to exercise primitive selection on a brick with two studs.
    studs = bench.library.geometry("4070").studs
    partial = bench.library.without_seated_studs("4070", (tuple(studs[0]),))
    body = bench.library.geometry("4070").triangles
    assert len(body) < len(partial) < len(bench.library.surface("4070"))
    assert check.separates(brick, slope)
    assert not check.separates(brick, at("85984", (10, 10, -3), slope.matrix))
    assert not check.separates(brick, at("4070"))
    assert not check.separates(slope, slope)


def test_pip_repair_keeps_a_clear_bracket_and_cuts_a_duplicate_brick():
    from pip_agent.app import Workbench
    from pip_agent.kit import Build
    from pip_agent.ldraw import default_library_dir
    from pip_agent.repair import BuildRepairer

    if not (default_library_dir() / "parts" / "73825.dat").is_file():
        pytest.skip("Full LDraw parts library required")
    bench = Workbench.open({"assembly_rules": True, "open_palette": True, "software_rendering": True})
    repair = BuildRepairer(bench.library, bench.shapes, bench.palette, bench.finder, require_material=True)
    bracket = at("73825", matrix=(0, 0, -1, 0, 1, 0, 1, 0, 0))
    start = Build([bracket, at("3023b", (0, -16, 10), QUARTER)])
    result, edits = repair.repair(start)
    assert result.placements == start.placements and not edits
    result, edits = repair.repair(Build([at("3001"), at("3001")]))
    assert len(result.placements) == 1 and edits.removed


def test_tyre_bore_keeps_hub_clearance_but_detects_material_across_the_tread():
    from pip_agent.vehicle import WheelReview, _bore_radius

    # The face nearest the axle has its nearest point on an edge, between its vertices.
    tyre = cuboid((5, -10, -3), (9, 10, 3))
    assert _bore_radius(tyre, 2) == pytest.approx(5)
    shapes = {"axle": cuboid((-1, -1, -1), (1, 1, 1)), "crossbar": cuboid((-8, -1, -1), (8, 1, 1))}
    review = WheelReview(SimpleNamespace(surface=shapes.__getitem__))
    args = (np.zeros(3), np.array([0.0, 0.0, 1.0]), 20, 12, 5)
    assert review._intrusion(at("axle"), *args) == 0
    assert review._intrusion(at("crossbar"), *args) > 0


def test_an_alternate_order_has_to_pass_the_same_connected_replay(monkeypatch):
    from pip_agent.kit import Build
    from pip_agent.sequence import NoSequence, SequencePlanner

    build = Build([at("3001"), at("3002"), at("3003")])
    planner = SequencePlanner(None, retry_order=True)
    attempted = []

    def candidate(build, joints, foundation, ends, *, preference):
        attempted.append(preference)
        return [0, 1, 2] if preference == "source" else [0, 2, 1]

    monkeypatch.setattr(planner, "_order", candidate)
    assert planner.plan(build, [], {}, {(0, 1), (1, 2)}).order == (0, 1, 2)
    assert attempted == ["height", "source"]
    with pytest.raises(NoSequence):
        planner.plan(build, [], {}, {(0, 1)})


def test_a_stud_in_empty_space_cannot_count_as_a_second_mounting_direction():
    frames = np.array([[0.0, 0.0, 0.0, 0.0, -1.0, 0.0]])
    mantle = cuboid((5.9, -4, -1), (8, 0, 1))
    only_cap = cuboid((-10, -8, -10), (10, -4, 10))
    parts = {"socket": mantle, "void": only_cap}
    library = SimpleNamespace(complete_surface=parts.__getitem__, geometry=lambda part: SimpleNamespace(studs=frames))
    check = SurfaceClearance(library)
    assert check.possible_stud_contact(at("stud"), at("socket"), (0, -1, 0))
    assert not check.possible_stud_contact(at("stud"), at("void"), (0, -1, 0))
    assert not check.possible_stud_contact(at("stud"), at("socket", (20, 0, 0)), (0, -1, 0))


def test_corvette_mudguard_clears_stock_tire_and_detects_a_displaced_tire():
    from pip_agent.ldraw import default_library_dir

    if not (default_library_dir() / "LDConfig.ldr").is_file():
        pytest.skip("needs an LDraw parts library")
    clearance = SurfaceClearance(LDrawLibrary()).separates
    guard = at("18974")
    tire = at("18977", (0, 42, -16))
    assert clearance(guard, tire) and clearance(tire, guard)
    assert not clearance(guard, at("18977", (0, 34, -16)))  # rubbed crown
    assert not clearance(guard, at("18977", (0, 42, -3)))  # rubbed inboard wall


def test_tooth_plate_connects_at_its_socket_and_cannot_float_one_stud_over():
    from pip_agent.app import Workbench
    from pip_agent.kit import Build
    from pip_agent.ldraw import default_library_dir

    if not all((default_library_dir() / "parts" / name).is_file() for name in ("49668.dat", "4073.dat")):
        pytest.skip("Full LDraw parts library required")
    bench = Workbench.open({"assembly_rules": True, "pip_recovery": True, "software_rendering": True})
    support = at("4073")
    misplaced = at("49668", (20, -8, 0), QUARTER)
    seated = at("49668", (0, -8, 0), QUARTER)

    assert not bench.checker.measured_joint_pairs([support, misplaced])
    assert any(issue.kind == "floating" for issue in bench.checker.check(Build([support, misplaced])).errors)
    assert bench.checker.measured_joint_pairs([support, seated]) == {(0, 1)}
    assert bench.checker.check(Build([support, seated])).ok


def test_imported_container_door_requires_its_exact_closed_pose():
    def missing(part):
        raise LDrawError("missing")

    separates = SurfaceClearance(SimpleNamespace(complete_surface=missing)).separates
    box = at("4345b", (40, -72, 480), QUARTER)
    door = at("4346", box.position, QUARTER)
    assert separates(box, door) and separates(door, box)
    assert not separates(box, at("4346", box.position))
    assert not separates(box, at("4346", (40, -72, 481), QUARTER))
    assert not separates(box, at("4345b", box.position, QUARTER))


@pytest.mark.parametrize("offset,connected", [((0, 0), True), ((10, 10), True), ((-10, 10), True),
                                               ((0, 10), False), ((10, 8), False)])
def test_2x2_jumper_accepts_standard_and_centered_stud_positions(offset, connected):
    from pip_agent.app import Workbench
    from pip_agent.ldraw import default_library_dir

    if not all((default_library_dir() / "parts" / name).is_file() for name in ("87580.dat", "3024.dat")):
        pytest.skip("Full LDraw parts library required")
    bench = Workbench.open({"open_palette": True, "assembly_rules": True, "pip_recovery": True})
    support = at("3024")
    part = at("87580", (offset[0], -8, offset[1]), QUARTER)
    assert bool(bench.checker.measured_joint_pairs([support, part])) is connected


def test_opposed_pins_require_both_halves_of_the_same_axle_socket():
    from pip_agent.fits import FitFinder
    from pip_agent.ldraw import default_library_dir

    root = default_library_dir()
    if not (root / "parts/60483.dat").is_file():
        pytest.skip("Requires LDraw library")
    finder = FitFinder(LDrawLibrary(root))
    socket = at("60483", matrix=(0, -1, 0, 1, 0, 0, 0, 0, 1))
    left = at("43093", (-20, 0, 0))
    reverse = (-1, 0, 0, 0, 1, 0, 0, 0, -1)
    assert not finder.find([socket, left])
    assert not finder.find([socket, left, at("43093", (21, 0, 0), reverse)])
    assert finder.find([socket, left, at("43093", (20, 0, 0), reverse)]) == {(0, 1), (0, 2)}
    axle = at("4519", matrix=(0, -1, 0, 1, 0, 0, 0, 0, 1))
    assert finder.find([axle, at("4032a")]) == {(0, 1)}
    assert not finder.find([axle, at("4032a", (10, 0, 0))])


@pytest.mark.parametrize("part", ["85940", "78258"])
def test_bar_is_not_a_stud_socket(part):
    from pip_agent.connectors import ConnectorFindings

    assert not ConnectorFindings.allows_stud_contact(at(part), (0, -1, 0))
    assert ConnectorFindings.allows_stud_contact(at("3024"), (0, -1, 0))


def test_corner_requires_every_triangle_outside_the_open_octant():
    from pip_agent.clearance import _in_open_corner

    walls = np.concatenate([cuboid((-5, -5, -5), (0, 5, 5)), cuboid((0, -5, -5), (5, 0, 5)),
                            cuboid((0, 0, -5), (5, 5, 0))])
    assert _in_open_corner(walls, cuboid((0, 0, 0), (2, 2, 2)))
    assert not _in_open_corner(walls, cuboid((0, 0, -0.01), (2, 2, 2)))
