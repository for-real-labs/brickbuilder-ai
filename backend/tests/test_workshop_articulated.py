"""Regression checks for compound, multi-axis connections."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from pip_premium_chatgpt.engine import articulated, contact, engagement, ldraw, physical
from pip_premium_chatgpt.engine.export import placement_labels

pytestmark = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)


@pytest.fixture
def model():
    return ldraw.load(Path(__file__).parent / "fixtures/waters-edge-r22.ldr")


def test_compound_plan(model):
    report, groups, order, _ = physical.analyze(model)
    assert report["exportable"] and not report["weak_links"] and not report["errors"]
    assert len(groups) == 1 and len(order) == 516
    assert report["assembly"]["verified_connections"] == 515
    assert report["assembly"]["replay_verified"]
    assert report["surfaces"]["mechanical_fits"] == 77
    assert report["stud_contacts"] == 562
    assert len(
        {row["signature"] for row in articulated.compound(model).values()}
    ) == sum(map(len, articulated.fixtures().values()))
    assert any("ball with 14704" in cue for cue in placement_labels(model))


def test_match_depends_on_relative_frames_and_mesh(model, monkeypatch):
    joints = articulated.compound(model)
    (i, j), fit = next((key, r) for key, r in joints.items() if r["kind"] == "ball")
    a, b = model[i], model[j]
    r = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
    pair = [replace(p, xyz=r @ p.xyz + 100, matrix=r @ p.matrix) for p in (b, a)]
    assert dict(articulated.matches(pair)) == {(1, 0): fit}
    assert not dict(articulated.matches([a, replace(b, xyz=b.xyz + 0.01)]))
    assert not dict(articulated.matches([a, replace(b, matrix=b.matrix @ r)]))
    monkeypatch.setitem(fit, "signature", "changed")
    with pytest.raises(ValueError, match="Changed connector"):
        list(articulated.matches([a, b]))


def test_unrelated_crossings_and_bad_fits_fail(model):
    a = model[0]
    for extra, code in [
        (a, "duplicate_placement"),
        (replace(a, xyz=a.xyz + 1000), "disconnected"),
        (replace(a, color=-1), "unverified_color"),
    ]:
        report = physical.analyze([*model, extra], planning=False)[0]
        assert not report["valid"] and code in {e[0] for e in report["errors"]}
    with pytest.raises(ValueError, match="Invalid rotation"):
        physical.analyze([*model, replace(a, matrix=-a.matrix)])
    assert not engagement.captures(
        a, replace(a, xyz=a.xyz + 1000), np.array([0.0, 1.0, 0.0])
    )


def test_flex_is_limited_to_its_receiver(model):
    (i, j), fit = next(
        (key, r)
        for key, r in articulated.compound(model).items()
        if r["kind"] == "ball"
    )
    a, b = model[i], model[j]
    child = replace(
        b, xyz=np.array(fit["offset"]), matrix=np.reshape(fit["rotation"], (3, 3))
    )
    assert contact.joint_crossing(a, child, ((0, 4, -20), (0, 0, 1), (8, 8.1, 0))) == 1
    assert contact.joint_crossing(a, child, ((0, 4, 0), (0, 0, 1), (8, 8.1, 0))) == 2


def brick(number, xyz, rotation=None):
    return ldraw.Instance(
        number, 4, np.array(xyz, dtype=float), np.eye(3) if rotation is None else rotation
    )


@pytest.mark.parametrize("quarter", [0, 1])
def test_technic_brick_can_be_structural(quarter):
    rotation = np.linalg.matrix_power(np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]]), quarter)
    model = [brick("3023b", [0, 0, 0], rotation), brick("3700", [0, -24, 0], rotation)]
    report = physical.analyze(model)[0]
    assert report["exportable"] and report["wheel_sets"] == 0
    wheel = brick("18977", [0, 0, 140])
    broken = physical.analyze([*model, wheel], planning=False)[0]
    assert "incomplete_wheel" in {error[0] for error in broken["errors"]}


def test_inverted_bracket_clearance_and_lip():
    model = [
        brick("3023b", [0, 0, 0]),
        brick("36840", [-10, -8, 0]),
        brick("36840", [10, -8, 0]),
        brick("3004", [0, -32, 0]),
    ]
    assert physical.analyze(model)[0]["exportable"]
    # Shift the brick into the upright lip without entering the foot.
    model[-1].xyz[2] -= 4
    errors = physical.analyze(model, planning=False)[0]["errors"]
    assert any(reason == "collision" for reason, *_ in errors)


@pytest.mark.parametrize("number,angle", [("47455", 1), ("47455", -1), ("15456", 190), ("14419", 105)])
def test_signed_pin_and_socket_replay(number, angle, tmp_path):
    from pip_premium_chatgpt.engine import audit, build, export

    base = [brick("3031", [0, 8, -30]), brick("3023b", [0, 0, 0])]
    if number == "47455":
        host = brick("3700", [0, -24, 0])
        r = np.array([[0, angle, 0], [0, 0, angle], [1, 0, 0]])
        leaf = brick(number, [0, -14, -30], r)
    else:
        host = brick("14704", [0, -8, 0])
        c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
        r = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        ball = [0, 4, -40] if number == "15456" else [-30, 4, 0]
        leaf = brick(number, np.array([0, -4, -20]) - r @ ball, r)
    model = [*base, host, leaf]
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"] and report["surfaces"]["mechanical_fits"] == 1
    draft = build.Draft(model, report, order, [], report, model)
    export.export(draft, tmp_path, size=160)
    audit.verify(tmp_path)
    assert not articulated.compound([host, replace(leaf, xyz=leaf.xyz + 0.01)])
    if number == "47455":
        # A plate under the pin obstructs its collar.
        blocked = [brick("3031", [0, 0, -30]), host, leaf]
        errors = physical.analyze(blocked, planning=False)[0]["errors"]
        assert any(reason == "surface_collision" for reason, *_ in errors)


def test_connector_fixtures_require_capture_and_exact_alignment():
    for host, rows in articulated._index("connector_fits.json").items():
        for row in rows:
            a = brick(host, [0, 0, 0])
            b = brick(row["part"], row["offset"], np.reshape(row["rotation"], (3, 3)))
            assert articulated.compound([b, a]) == {(1, 0): row}
            assert not articulated.compound([a, replace(b, xyz=b.xyz + 0.1)])
            assert not articulated.compound([a, b, brick("3937", [60, 0, 0])])
            assert not engagement.verify(
                host, b.part, row["kind"], tuple(b.xyz + 100), tuple(b.matrix.flat), tuple(row["pull"])
            )


@pytest.mark.parametrize("plate", ["3022", "15456"])
def test_center_tube_on_jumper(plate):
    base = brick("18674", [0, 0, 0])
    cap = brick(plate, [0, -8, 0])
    errors = []
    adj, _ = articulated.connect([base, cap], {}, lambda *e: errors.append(e))
    assert not errors and adj[0][1] == 1
    cap.xyz[0] += 1
    adj, _ = articulated.connect([base, cap], {}, lambda *e: errors.append(e))
    assert not adj[0]


def test_fractional_ground_needs_a_flat_sole():
    foot = brick("3022", [0.5, 0, 0])
    errors = []
    issue = lambda *args: errors.append(args)
    assert articulated.ground_contacts([foot], {0}, 8, issue)
    assert not errors
    articulated.ground_contacts([foot], {0}, 7.9, issue)
    assert ("ground_interference", 0) in errors
    c = np.sqrt(0.5)
    foot.matrix = np.array([[c, -c, 0], [c, c, 0], [0, 0, 1]])
    errors.clear()
    assert not articulated.ground_contacts([foot], {0}, 28 * c, issue)
    assert errors == [("unsupported_ground_pose", 0)]


@pytest.mark.parametrize("side", [-1, 1])
def test_side_pin_must_clear_the_support(side):
    arm = brick("53989", [0, 0, 0])
    horn = brick("53451", [23, 17.5, 7 * side], np.diag([-side, -1, side]))
    assert contact.contact(arm, horn) != 2
    assert articulated.compound([arm, horn])[0, 1]["pull"] == [0, 0, side]
    horn.xyz[1] -= 0.5
    assert contact.contact(arm, horn) == 2
    assert not articulated.compound([arm, horn])


def test_bar_socket_requires_an_open_bore():
    handle = brick("2540", [0, 0, 0])
    rim = brick("gds-90293", [16, 2, -20], np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]]))
    assert articulated.compound([handle, rim])[0, 1]["kind"] == "bar"
    closed = replace(rim, part="4073")
    assert contact.contact(handle, closed) == 2
    assert not articulated.compound([handle, closed])


def test_center_bore_accepts_opposed_pins_without_moving_outer_sockets():
    host = brick("48172", [0, 0, 0])
    front = brick("43093", [0, 10, -20], np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]]))
    back = brick("61332", [0, 10, 20], np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]]))
    joints = articulated.compound([host, front, back])
    assert set(joints) == {(0, 1), (0, 2)}
    assert joints[0, 1]["pull"] == [0, 0, -1]
    assert joints[0, 2]["pull"] == [0, 0, 1]
    assert contact.contact(front, back) != 2
    assert not articulated.compound([host, replace(back, xyz=back.xyz + [1, 0, 0])])


def test_compound_turntable_requires_one_aligned_pair():
    from pip_premium_chatgpt.engine.seated_figure import rotation

    frame = rotation(25, 0)
    base = ldraw.Instance("3680", 0, np.zeros(3), frame)
    top = ldraw.Instance("3679", 71, base.xyz, frame @ rotation(19, 1))
    assert dict(articulated.turntables([top, base]))[1, 0]["kind"] == "turntable"
    for invalid in (
        [base],
        [top],
        [base, top, top],
        [base, replace(top, xyz=np.ones(3))],
        [base, replace(top, matrix=frame @ rotation(1, 0))],
    ):
        with pytest.raises(ValueError, match="turntable"):
            dict(articulated.turntables(invalid))


def test_stacked_opposing_ball_plates_replay():
    model = [
        brick("22890", [0, 0, -4], np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=float)),
        brick("22890", [0, 0, 4], np.array([[-1, 0, 0], [0, 0, 1], [0, 1, 0]], dtype=float)),
        brick("14418", [34, 30, 0], np.array([[0, -1, 0], [-1, 0, 0], [0, 0, -1]], dtype=float)),
        brick("14418", [-34, 30, 8], np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]], dtype=float)),
    ]
    model = [replace(p, color=0 if p.part == "22890" else 71) for p in model]
    report = physical.analyze(model)[0]
    assert report["exportable"] and report["assembly"]["replay_verified"]
    assert report["ball_joints"] == 2
    # Moving the second socket into the first plane misses its ball by one plate.
    model[-1].xyz[2] = 0
    assert not physical.analyze(model, planning=False)[0]["valid"]


def test_bar_must_reach_inside_hollow_stud():
    head = brick("4733", [0, 0, 0])
    bar = brick("22484", [0, 22, 0], np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=float))
    assert articulated.compound([head, bar])[0, 1]["kind"] == "bar"
    for depth in (24, 19):
        bar.xyz[1] = depth
        assert not articulated.compound([head, bar])


def test_socket_on_ball_bar_only_selects_compound_path_with_second_seat():
    socket = brick("14704", [0, 0, 0])
    bar = brick("22484", [0, 4, -30], np.diag([-1.0, 1.0, -1.0]))
    head = brick("4733", [0, 4, -52], np.array([[-1.0, 0, 0], [0, 0, 1], [0, 1, 0]]))
    assert not articulated.compound([socket, bar])
    assert set(articulated.compound([socket, bar, head])) == {(0, 1), (2, 1)}
