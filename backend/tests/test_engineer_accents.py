import json
from dataclasses import replace

import numpy as np
import pytest

from pip_engineer import __main__ as engine
from pip_engineer import accents
from pip_engineer.frames import frame
from pip_engineer.roundbase import rounded
from pip_engineer.stems import stalks
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB

meshes = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes"
)


def piece(name, xyz):
    return Instance(name, 0, np.array(xyz, dtype=float), np.eye(3), "foundation")


def test_round_foundation_keeps_deck_and_rejects_missing_support():
    parts = [
        piece("3024", (20 * x + 100, -8 * y, 20 * z - 70))
        for y in range(1, 6)
        for x in range(-11, 12)
        for z in range(-11, 12)
        if x * x + z * z <= 122
    ]
    new = rounded(parts)
    assert [p.part for p in new[:4]] == ["6162"] * 4
    assert sum(p.part == "3024" for p in new) == len(parts) * 2 // 5
    assert all(p.xyz[1] == -32 for p in new[4:] if p.part != "3024")
    assert rounded(parts[1:]) is None
    assert rounded(parts[:-1]) is None
    assert rounded([replace(parts[0], color=2), *parts[1:]]) is None


@meshes
def test_sweep_accepts_load_in_local_frame(tmp_path):
    script = """put('3062b',330,0,0,0)
S=sweep(0,3,0,330)
put('3062b',70,0,0,0,f=S)
"""
    review = Workshop().review(script, tmp_path)
    assert review.guide, review.feedback
    assert review.count == 10


@meshes
def test_round_stem_transfer_checks_geometry_before_changing():
    w = Workshop()
    result = w.runner.run("""module('curved handle')
F=frame(3,8,-2,yaw=90)
T=bend(0,0,0,4,4,330,f=F)
put('3062b',70,0,0,0,f=T)
""")
    assert not result.error
    parts = instances(result.build)
    new, edits = stalks(w, parts)
    assert edits
    assert sum(p.part == "7324" for p in new) == 2
    assert new[-1].color == 70
    assert np.allclose(new[0].xyz, parts[0].xyz)
    parts[1].xyz[1] += 1
    assert not stalks(w, parts)[1]


@meshes
def test_script_runs_in_worker_and_preserves_unrelated_parts():
    w = Workshop()
    pin = replace(piece("4073", [40, -80, -8]), matrix=np.array(frame(pitch=90)[1]))
    before = [
        pin,
        replace(pin, part="98138", xyz=np.array([40, -80, -16])),
        piece("3024", [600, 0, 0]),
    ]
    ops = [{"anchor": 0, "python": "put('3023',15,.5,0,0)"}, {"anchor": 0, "turn": 45}]
    result, edits = accents.apply_edits(w, before, {0: {1}}, json.dumps(ops))
    assert edits == [0] and result[-1].part == "3023"
    assert result[1] is before[-1] and result[0] is pin
    assert np.allclose(result[-1].xyz, [50, -80, -16])
    for reply in (
        "garbage",
        '[null,{"anchor":0,"turn":100}]',
        '[{"anchor":0,"python":"import os"}]',
    ):
        assert not accents.apply_edits(w, before, {0: {1}}, reply)[1]


def test_nested_detail_export_and_fallback(monkeypatch, tmp_path):
    source = tmp_path / "v7"
    active = source / "tilt-up/relief"
    choice = active / "curved"
    choice.mkdir(parents=True)
    (tmp_path / "model.ldr").write_text("original")
    (choice / "model.ldr").write_text("curved")
    (choice / "fit.json").write_text("{}")
    (choice / "parts.json").write_text('{"counts":{}}')
    data = {"surface_folder": "tilt-up/relief", "pose_folder": "tilt-up"}
    monkeypatch.setattr(
        accents, "detail_candidates", lambda w, f, *args: [f / "curved"]
    )
    monkeypatch.setattr(engine, "outline", lambda *args: None)
    for verdict in ("1\nDIFFERENT", "2\nDIFFERENT"):
        monkeypatch.setattr(engine, "compare", lambda *args, answer=verdict: answer)
        engine.refine_details(None, tmp_path, source, ["photo"], "unit", 0.99, data)
        if verdict.startswith("1"):
            assert (
                "detail_folder" not in data
                and (tmp_path / "model.ldr").read_text() == "original"
            )
    assert data["detail_folder"] == "tilt-up/relief/curved"
    assert (tmp_path / "model.ldr").read_text() == "curved"


def test_mismatched_hinge_order_is_ignored():
    parts = [piece(n, (0, 0, 0)) for n in ("3937", "3937", "35480")]
    assert stalks(None, parts)[1] == []


def test_cover_can_discard_cross_adapter_and_seat_the_longer_plate():
    from pip_engineer.rebase import seat

    def front(pid, pos, yaw=0):
        return replace(piece(pid, pos), matrix=np.array(frame(pitch=90, yaw=yaw)[1]))

    anchor = front("4073", (12, -120, -24))
    items = [
        front("3023", (12, -110, -32), 90),
        front("3710", (42, -100, -40)),
        front("3070b", (32, -100, -48)),
    ]
    (direct,) = seat(items, 0, [anchor], {})
    assert direct[0].part == "3710" and direct[0].xyz.tolist() == [42, -120, -32]
    assert direct[1].xyz.tolist() == [32, -120, -40]
    assert items[1].xyz.tolist() == [42, -100, -40]


def test_trim_only_same_column_preserving_tip():
    from pip_engineer.stems import clip_tip

    parts = [piece("59900", [0, -120, 0])] + [
        piece("3062b", [0, -120 + i * 24, 0]) for i in range(1, 6)
    ]
    parts.append(piece("3062b", [20, -96, 0]))
    assert clip_tip(parts, {0, 6}) is None
    assert clip_tip(parts, {0, 3}) is None
    trimmed = clip_tip(parts, {0, 1, 2})
    assert len(trimmed) == len(parts) - 3
    assert trimmed[-1] is parts[-1]
    assert np.allclose(trimmed[0].xyz, [0, -48, 0])


def test_only_exposed_dark_stud_is_capped():
    from pip_engineer.contrast import contrast

    stud = replace(piece("4073", [0, 0, -8]), matrix=np.array(frame(pitch=90)[1]))
    plate = replace(stud, part="3024", color=484, xyz=np.zeros(3))
    tip = replace(stud, part="98138", xyz=np.array([0.0, 0.0, -16.0]))
    assembly = [plate, stud, tip]
    assert contrast(assembly, [(0, 1), (1, 2)]) is assembly
    option = contrast(assembly[:2], [(0, 1)])
    assert option[-1].line() == tip.line()
    assert option[0].color == 25 and plate.color == 484


@meshes
def test_curve_uses_last_stud_and_keeps_cap():
    from pip_engineer.stems import curve_columns

    w = Workshop()
    parts = instances(
        w.runner.run("""module("stem")
for k in range(14):
    put('3062b',330,0,k*3,0)
put('4032a',70,0,42,0)
put('3941',70,0,43,0)
put('30367',70,0,46,0)
""").build
    )
    result, meta = curve_columns(w, parts)
    assert meta["drop"] == 8
    assert [p.part for p in result[-3:]] == ["4032a", "3941", "30367"]
    assert not np.allclose(result[-1].matrix, parts[-1].matrix)
