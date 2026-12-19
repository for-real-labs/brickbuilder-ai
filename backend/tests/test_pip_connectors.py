"""Joints from connector data, Technic seating and the wheel review of the v2 methods."""

from dataclasses import replace

import numpy as np
import pytest

from pip_agent.kit import Build, Placement
from pip_agent.ldraw import default_library_dir

IDENTITY = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
X_ONTO_Z = (0.0, 0.0, -1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 0.0)  # turns a part's x axis onto z
real_parts = pytest.mark.skipif(
    not (default_library_dir() / "LDConfig.ldr").is_file(),
    reason="needs an LDraw parts library")


def placed(part, position=(0.0, 0.0, 0.0), matrix=IDENTITY):
    return Placement(part, 7, position, matrix)


@pytest.fixture(scope="module")
def bench():
    from pip_agent.app import Workbench
    return Workbench.open({"ldraw_dir": None, "catalog_path": None, "open_palette": True, "max_parts": 500,
                           "assembly_rules": True})


@pytest.fixture(scope="module")
def review():
    from pip_agent.connectors import ConnectorReview
    return ConnectorReview()


def kinds(issues):
    return [issue.kind for issue in issues]


# ----- what fits what ----------------------------------------------------------

@real_parts
def test_a_pane_is_joined_to_its_own_frame_and_refused_in_another(review, bench):
    from pip_agent.seats import seat
    assert review.review([placed("60592"), placed("60601", seat("60592", "60601"))]).joints == {(0, 1)}
    wrong = review.review([placed("60596"), placed("60601")])  # a 1 x 2 x 2 pane in a door frame
    assert not wrong.joints and [(a, b) for a, b, _ in wrong.unseated()] == [(0, 1)]
    assert "fit" in kinds(bench.checker.check(Build([placed("60596"), placed("60601")])).errors)


@pytest.mark.parametrize(("frame", "offset"), [("57894", (0, 4.5, -3)), ("60596", (0, 4.5, 5))])
def test_tall_glazing_has_the_documented_seat_in_both_frames(frame, offset):
    from pip_agent.seats import seat

    assert seat(frame, "57895") == offset


@real_parts
@pytest.mark.parametrize("facing", ["front", "back", "left", "right"])
def test_glazed_exit_has_a_build_order_with_its_pane_seated(bench, review, facing):
    from pip_agent.helpers.doors import build_door
    from pip_agent.kit import Kit

    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    frame, pane = build_door(kit, 0, 0, 0, style="glazed", glass="Trans_Light_Blue", facing=facing)
    assert review.review(kit.build.placements).joints == {(frame, pane)}
    report = bench.checker.check(kit.build)
    assert report.ok, report.to_text()
    assert report.plan.order == (frame, pane)

    misplaced = [placed("57894"), placed("57895", (0, 6.25, 0))]
    assert not review.review(misplaced).joints


@real_parts
def test_pip_repairs_the_old_glazing_offset_without_moving_the_frame(bench):
    from pip_agent.repair import BuildRepairer

    frame = placed("57894", (80, -160, 650), X_ONTO_Z)
    pane = placed("57895", (80, -153.75, 650), X_ONTO_Z)
    build = Build([frame, pane])
    repairer = BuildRepairer(bench.library, bench.shapes, bench.palette, bench.finder, require_material=True)

    assert not bench.checker.check(build).ok
    repaired, repairs = repairer.repair(build)
    assert repaired.placements == [frame, replace(pane, position=(83, -155.5, 650))]
    assert repairs.seated_glazing == 1 and bench.checker.check(repaired).ok

    duplicate = replace(pane, position=(83, -155.5, 650))
    far = replace(pane, position=(80, -142, 650))
    for unrepairable in (Build([frame, pane, duplicate]), Build([frame, far])):
        repaired, repairs = repairer.repair(unrepairable)
        assert not repairs.seated_glazing and repaired.placements == unrepairable.placements


@real_parts
def test_a_declared_joint_between_parts_that_do_not_fit_is_an_error(bench):
    build = Build([placed("60596"), placed("60601", (0.0, -200.0, 0.0))], [(0, 1, "pane in its frame")])
    report = bench.checker.check(build)
    assert any(issue.kind == "joint" and "do not" in issue.message for issue in report.errors)


