"""Small independent fixtures for Studio masonry and accessory connections."""

from dataclasses import replace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import (
    contact,
    import_review,
    ldraw,
    mechanical,
    physical,
)
from scripts.backfill_workshop_profiles import fixture

pytestmark = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
FRONT = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])


def brick(number, x, y, z, rotation=ldraw.IDENTITY, color=71):
    return ldraw.Instance(number, color, np.array([x, y, z]), rotation)


def replay(model):
    report = physical.analyze(model)[0]
    assert report["exportable"], report["errors"]
    assert report["assembly"]["replay_verified"]


def test_inverted_slope_exposes_both_studs_at_one_height():
    assert import_review.catalog_id("3665") == "3665a"
    assert import_review.catalog_id("44302") == "44302a"
    assert import_review.catalog_id("3684") == "3684"
    base = brick("3031", 10, 32, -10)
    stand = brick("3024", 0, 24, 0)
    slope = brick("3665a", 0, 0, 0)
    replay([base, stand, slope, brick("3024", 0, -8, -20)])
    assert not physical.analyze([base, stand, slope, brick("3024", 0, -4, -20)])[0][
        "valid"
    ]


def test_chain_requires_both_endpoints():
    model = [
        brick("87087", 0, 0, 0),
        brick("87087", 0, -320, 0),
        brick("30104", 0, 10, -18, FRONT, 0),
    ]
    replay([brick("3031", 10, 24, -10)] + model)
    errors = physical.analyze(model[1:])[0]["errors"]
    assert any(e[0] == "missing_chain_anchor" for e in errors)


def test_flag_on_side_clip_uses_measured_bar_pull():
    post = brick("87087", 0, 0, 0)
    clip = brick("15712", 0, 10, -18, FRONT, 0)
    pole = mechanical.place(clip, "30374", 0)
    flag = mechanical.place(pole, "80326", 1)
    replay(
        [brick("3005", 0, 24, 0), brick("3031", 10, 48, -10), post, clip, pole, flag]
    )
    assert not physical.analyze([post, clip, replace(pole, xyz=pole.xyz + [0, 1, 0])])[
        0
    ]["valid"]


def test_rock_ledge_requires_a_real_seat_and_clear_ray():
    rock = brick("23996", 0, 0, 0, color=72)
    grass = brick(
        "15279", 60, 72, -20, np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]]), 330
    )
    assert not contact.contact(grass, rock, (0, -1, 0))
    assert contact.contact(grass, rock, (0, 1, 0)) == 2
    replay(fixture("23996") + [grass])
    assert not physical.analyze([rock, replace(grass, xyz=grass.xyz + [1, 0, 0])])[0][
        "valid"
    ]


def test_round_wall_seats_on_quarter_plate():
    plate = brick("30565", 40, 0, -40)
    wall = brick("48092", 0, -24, 0)
    replay([replace(p, xyz=p.xyz + plate.xyz) for p in fixture("30565")] + [wall])
    assert any(
        e[0] == "collision"
        for e in physical.analyze([plate, replace(wall, xyz=wall.xyz + [0, 2, 0])])[0][
            "errors"
        ]
    )


def test_rounded_frame_nests_under_arch():
    host = brick("3024", -10, 0, 0)
    frame = mechanical.place(host, "30044", 70)
    arch = brick("3659", 0, -72, 0)
    model = [brick("3710", 0, 8, 0), host, frame, mechanical.place(frame, "30046", 0)]
    for x in (-30, 30):
        model.extend(
            [brick("3024", x, 0, 0), brick("3005", x, -24, 0), brick("3005", x, -48, 0)]
        )
    replay(model + [arch])
    errors = physical.analyze(model + [replace(arch, xyz=arch.xyz + [0, 4, 0])])[0][
        "errors"
    ]
    assert any(e[:3] == ["collision", 2, len(model)] for e in errors)


@pytest.mark.parametrize(
    "host, x, y", [("35480", -10, 4), ("35480", 10, 4), ("3942c", 0, 32)]
)
def test_vertical_flagpole_depth_and_occupancy(host, x, y):
    base = brick("3031", 0, 8, 0)
    if host == "3942c":
        seat = brick("3024", -10, 48, -10)
        model = [brick("3031", 0, 56, 0), seat, mechanical.place(seat, host, 0)]
    else:
        model = [base, brick(host, 0, 0, 10)]
    pole = brick("30374", x, y, 10 if host == "35480" else 0, np.diag([1, -1, -1]), 0)
    flag = mechanical.place(pole, "80326", 1)
    replay([*model, pole, flag])
    shifted = replace(pole, xyz=pole.xyz + [0, 1, 0])
    assert not physical.analyze(
        [*model, shifted, mechanical.place(shifted, "80326", 1)]
    )[0]["valid"]
    errors = physical.analyze([*model, pole, pole])[0]["errors"]
    assert any(e[0] == "occupied_connector" for e in errors)


