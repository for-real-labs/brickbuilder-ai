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
