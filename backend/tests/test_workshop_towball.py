"""Water's Edge steps 72 and 77, mounted on a small support plate."""

from dataclasses import replace

import numpy as np
import pytest
from pip_premium_chatgpt.engine import ldraw, mechanical, physical, stock_choices
from pip_premium_chatgpt.engine.assembly import Planner, remap
from pip_premium_chatgpt.engine.contact import contact

from scripts import check_mechanical_fits as fits

pytestmark = pytest.mark.skipif(
    not (ldraw.LIB / "parts/2736.dat").is_file(), reason="Needs LDraw"
)


def hip():
    base = ldraw.Instance("3022", 0, np.array([0, 8, 0]), np.eye(3))
    return [base, *stock_choices.mount("2736", np.array([-10, 8, -10]), 73, "B", "hip")]


def test_ball_seating_and_replay():
    model = hip()
    _base, bracket, socket, ball = model
    assert np.array_equal(socket.xyz, [0, -10, -12])
    assert np.array_equal(ball.xyz, [0, -42, -8])
    assert np.array_equal(
        ball.xyz - 12 * ball.matrix[:, 0], socket.xyz + socket.matrix @ [0, 4, -20]
    )
    assert not contact(socket, bracket, (0, 0, -1))
    assert not contact(ball, socket)
    assert fits.engaged("14704", mechanical.BRACKET_SOCKET)
    assert fits.engaged("2736", mechanical.AXLE_BALL)
    model.reverse()
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"] and report["assembly"]["replay_verified"]
    assert report["mechanical_connections"] == {"stud_socket": 1, "ball": 1}
    ops = remap(order.operations, {old: new for new, old in enumerate(order)})
    assert physical.analyze([model[i] for i in order], replay=ops)[0]["exportable"]


def test_towball_rejects_unseated_and_double_occupancy():
    base, bracket, socket, ball = hip()
    for bad in [
        [base, bracket, socket, replace(ball, xyz=ball.xyz + [1, 0, 0])],
        [base, bracket, socket, replace(ball, matrix=np.eye(3))],
        [base, socket, ball],
        [base, bracket, socket, ball, ball],
        [base, bracket, socket, ball, replace(base, xyz=ball.xyz)],
    ]:
        assert not physical.analyze(bad, planning=False)[0]["valid"]


def test_axle_cannot_pass_through_overhead_plate():
    model = hip()
    model.append(replace(model[0], xyz=np.array([0, -85, -8])))
    planner = Planner(
        model,
        [set(), set(), {3}, {2}, set()],
        {(2, 3)},
        {},
        {},
        {},
        range(5),
        pulls={(2, 3): (0, -1, 0)},
    )
    assert planner.blocker(3, set(range(5)), (0, -1, 0)) == 4


def tilted_hip(degrees=11):
    base, bracket, socket, ball = hip()
    angle = np.radians(degrees)
    c, s = np.cos(angle), np.sin(angle)
    turn = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    frame = turn @ ball.matrix
    center = socket.xyz + socket.matrix @ [0, 4, -20]
    return [base, bracket, socket, replace(ball, matrix=frame, xyz=center + 12 * frame[:, 0])]


@pytest.mark.parametrize("degrees", [11, 15, -15])
def test_tilted_axle_seats_and_replays_in_reverse_input_order(degrees):
    model = tilted_hip(degrees)[::-1]
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"], report["errors"]
    assert report["mechanical_connections"] == {"stud_socket": 1, "ball": 1}
    ops = remap(order.operations, {old: new for new, old in enumerate(order)})
    assert physical.analyze([model[i] for i in order], replay=ops)[0]["exportable"]


@pytest.mark.parametrize("degrees", [11, 15, -15])
def test_tilted_axle_requires_clocking_depth_and_unique_supported_socket(degrees):
    base, bracket, socket, ball = tilted_hip(degrees)
    for invalid in (
        [base, bracket, socket, tilted_hip(degrees + 1)[-1]],
        [base, bracket, socket, replace(ball, xyz=ball.xyz + [0, 0.1, 0])],
        [base, bracket, socket, ball, hip()[-1]],
        [base, socket, ball],
        [base, bracket, socket, ball, replace(base, xyz=np.array([0, -51, -10]))],
    ):
        assert not physical.analyze(invalid, planning=False)[0]["valid"]


@pytest.mark.parametrize(
    "entry",
    [mechanical.TILTED_AXLE_BALL, mechanical.SEATED_AXLE_BALL, mechanical.REVERSED_AXLE_BALL],
)
def test_tilted_shaft_and_collar_clear_socket(entry):
    # Rotating the faceted sphere against a matching shell creates false
    # intersections. Use its seated orientation and rotate only the rigid stem.
    assert mechanical.signature("2736", entry) == entry["signature"]
    faces = ldraw.geometry("2736").faces
    radius = np.linalg.norm(faces + [12, 0, 0], axis=2)
    sphere = np.all(abs(radius - 8) < 0.005, axis=1)
    assert sphere.sum() == 128
    mesh = faces @ np.reshape(entry["rotation"], (3, 3)).T + entry["offset"]
    neutral = mechanical.AXLE_BALL
    mesh[sphere] = faces[sphere] @ np.reshape(neutral["rotation"], (3, 3)).T + neutral["offset"]
    mesh = np.ascontiguousarray(mesh, dtype=float)
    host = np.ascontiguousarray(ldraw.geometry("14704").faces, dtype=float)
    assert not fits.contact._checker()(
        mesh.ctypes.data, len(mesh), host.ctypes.data, len(host), 0, 0, None
    )
    assert fits.engaged("2736", entry)