def test_raised_arch_requires_two_seats_or_its_registered_host():
    piers = [brick("3003", x, 72, 10) for x in (-120, 120)]
    span = brick("18838", 0, 0, 0)
    cap = brick("3005", 110, 24, 0)
    replay([*piers, span, cap])
    errors = physical.analyze([piers[1], span, cap])[0]["errors"]
    assert any(e[0] == "unseated_stud_socket" for e in errors)
    assert not physical.analyze([*piers, span, replace(cap, xyz=cap.xyz + [0, 2, 0])])[
        0
    ]["valid"]


@pytest.mark.parametrize("part, height", [("76768", 96), ("13965", 72)])
def test_stepped_cap_needs_matching_recessed_stud(part, height):
    base = brick("41539", 10, height, 30)
    pillar = brick("3024", 0, height - 8, 0)
    arch = brick(part, 0, -8, 0)
    cap = brick("3005", 0, height - 80, 0)
    replay([base, pillar, arch, cap])
    assert not physical.analyze(
        [base, pillar, arch, replace(cap, xyz=cap.xyz + [1, 0, 0])]
    )[0]["valid"]


def test_three_aligned_eyes_hold_a_horizontal_pivot():
    from pip_premium_chatgpt.engine import export

    eyes = [brick("4081b", x, 0, 0) for x in (-20, 0, 20)]
    pin = brick("87994", -30, 2, -20, np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]]))
    model = [brick("3622", 0, 8, 0), *eyes, pin]
    replay(model)
    assert "4081b" in export.placement_labels(model)[-1]
    assert not mechanical.sleeve_pins([*eyes[:2], pin])
    for shift in ([1, 0, 0], [0, 1, 0]):
        assert not physical.analyze([*model[:-1], replace(pin, xyz=pin.xyz + shift)])[
            0
        ]["valid"]


def test_rock_on_table_needs_no_added_baseplate():
    rock = brick("23996", 0, 0, 0, color=72)
    grass = brick(
        "15279", 60, 72, -20, np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]]), 330
    )
    replay([rock, grass])
    errors = physical.analyze([rock, grass, brick("3001", 300, 200, 0)])[0]["errors"]
    assert any(e[0] == "missing_backfill_support" for e in errors)


def test_beam_seats_on_pinned_joiner():
    support = brick("6541", 10, 0, 10, np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]]))
    pin = mechanical.place(support, "3673", 71)
    lever = mechanical.place(pin, "32529", 71)
    beam = brick("3023b", -10, -24, 10, support.matrix)
    model = [brick("3031", 0, 24, 0), support, pin, lever]
    replay([*model, beam])
    assert not physical.analyze([*model, replace(beam, xyz=beam.xyz + [1, 0, 0])])[0][
        "valid"
    ]


def test_suspended_panel_requires_both_facing_open_studs():
    from pip_premium_chatgpt.engine import export, hollow_studs

    turn = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]])
    base = brick("3031", 0, 72, 10)
    piers = [brick("3005", x, y, 0) for x in (-30, 30) for y in (24, 48)]
    left = brick("87087", -30, 0, 0, turn)
    right = brick("87087", 30, 0, 0, turn.T)
    pitch = hollow_studs.SHUTTER
    origin = np.array([0, 10, 0]) - pitch @ [0, 2, -20]
    handle = brick("2540", *origin, pitch, 70)
    tiles = [
        brick("3069b", *(origin + pitch @ [x, -8, 10]), pitch @ turn, 70)
        for x in (-10, 10)
    ]
    model = [base, left, right, handle, *tiles, *piers]
    replay(model)
    assert "22.5" in export.placement_labels(model)[3]
    for other in (
        None,
        replace(right, matrix=turn),
        replace(right, xyz=right.xyz + [0, 1, 0]),
    ):
        wrong = [base, left, handle, *tiles, *piers]
        if other is not None:
            wrong.append(other)
        assert not physical.analyze(wrong)[0]["valid"]


