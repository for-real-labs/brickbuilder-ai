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