@real_parts
def test_inset_puts_a_nested_part_on_the_seat_the_data_gives(bench, review):
    from pip_agent.kit import Kit
    from pip_agent.seats import seat
    assert seat("51239", "51266") == (0.0, 4.25, 5.0)
    assert seat("3001", "3002") is None  # two bricks have no seat for each other
    for frame, pane in (("60592", "60601"), ("51239", "51266"), ("2493b", "2494")):
        kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
        host = kit.place(frame, "White", 0, 0, 0)
        kit.inset(pane, "Trans_Clear", host)
        assert review.review(kit.build.placements).joints == {(0, 1)}, (frame, pane)


@real_parts
def test_every_window_and_door_the_helpers_build_seats_its_pane(bench, review):
    from pip_agent.helpers import HELPERS, bind
    from pip_agent.kit import Kit, KitError
    for helper in ("window", "door"):
        for style in HELPERS[helper].styles:
            kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
            try:
                bind(kit)[helper](0, 0, 0, style=style)
            except (KitError, TypeError):
                continue
            found = review.review(kit.build.placements)
            assert not found.unseated(), (helper, style, found.unseated())


@real_parts
def test_wing_plates_stack_on_a_single_stud_at_any_angle(bench):
    angle = np.radians(17)
    turn = np.array([[np.cos(angle), 0, np.sin(angle)], [0, 1, 0], [-np.sin(angle), 0, np.cos(angle)]])
    origin = turn @ np.array([10.0, 0.0, -10.0])
    matrix = tuple(float(v) for v in turn.ravel())
    build = Build([placed("3024"), placed("65429", tuple(origin + [0, -8, 0]), matrix),
                   placed("65429", tuple(origin + [0, -16, 0]), matrix)])
    report = bench.checker.check(build)
    assert "floating" not in kinds(report.errors) and "separate" not in kinds(report.errors)


# ----- wheels as running gear ---------------------------------------------------

@real_parts
def test_wheel_findings_are_warnings_on_a_build_and_name_the_parts(bench):
    from pip_agent.vehicle import WheelReview
    side = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
    tyres = [placed("3641", (x, y, z), side) for x, y, z in ((-30, 0, 0), (30, 0, 0), (-30, 0, 100), (30, -8, 100))]
    found = WheelReview(bench.library).review(tyres, {}, set(), lambda index: f"#{index}")
    assert {item.code for item in found} == {"vehicle.ground_contact", "vehicle.axle_symmetry"}
    assert all("#" in item.message for item in found)
    report = bench.checker.check(Build(tyres))
    assert "vehicle" in kinds(report.warnings) and "vehicle" not in kinds(report.errors)
    # A spare lying flat on the other four is not on their axis, and is not reported.
    square = [placed("3641", (x, 0, z), side) for x, z in ((-30, 0), (30, 0), (-30, 100), (30, 100))]
    assert WheelReview(bench.library).review([*square, placed("3641", (0, -60, 50))], {}, set(), str) == []


# ----- what the request is about decides how strict the vehicle review is -------------------

@pytest.mark.parametrize(("request_text", "kind"), [
    ("A red pickup truck on a road base", "road"), ("An orange off-road jeep", "road"),
    ("A truck carrying a boat", "road"), ("A tugboat", "boat"), ("A seaplane on the water", "aircraft"),
    ("A fighter jet", "aircraft"), ("A vintage motorcycle", "motorcycle"),
    ("A lake house with a small dock", None), ("Fire fighters at a station", None), ("A fish tank", None),
    ("", None), (None, None),
])
def test_the_kind_of_vehicle_is_read_from_the_request(request_text, kind):
    from pip_agent.vehicle import vehicle_kind
    assert vehicle_kind(request_text) == kind


@real_parts
def test_wheel_problems_are_errors_only_when_the_request_is_a_wheeled_vehicle(bench):
    from pip_agent.vehicle import WheelReview
    side = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
    lifted = [placed("3641", (x, y, z), side) for x, y, z in ((-30, 0, 0), (30, 0, 0), (-30, 0, 100), (30, -8, 100))]
    review = WheelReview(bench.library)
    as_car = {item.code: item.error for item in review.review(lifted, {}, set(), str, "road")}
    assert as_car["vehicle.ground_contact"] is True and as_car["vehicle.axle_symmetry"] is False
    assert not any(item.error for item in review.review(lifted, {}, set(), str, None))