@pytest.mark.parametrize("number", ["60621", "60623"])
def test_door_requires_both_pins_in_one_frame(number):
    frame = brick("60596", 0, 0, 0, color=70)
    base = brick("3031", 0, 144, 10)
    leaf = brick(number, -32, 0, 5, color=0)
    replay([base, frame, leaf])
    assert not physical.analyze([base, frame, replace(leaf, xyz=leaf.xyz + [1, 0, 0])])[
        0
    ]["valid"]


def test_octagonal_cone_on_four_studs_with_short_flagpole():
    base = brick("3031", 0, 40, 0)
    cone = brick("6039", 0, 0, 0, color=0)
    pole = brick("87994", 0, 5, 0, np.diag([1, -1, -1]), 0)
    flag = mechanical.place(pole, "80326", 1)
    replay([base, cone, pole, flag])
    assert not physical.analyze(
        [base, cone, replace(pole, xyz=pole.xyz + [0, 1, 0]), flag]
    )[0]["valid"]


def test_diagonal_frame_requires_center_stud():
    base = brick("3031", 10, 8, 10)
    seat = brick("3024", 0, 0, 0)
    c = 2**-0.5
    frame = brick("30044", 0, -64, 0, np.array([[c, 0, -c], [0, 1, 0], [c, 0, c]]), 70)
    pane = mechanical.place(frame, "30046", 0)
    replay([base, seat, frame, pane])
    assert not physical.analyze(
        [base, replace(seat, xyz=seat.xyz + [20, 0, 0]), frame, pane]
    )[0]["valid"]


def test_open_stairs_keep_tread_and_foot_checks():
    floor = brick("41539", 0, 144, 0)
    stairs = brick("30134", 0, 0, 0, color=70)
    replay([floor, stairs])
    assert not physical.analyze([floor, replace(stairs, xyz=stairs.xyz + [0, 1, 0])])[
        0
    ]["valid"]


def test_hinged_wedge_on_recessed_seats():
    from pip_premium_chatgpt.engine import parts

    base = brick("3031", 0, 32, 10)
    seat = brick("3023b", 0, 24, 0)
    hinge = brick("3937", 0, 0, 0, parts.rotation("F"), 0)
    lid = parts.pivot_lid(hinge, -70)
    wedge = replace(lid, part="48933", xyz=lid.xyz - 8 * lid.matrix[:, 1])
    model = [base, seat, hinge, lid]
    replay([*model, wedge])
    assert not physical.analyze([*model, replace(wedge, xyz=wedge.xyz + [1, 0, 0])])[0][
        "valid"
    ]


@pytest.mark.parametrize("side", [-1, 1])
def test_castle_leaf_snaps_to_shutter_holder(side):
    floor = brick("41539", 0, 96, 10)
    piers = [brick("3005", -10, y, 0) for y in (48, 72)]
    holder = brick("3581", -10, 0, 0)
    turn = np.array([[0, 0, side], [0, 1, 0], [-side, 0, 0]])
    leaf = brick("6105", -10, 0, -12, turn, 70)
    model = [floor, *piers, holder]
    replay([*model, leaf])
    assert not physical.analyze([*model, replace(leaf, xyz=leaf.xyz + [0, 0, 1])])[0][
        "valid"
    ]


def test_diagonal_roof_clip_and_spacer():
    from pip_premium_chatgpt.engine import handle_clip, parts

    c = 2**-0.5
    heading = np.array([[c, 0, -c], [0, 1, 0], [c, 0, c]])
    bar = brick("26047", 0, -8, 0, heading, 0)
    tilt = heading @ parts.tilt_rotation(70)
    axis = bar.xyz + heading @ handle_clip.BAR
    clip = brick("61252", *(axis - tilt @ [0, 2, -20]), tilt, 0)
    spacer = brick("3024", *(clip.xyz - tilt @ [0, 8, 0]), tilt, 0)
    panel = brick("61678", *(clip.xyz + tilt @ [0, -24, 10]), tilt @ np.diag([-1, 1, -1]), 0)
    roof = [brick("3031", 10, 32, -10), brick("3005", 0, 8, 0), brick("3024", 0, 0, 0), bar, clip, spacer, panel]
    replay(roof)
    shifted = replace(clip, xyz=clip.xyz + [1, 0, 0])
    assert not handle_clip.seated_bar_clear(shifted, bar)
    with pytest.raises(ValueError, match="Invalid rotation"):
        physical.analyze([*roof[:4], shifted, spacer, panel])


