import json
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from pip_engineer import fan_edges, fan_rebuild, stock_fit
from pip_engineer.individual import templates
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.paths import LIB


def test_edge_detector_uses_only_dark_visible_lines():
    photo = Image.new("RGBA", (240, 240), "white")
    draw = ImageDraw.Draw(photo)
    draw.line((10, 150, 210, 50), fill=(18, 24, 31), width=10)
    draw.line((10, 50, 210, 150), fill=(20, 60, 90), width=10)
    draw.line((10, 180, 210, 180), fill=(0, 0, 0, 0), width=10)
    lines = fan_edges.dark_edges(photo)
    assert lines
    assert all(abs(slope - 26.6) < 3 for _, _, slope in lines)


def test_rebuild_skips_unlisted_supports(tmp_path):
    w = SimpleNamespace(allowed_ids={"3565", "85861"})
    assert fan_rebuild.candidate(w, tmp_path, tmp_path / "new", None) is None


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_small_fan_is_preserved():
    w = Workshop()
    branch = instances(w.runner.run("frond(8,272)").build)
    assert not fan_rebuild.rebuild(
        branch,
        [(i, i + 1) for i in range(len(branch) - 1)],
        templates(w, leaf=True),
        None,
    )


@pytest.mark.parametrize(
    "scores,expected",
    [([0.69, 0.68, 0.72, 0.75], "fan-finish"), ([0.75, 0.70, 0.69, 0.70], None)],
)
def test_photo_fit_keeps_best_verified_export(tmp_path, monkeypatch, scores, expected):
    (tmp_path / "parts.json").write_text(
        json.dumps({"counts": {"3565": 8, "85861": 40}, "joints": []})
    )
    (tmp_path / "build.py").write_text("draft")

    class Fake:
        def run(self, source):
            return type("Result", (), {"error": "no independent span changes"})

    w = type("Workshop", (), {"runner": Fake()})()
    for module in (stock_fit.layout, stock_fit.slender, stock_fit.stem_fit):
        monkeypatch.setattr(module, "candidate", lambda *a: None)

    def option(workshop, current, dest, photo):
        return dest if dest.name in {"fan-rebuild", "edge-fit", "fan-finish"} else None

    for module in (stock_fit.wedge_fit, fan_edges, fan_rebuild):
        monkeypatch.setattr(module, "candidate", option)
    entries = iter(scores)
    monkeypatch.setattr(stock_fit, "outline", lambda *a: {"iou": next(entries)})
    result = stock_fit.refine(w, tmp_path, None)
    assert (result[0].name if result else None) == expected