@real_parts
def test_a_part_inside_the_space_a_tyre_turns_in_is_reported_and_one_above_it_is_not(bench):
    from pip_agent.checks import world_boxes
    from pip_agent.vehicle import WheelReview
    side = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
    tyre = placed("3641", (0, -18, 0), side)  # radius 18: it reaches from y=0 up to y=-36
    review = WheelReview(bench.library)
    for height, reported in ((-30, True), (-40, False)):  # a 1 x 2 plate's underside at that height
        plate = placed("3023", (0, height - 8, 0), side)
        boxes = {1: world_boxes(bench.shapes.get("3023"), plate)}
        found = review.review([tyre, plate], boxes, set(), str, "road")
        assert ("vehicle.wheel_space" in {item.code for item in found}) is reported, height
    # The road it stands on is not in its way, and a spare lying on its side is not checked at all.
    road = placed("3020", (0, 8, 0))
    found = review.review([tyre, road], {1: world_boxes(bench.shapes.get("3020"), road)}, set(), str, "road")
    assert "vehicle.wheel_space" not in {item.code for item in found}
    flat = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, -1.0, 0.0)  # turns the tyre's axis upright
    spare = placed("3641", (0, -18, 0), flat)
    plate = placed("3023", (0, -16, 0), side)  # inside the circle it would turn in, were it a wheel
    found = review.review([spare, plate], {1: world_boxes(bench.shapes.get("3023"), plate)}, set(), str, "road")
    assert "vehicle.wheel_space" not in {item.code for item in found}


@real_parts
def test_a_plane_whose_wing_is_missing_on_one_side_is_reported_and_a_mirrored_one_is_not(bench):
    from pip_agent.checks import world_boxes
    from pip_agent.vehicle import WheelReview
    def boxes_of(parts):
        return {i: world_boxes(bench.shapes.get(p.part), p) for i, p in enumerate(parts)}
    lift = -48  # on a stand: what is within three plates of the ground is its base, not its shape
    body = [placed("3001", (0, lift - 24, z)) for z in (-80, -40, 0, 40)]  # a fuselage along z, longer in front
    body.append(placed("3022", (0, lift - 32, -120)))  # and a nose: the plane is not the same front and back
    wings = [placed("3001", (x, lift - 24, 0)) for x in (-40, -80, 40, 80)]
    base = [placed("3020", (-60, -8, 0)), placed("3001", (0, -48, 0))]  # off-centre base and a pillar
    review = WheelReview(bench.library)
    whole = [*base, *body, *wings]
    assert review.review(whole, boxes_of(whole), set(), str, "aircraft") == []
    one_sided = [*base, *body, *wings[:2]]
    found = review.review(one_sided, boxes_of(one_sided), set(), str, "aircraft")
    assert [item.code for item in found] == ["vehicle.symmetry"] and not found[0].error
    assert review.review(one_sided, boxes_of(one_sided), set(), str, None) == []  # not a plane: not checked


@real_parts
def test_saved_truck_rims_are_outside_the_bricks_even_when_connector_anchors_coincide(bench):
    # In the original truck the old rim anchor was at the same station as the adjacent brick.
    parts = [placed("3707", (60, -54, 200)),
             placed("56904", (-10, -54, 200), X_ONTO_Z),
             placed("56904", (130, -54, 200), (0, 0, 1, 0, 1, 0, -1, 0, 0)),
             placed("32064a", (10, -64, 200), (0, 0, 1, 0, 1, 0, -1, 0, 0)),
             placed("32064a", (110, -64, 200), (0, 0, 1, 0, 1, 0, -1, 0, 0))]
    measured = bench.checker._assembly.measure(parts)
    stations = {part: at for at, part in measured.connectors.shafts[0]}
    assert stations[1] < stations[3] < stations[4] < stations[2]


@real_parts
def test_lookup_uses_ldraw_ports(bench):
    assert "axle at" in bench.connectors.seat_description("3707")


