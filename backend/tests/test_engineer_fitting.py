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


@pytest.mark.parametrize("wide", [True, False])
@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes")
def test_cover_matches_sandbox_and_passes_workshop(tmp_path, wide):
    from pip_engineer.finish import shell
    from pip_engineer.workshop import instances

    w = Workshop()
    script = f"fairing(.5,0,0,272,wide={wide})"
    base = piece("3666", 10, 0, -40)
    result = w.runner.run(script)
    assert not result.error
    for actual, expected in zip(
        instances(result.build), shell(base, wide=wide), strict=True
    ):
        assert actual.part == expected.part
        assert np.allclose(actual.xyz, expected.xyz)
        assert np.allclose(actual.matrix, expected.matrix)
    review = w.review(
        "sheet([(x,z) for x in range(-3,5) for z in range(-9,1)],272,-2)\n" + script,
        tmp_path,
    )
    assert review.guide, review.feedback


def test_panel_does_not_remove_nearby_parts_outside_its_frame():
    from pip_engineer.finish import panels

    rows = [piece("3666", 210, 0, -20 * i) for i in range(8)]
    skin = [piece("93273", x, 0, -90) for x in (180, 200, 220, 240)]
    items = rows + skin + [piece("93273", 270, 0, -90), piece("11477", 200, 0, -200)]
    ((base, indices),) = panels(items)
    assert base is rows[0] and indices == set(range(8, 12))
    assert not list(panels(items[1:]))


@pytest.mark.parametrize("choice", [1, 2])
def test_finish_keeps_pose_if_not_selected(tmp_path, monkeypatch, choice):
    from pip_engineer import finish

    source = tmp_path / "v1"
    current = source / "tilt-up"
    alternate = current / "swept"
    alternate.mkdir(parents=True)
    (tmp_path / "model.ldr").write_text("current")
    (alternate / "model.ldr").write_text("new")
    (alternate / "parts.json").write_text('{"counts":{}}')
    (alternate / "fit.json").write_text("{}")
    monkeypatch.setattr(finish, "finishes", lambda w, folder: [folder / "swept"])
    monkeypatch.setattr(engine, "compare", lambda *args: f"{choice}\nDIFFERENT")
    monkeypatch.setattr(engine, "outline", lambda *args: None)
    data = {"pose_selected": True, "pose_folder": "tilt-up"}
    engine.finish_design(None, tmp_path, source, ["photo"], "unit", 0.99, data)
    assert data.get("surface_folder") == ("tilt-up/swept" if choice == 2 else None)
    assert (tmp_path / "model.ldr").read_text() == ("new" if choice == 2 else "current")


def test_relief_limits_changes_to_clear_foreground_and_skips_blocked_studs(monkeypatch):
    from dataclasses import replace

    from pip_engineer import relief

    front = [replace(piece("3024", 20 * i, 8, -20), color=47) for i in range(6)]
    rear = [replace(piece("3024", 20 * i, 8, 20), color=47) for i in range(6)]
    water = [
        replace(piece("3070b", 20 * i, 8, z), color=43)
        for i in range(4)
        for z in (-40, 40)
    ]
    parts = front + rear + water
    assert relief.relief(front + rear) == front + rear
    monkeypatch.setattr(
        relief,
        "crossings",
        lambda group, touched: iter([(0, 1)] if 0 in touched else []),
    )
    result = relief.relief(parts)
    assert result[0] is parts[0] and result[6:20] == parts[6:]
    assert len(result) == len(parts) + 5
    for cap, base in zip(result[1:6], result[20:], strict=True):
        assert cap.xyz[1] == base.xyz[1] - 8 and base.color == 47
        assert base.part in ("3005", "3024")
    assert all(p.xyz[1] == -8 for p in front)


def test_clash_adjustment_preserves_unrelated_parts(monkeypatch):
    from pip_engineer import clearance

    branch = [piece("3024", 0, 8 * z, 0) for z in range(4)]
    parts = branch + [piece("4073", 0, 40, 0), piece("3710", 30, 48, 0)]
    pairs = [(i, i + 1) for i in range(5)]
    monkeypatch.setattr(clearance, "crossings", lambda trial, group: iter([]))
    assert clearance.adjust(parts, pairs, [(0, 1)]) is None
    assert clearance.adjust(parts, pairs, [(1, 5)], seconds=0) is None
    moved = clearance.adjust(parts, pairs, [[1, 5]])
    assert moved[:-1] == parts[:-1]
    assert moved[-1].xyz[2] != 0
    assert parts[-1].xyz[2] == 0


def test_shorten_paired_hinge_preserves_both_sides():
    from pip_engineer.frames import frame
    from pip_engineer.pedestal import lower

    top = [piece("3937", 10, 72, z) for z in [-20, 20]] + [
        piece("3938", 6, 71, z) for z in [-20, 20]
    ]
    for p in top[2:]:
        p.matrix[:] = frame(pitch=21)[1]
    upper = [piece("3024", 0, 80 + i * 8, 0) for i in range(10)]
    bottom = [piece("3024", 0, -i * 8, 0) for i in range(20)]
    parts = bottom + [piece("3003", 0, 24, 0), piece("3001", 0, 48, 0)] + top + upper
    pairs = (
        [(i, i + 1) for i in range(19)]
        + [
            (0, 20),
            (20, 21),
            (21, 22),
            (21, 23),
            (22, 24),
            (23, 25),
            (24, 26),
            (25, 26),
        ]
        + [(i, i + 1) for i in range(26, 35)]
    )
    assert lower(parts, pairs + [(0, 26)]) is parts
    changed = lower(parts, pairs)
    assert [p.part for p in changed[20:22]] == ["3022", "3020"]
    for i in range(22, 26):
        assert np.allclose(changed[i].xyz - parts[i].xyz, [0, 32, 0])
    assert np.isclose(np.linalg.norm(changed[-1].xyz - parts[-1].xyz - [0, 32, 0]), 20)