@pytest.mark.parametrize("number", ["3069b", "63864"])
def test_diagonal_masonry_centered_on_single_stud(number):

    c = 2**-0.5
    heading = np.array([[c, 0, -c], [0, 1, 0], [c, 0, c]])
    wall = brick("87087", 0, -24, 0, heading)
    tile = brick(number, *(wall.xyz + heading @ [0, 10, -18]), heading @ FRONT)
    base = [brick("3031", 10, 8, -10), brick("3024", 0, 0, 0)]
    replay([*base, wall, tile])
    floating = replace(wall, xyz=wall.xyz - [0, 8, 0])
    assert not physical.analyze([*base, floating])[0]["valid"]


def test_interlocking_rock_panels_require_clear_surfaces():
    quarter = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
    left = brick("23996", 0, 0, 0, quarter, 72)
    right = brick("23996", -40, 0, -200, quarter @ quarter, 72)
    tie = brick("4477", -20, -8, -90, quarter)
    replay([left, right, tie])
    overlap = replace(right, xyz=right.xyz + [20, 0, 0])
    assert contact.contact(left, overlap) == 2
    assert not physical.analyze([left, overlap, tie])[0]["valid"]


def test_double_curve_center_post_requires_an_open_side_stud():
    c = 2**-0.5
    heading = np.array([[c, 0, -c], [0, 1, 0], [c, 0, c]])
    side = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]])
    base = [brick("3031", 10, 8, -10), brick("3024", 0, 0, 0)]
    host = brick("87087", 0, -24, 0, heading)
    curve = brick("93273", *(host.xyz + heading @ [0, 10, -2]), heading @ FRONT @ side)
    replay([*base, host, curve])
    for delta in ([1, 0, 0], [0, 1, 0]):
        with pytest.raises(ValueError, match="Invalid rotation"):
            physical.analyze([*base, host, replace(curve, xyz=curve.xyz + delta)])


@pytest.mark.parametrize("part", ["29119", "29120"])
def test_side_wedge_assembles_with_its_host(part):
    side = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]])
    host = brick("87087", 0, -24, 0)
    wing = brick(part, 10, -14, -2, FRONT @ side)
    model = [brick("3031", 10, 0, -10), host, wing]
    replay(model)
    assert not physical.analyze([*model[:-1], replace(wing, xyz=wing.xyz + [1, 0, 0])])[0]["valid"]


def test_lantern_requires_centered_handle_and_insert():
    base = brick("3031", 10, 24, -10)
    wall = brick("87087", 0, 0, 0)
    arm = np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]])
    clip = brick("48729b", 0, 10, -36, arm)
    shell = brick("37776", 0, 10, -36, color=0)
    insert = brick("3062b", 0, 32, -36, color=57)
    model = [replace(base, xyz=base.xyz + [0, 48, 0]), brick("3005", 0, 48, 0),
             brick("3005", 0, 24, 0), wall, clip, shell, insert]
    replay(model)
    for i in [-1, -2, -3]:
        bad = model.copy()
        bad[i] = replace(bad[i], xyz=bad[i].xyz + [1, 0, 0])
        assert not physical.analyze(bad)[0]["valid"]


def test_wide_sill_centers_on_open_stud():
    c = 2**-0.5
    heading = np.array([[c, 0, -c], [0, 1, 0], [c, 0, c]])
    base = [brick("3031", 10, 8, -10), brick("3024", 0, 0, 0)]
    post = brick("4733", 0, -24, 0, heading)
    beam = brick("52107", 0, -48, 0, heading)
    sill = brick("85984", 0, -48, 0, heading)
    replay([*base, post, beam, sill])
    assert not physical.analyze([*base, replace(post, part="87087"), beam, sill])[0]["valid"]


def test_adjacent_slope_and_tiles_install_with_their_corner_post():
    base = brick("3031", 10, 48, -10)
    post = brick("gds-90140", 0, 0, 0, color=378)
    slope = brick("85984", 0, 22, -10, np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]]))
    side = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]])
    trim = [brick("3070b", 18, y, 0, side @ FRONT) for y in (12, 32)]
    replay([base, post, slope, *trim])
    shifted = replace(trim[1], xyz=trim[1].xyz + [0, 1, 0])
    assert not physical.analyze([base, post, slope, trim[0], shifted])[0]["valid"]
