from dataclasses import replace

import numpy as np
import pytest

from pip_engineer import stem_fit
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.ldraw import Instance, load
from pip_premium_chatgpt.engine.paths import LIB


def test_matching_elongated_colors_prefer_separate_caps_and_reference_lean():
    field = np.zeros((96, 96), dtype=np.float32)
    for y in range(10, 60):
        x = 28 - y // 4
        field[y, x : x + 9] = 1
        field[y, x + 40 : x + 49] = 1
    regions = stem_fit.regions(field)
    assert len(regions) == 2
    assert regions[0][2] == pytest.approx(np.arctan(0.25), abs=0.02)
    assert stem_fit.spacing(regions, field) == 0
    assert stem_fit.spacing(regions, field[::-1]) > 0
    field[:, :40] = 0
    assert stem_fit.spacing(regions, field) > 1


def test_secondary_stalk_must_be_independent():
    plate = Instance("85861", 330, np.zeros(3), np.eye(3))
    parts = (
        [replace(plate, part="3020")] + [plate] * 11 + [replace(plate, part="30374")]
    )
    pairs = [(i, i + 1) for i in range(len(parts) - 1)]
    assert len(list(stem_fit.spikes(parts, pairs))) == 1
    assert not list(stem_fit.spikes(parts, pairs + [(9, 0)]))


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
@pytest.mark.parametrize("tip,angle", [(True, 90), (False, 202.5)])
def test_curved_support_replays_from_real_pin_and_bar_connections(tmp_path, tip, angle):
    w = Workshop()
    w.allowed_ids = {
        "3022",
        "62462",
        "2780",
        "40378",
        "40379",
        "78258",
        "85861",
        "4032",
        "3941",
        "553",
    }
    script = f"""put('3022',0,.5,0,.5)
T=curved_stem(0,1,0,3,330,{angle},tip={tip})
"""
    if not tip:
        script += """
put('4032',70,0,0,0,f=T)
for j in range(3):
    put('3941',70,0,1+3*j,0,f=T)
put('553',70,0,10,0,f=T)
Q=frame(y=15.5,parent=T)
place_ldu('78258',70,Q[0],Q[1])
"""
    result = w.review(script, tmp_path)
    assert result.guide, result.feedback
    path = tmp_path / "guide.ldr"
    path.write_text(result.guide)
    pieces = [p.part for p in load(path)]
    assert set(pieces) <= w.allowed_ids
    assert pieces.count("62462") == 3
    assert pieces.count("2780") == 2
    w.allowed_ids.remove("40378")
    assert not w.review(script, tmp_path / "blocked").guide


@pytest.mark.parametrize(
    "overlap,tilt,selected",
    [(0.69, 0.1, True), (0.59, 0.1, False), (0.69, 0.65, False)],
)
def test_thinner_support_needs_better_alignment(
    tmp_path, monkeypatch, overlap, tilt, selected
):
    import json

    from pip_engineer import stock_fit

    (tmp_path / "parts.json").write_text(json.dumps({"counts": {"3941": 20}}))

    def propose(workshop, source, dest, photo, stock):
        dest.mkdir()
        (dest / "fit.json").write_text(
            json.dumps(
                {"before": 100, "after": 80, "tilt_before": 0.7, "tilt_after": tilt}
            )
        )
        return dest

    monkeypatch.setattr(stock_fit.slender, "candidate", lambda *args: None)
    monkeypatch.setattr(stock_fit.stem_fit, "candidate", propose)
    monkeypatch.setattr(
        stock_fit,
        "outline",
        lambda photo, path: {"iou": 0.73 if path == tmp_path else overlap},
    )
    assert bool(stock_fit.refine(None, tmp_path, None)) == selected
