"""Water's Edge steps 38–40. Check the whole stack, including the stud beneath."""

from dataclasses import replace

import numpy as np
import pytest
from pip_premium_chatgpt.engine import hollow_studs, ldraw, parts, physical
from pip_premium_chatgpt.engine.assembly import remap

pytestmark = pytest.mark.skipif(
    not (ldraw.LIB / "parts/93551.dat").is_file(), reason="Needs LDraw"
)


def pond(facing="B"):
    frame = parts.rotation(facing)
    plate = ldraw.Instance("35480", 43, np.zeros(3), frame)
    base = ldraw.Instance("3022", 0, frame @ [0, 8, 10], frame)
    return base, plate


@pytest.mark.parametrize("facing", "BFLR")
@pytest.mark.parametrize("reed", [True, False])
def test_independent_hollow_studs_replay(facing, reed):
    base, plate = pond(facing)
    if reed:
        a = hollow_studs.place(plate, "87994", 10)
        b = hollow_studs.place(a, "37762", 84)
    else:
        a = hollow_studs.place(plate, "93551", 10)
        b = hollow_studs.place(plate, "93552", 19)
    model = [b, a, plate, base]
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"], report["errors"]
    assert report["mechanical_connections"]["hollow_stud"] == (1 if reed else 2)
    ops = remap(order.operations, {old: new for new, old in enumerate(order)})
    assert physical.analyze([model[i] for i in order], replay=ops)[0]["exportable"]


def test_inserts_require_depth_clocking_and_exclusive_seats():
    base, plate = pond()
    pad = hollow_studs.place(plate, "93551", 10)
    stem = hollow_studs.place(plate, "87994", 10)
    candle = hollow_studs.place(stem, "37762", 84)
    for extra in [
        [replace(pad, xyz=pad.xyz + [0, 1, 0])],
        [replace(pad, matrix=parts.rotation("F"))],
        [pad, stem],
        [candle],
        [stem, replace(candle, xyz=candle.xyz + [0, 1, 0])],
        [pad, replace(base, xyz=np.array([0, -8, 10]))],
    ]:
        assert not physical.analyze([base, plate, *extra], planning=False)[0]["valid"]


@pytest.mark.parametrize("facing", "BFLR")
def test_turned_palette_replays_but_cannot_share_space_with_brush(facing):
    base, plate = pond(facing)
    pad = hollow_studs.place(plate, "93551", 10)
    turned = replace(pad, matrix=parts.rotation("L") @ pad.matrix)
    model = [turned, plate, base]
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"], report["errors"]
    ops = remap(order.operations, {old: new for new, old in enumerate(order)})
    assert physical.analyze([model[i] for i in order], replay=ops)[0]["exportable"]
    brush = hollow_studs.place(plate, "93552", 19)
    assert not physical.analyze([*model, brush], planning=False)[0]["valid"]


@pytest.mark.parametrize("facing", "BFLR")
def test_straight_palette_uses_one_seat_at_the_original_depth(facing):
    base, plate = pond(facing)
    angled = hollow_studs.place(plate, "93551", 10)
    straight = replace(angled, matrix=plate.matrix)
    model = [straight, plate, base]
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"], report["errors"]
    assert report["mechanical_connections"]["hollow_stud"] == 1
    ops = remap(order.operations, {old: new for new, old in enumerate(order)})
    assert physical.analyze([model[i] for i in order], replay=ops)[0]["exportable"]
    lifted = replace(straight, xyz=straight.xyz + [0, -1, 0])
    brush = hollow_studs.place(plate, "93552", 19)
    for invalid in ([lifted], [straight, angled], [straight, brush]):
        assert not physical.analyze([base, plate, *invalid], planning=False)[0]["valid"]


def test_inverted_reed_tip_lifts_up_in_mixed_orientation_build():
    _, plate = pond()
    base = ldraw.Instance("3020", 0, np.array([20, 8, 10]), ldraw.IDENTITY)
    stem = hollow_studs.place(plate, "87994", 10)
    tip = hollow_studs.place(stem, "37762", 84)
    bracket = ldraw.Instance("87087", 0, np.array([50, -16, 0]), ldraw.IDENTITY)
    side = ldraw.Instance(
        "3024", 0, np.array([50, -6, -18]), np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    )
    model = [base, plate, stem, tip, bracket, side]
    report, _, order, _ = physical.analyze(model)
    assert report["exportable"], report["errors"]
    saved = remap(order.operations, {old: new for new, old in enumerate(order)})
    replay = physical.analyze([model[i] for i in order], replay=saved)[0]
    assert replay["assembly"]["replay_verified"]
