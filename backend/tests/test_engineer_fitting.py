import json

import numpy as np
import pytest

from pip_engineer import __main__ as engine
from pip_engineer.individual import templates, variants
from pip_engineer.mounts import columns, elevate
from pip_engineer.saddle import collars
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB


def piece(pid, x, y, z, section="body"):
    return Instance(pid, 272, np.array([x, -y, z], dtype=float), np.eye(3), section)


def test_shift_rebuilds_support_without_moving_other_branches():
    parts = [piece("87087", 0, 24, 0), piece("54200", 0, 48, 0)]
    parts.extend(piece("3024", 0, i * 8, -18) for i in range(12))
    parts.extend(piece("3024", 0, i * 8, 20) for i in range(22))
    parts[2].matrix[:] = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    pairs = [
        (0, 2),
        (0, 14),
        (1, 15),
        *[(i, i + 1) for i in range(2, 13)],
        *[(i, i + 1) for i in range(14, 35)],
    ]
    ((anchor, group, cap, gap),) = columns(parts, pairs)
    assert gap == 3 and len(group) == 12
    moved = elevate(parts, anchor, group, cap, 7)
    assert moved[0].part == "3005" and parts[0].part == "87087"
    assert all(np.array_equal(moved[i].xyz - parts[i].xyz, [0, -80, 0]) for i in group)
    assert [p.part for p in moved[len(parts) :]] == ["3005", "3024", "87087"]
    assert moved[-1].xyz.tolist() == moved[1].xyz.tolist() == [0, -104, 0]
    assert not list(columns(parts, [*pairs, (3, 14)]))


def test_no_hinge_on_a_stack_that_splits_the_upper_assembly():
    parts = [piece("3710", 0, i * 8, 0, "post") for i in range(6)]
    parts.extend(piece("3024", 0, 80, 0) for i in range(24))
    pairs = [(i, i + 1) for i in range(len(parts) - 1)]
    assert not list(collars(parts, pairs))


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes")
def test_local_templates_require_exact_geometry():
    models = templates(Workshop())
    assert len(models) == 16
    from copy import deepcopy

    group = deepcopy(models[8, -1, False])
    assert any(settings == (10, 6, True) for settings, _ in variants(group, models))
    group[1].xyz[0] += 1
    assert not list(variants(group, models))


@pytest.mark.parametrize(
    "verdict,chosen",
    [("3\nDIFFERENT", True), ("4\nNEAR", False), ("1\nDIFFERENT", False)],
)
def test_export_matches_visual_selection(tmp_path, monkeypatch, verdict, chosen):
    source = tmp_path / "v3"
    candidates = [source / "pose", source / "tilt-up"]
    (tmp_path / "model.ldr").write_text("original")
    for path in candidates:
        path.mkdir(parents=True)
        (path / "model.ldr").write_text(path.name)
        (path / "parts.json").write_text(json.dumps({"counts": {"6141": 5}}))
        (path / "fit.json").write_text(json.dumps({"steps": 42}))
    monkeypatch.setattr(engine, "compare", lambda *a: verdict)
    monkeypatch.setattr(engine, "outline", lambda *a: {"iou": 0.75})
    data = {"predicted_ids": ["6141", "3001"]}
    engine.select_pose(tmp_path, source, candidates, ["photo"], "unit", 0.99, data)
    assert (tmp_path / "model.ldr").read_text() == ("tilt-up" if chosen else "original")
    if chosen:
        assert data["pose_folder"] == "tilt-up"
        assert data["pose_predictions"] == {"6141": 5}


def test_collar_needs_a_single_attached_upper_branch():
    parts = [piece("3024", 0, i * 8, 0) for i in range(20)]
    for i in range(20, 26):
        plate = piece("3710", 0, i * 8, 0, "collar")
        plate.matrix[:] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]
        parts.append(plate)
    parts.extend(piece("3024", 0, i * 8, 0, "top") for i in range(26, 36))
    pairs = [(i, i + 1) for i in range(len(parts) - 1)]
    ((stack, top, floor, ceiling, anchors),) = collars(parts, pairs)
    assert stack == {20, 21, 22} and min(top) == 23
    assert (floor, ceiling, anchors) == (19, 22, [(0, 0)])
    assert not list(collars(parts, [*pairs, (18, 30)]))


def test_trim_preserves_support_and_requires_stud_alignment():
    from pip_engineer.trim import extend, supported, trim_pairs

    parts = [piece("3069b", 0, y, -8) for y in (0, 20)]
    parts.extend(piece("3023", 0, y, 0) for y in (0, 20))
    for p in parts:
        p.matrix[:] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    assert list(trim_pairs(parts)) == [(0, 1)]
    trial = extend(parts, 0, 1, 6, 1)
    assert all(supported(parts, p) for p in trial[:2])
    assert not supported(parts[:-1], trial[0])
    trial[0].xyz[0] += 1
    assert not supported(parts, trial[0])


def test_visual_review_provides_measurements_for_every_option(monkeypatch):
    from pathlib import Path

    from pip_engineer import vision

    monkeypatch.setattr(
        vision, "ask", lambda run, phase, prompt, *rest, **kwargs: prompt
    )
    prompt = vision.compare(
        "unit", ["photo"], [Path("a"), Path("b")], 1, [{"iou": 0.61}, {"iou": 0.74}]
    )
    assert "pair 1: 61.0%, pair 2: 74.0%" in prompt
    assert "Measured silhouette" not in vision.compare(
        "unit", ["photo"], [Path("a")], 1, [None]
    )