@pytest.mark.parametrize("matrix", [IDENTITY, X_ONTO_Z])
def test_pip_seats_opening_window_in_deep_frame(matrix):
    from pip_agent.repair import BuildRepairer, Repairs
    from pip_agent.seats import seat

    assert seat("60598", "60603") == (0, 8, -15)
    frame = placed("60598", (80, -160, 650), matrix)
    pane = placed("60603", (80, -150, 650), matrix)
    seated = replace(pane, position=(80 - 15 * matrix[2], -152, 650 - 15 * matrix[8]))
    fixed = BuildRepairer._seat_glazing(Build([frame, pane]), Repairs())
    assert fixed.placements == [frame, seated]
    for parts in ([frame, pane, seated], [frame, replace(pane, module="Other")],
                  [frame, replace(pane, position=(80, -150, 655))]):
        assert BuildRepairer._seat_glazing(Build(parts), Repairs()).placements == parts


@real_parts
def test_deep_frame_checks_require_the_actual_pane_seat(bench, review):
    frame = placed("60598")
    pane = placed("60603", (0, 8, -15))
    assert not review.review([frame, replace(pane, position=(0, 10, 0))]).joints
    assert review.review([frame, pane]).joints == {(0, 1)}
    report = bench.checker.check(Build([frame, pane]))
    assert report.ok and report.plan.order == (0, 1)


def test_repair_seats_rotate_axes_and_translate_only_positions():
    from unittest.mock import Mock
    from pip_agent.connectors import ConnectorLibrary
    from pip_agent.ldraw import Port

    library = Mock()
    library.ports.return_value = [Port("pin_hole", (0, 110, 10), (0, 0, -1))]
    connectors = ConnectorLibrary(library)
    shock = placed("76537", (20, -10, 140), X_ONTO_Z)
    assert "part-local LDU" in connectors.seat_description(shock.part)
    mounted = connectors.seat_description(shock.part, placement=shock)
    assert "model LDU" in mounted
    assert "at (10.0, 100.0, 140.0), axis (1.0, 0.0, 0.0)" in mounted


@real_parts
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_double_door_occupies_opposite_hinges(bench, review, rotation):
    from pip_agent.kit import Kit, KitError

    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    frame = kit.place("42205", 15, 2, 0, 3, rot=rotation)
    left = kit.inset("80683", 70, frame)
    right = kit.inset("80683", 308, frame)
    parts = kit.build.placements
    assert review.review(parts).joints == {(frame, left), (frame, right)}
    local = np.reshape(parts[frame].matrix, (3, 3)).T
    for index, sign in ((left, -1), (right, 1)):
        assert np.allclose(local @ np.subtract(parts[index].position, parts[frame].position), (sign * 52, 0, 5))
        assert np.allclose(local @ np.reshape(parts[index].matrix, (3, 3))[:, 0], (-sign, 0, 0))
    from pip_agent.app import Workbench
    pip = Workbench.open({"assembly_rules": True, "pip_recovery": True, "open_palette": True})
    assert pip.checker.check(kit.build).ok
    with pytest.raises(KitError, match="occupied"):
        kit.inset("80683", 70, frame)
    wrong = replace(parts[right], matrix=parts[left].matrix)
    assert not review.review([parts[frame], wrong]).joints
    assert not review.review([parts[frame], replace(parts[left], position=parts[frame].position)]).joints


@real_parts
def test_horizontal_double_door_supports_two_open_panels(bench, review):
    from pip_agent.app import Workbench
    from pip_agent.kit import Kit, KitError

    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    kit.place("22885", 19, 1, 0, 0, rot=180)
    frame = kit.place_ldu("42205", 15, (40, -30, 164), (-1, 0, 0, 0, 0, -1, 0, -1, 0))
    leaves = [kit.inset("80683", 308, frame, opened=True) for _ in range(2)]
    assert review.review(kit.build.placements).joints == {(frame, leaf) for leaf in leaves}
    assert {kit.build.placements[leaf].position for leaf in leaves} == {(-12, -35, 164), (92, -35, 164)}
    pip = Workbench.open({"assembly_rules": True, "pip_recovery": True, "open_palette": True})
    assert pip.checker.check(kit.build).ok
    with pytest.raises(KitError, match="opened"):
        kit.inset("60601", 15, frame, opened=True)
