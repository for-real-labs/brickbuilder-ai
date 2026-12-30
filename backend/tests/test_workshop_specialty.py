"""Specialty advice must match a real mount and score only verified builds."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import features, ldraw, specialty


def part(number, turned=False):
    return SimpleNamespace(
        part=number, matrix=np.diag([1, -1, -1]) if turned else np.eye(3)
    )


def test_ostrich_offered_compatible_mounted_parts():
    assert features.subject("an ostrich") == "bird"
    rows = specialty.options("bird", "walkingFeet(", "folded wing and tail feathers")
    choices = {k: parts for _, k, parts, _ in rows}
    assert {"41749", "41750"} <= set(choices["swept-wing"])
    assert "44567b" in choices["trailing-tail"]
    assert specialty.options("bird", "", "folded wing and tail feathers") == []


def test_arm_methods_require_actual_figure_library():
    assert not specialty.options("bird", "walkingFeet(", "jointed arms and wrists")
    rows = specialty.options("figure", "jointArm(", "jointed arms and wrists")
    assert {"ball-elbow", "wrapped-wrist"} <= {row[1] for row in rows}


def test_specialty_score_uses_real_orientation_and_replay():
    report = {"assembly": {"replay_verified": True}, "exportable": True}
    flat = specialty.measure([part("3001"), part("3039")], report)
    assert flat["specialty_pct"] == 0
    fitted = [part("87087"), part("15068", True)]
    score = specialty.measure(fitted, report)
    assert score["score"] > flat["score"] and score["off_axis"] == 1
    assert score["hardware"] == 1 and score["mechanisms"] == []
    assert json.loads(json.dumps(score)) == score
    assert specialty.measure(fitted, {"exportable": True})["score"] == 0
    assert specialty.measure(fitted, {**report, "exportable": False})["score"] == 0


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").exists(), reason="Needs LDraw")
def test_stock_checks_color_geometry_and_supported_stamps():
    rows = specialty.stock("a navy sleeve", '"bow2" "ridge"')
    assert len(rows) == 1
    assert "bow2 #24309 2x3x3 colors 272" in rows[0]
    assert "hood" not in rows[0]
    assert specialty.stock("a sleeve in LDraw 991", '"bow2"') == []
