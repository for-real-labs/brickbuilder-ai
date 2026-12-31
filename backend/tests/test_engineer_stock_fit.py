import json

import numpy as np
import pytest
from PIL import Image

from pip_engineer import __main__ as engine
from pip_engineer import fanfit, individual, slender, stock_fit
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB


def test_register_height_keeps_aspect_and_anchors_vertical_position():
    ref = Image.new("RGBA", (100, 100))
    ref.paste("blue", (5, 0, 95, 100))
    fixed = Image.new("RGBA", (100, 100))
    fixed.paste("red", (40, 13, 60, 93))
    fitted = fanfit.register_height(ref, fixed)
    assert fitted.getbbox() == (14, 13, 86, 93)
    assert fanfit.register_height(ref, Image.new("RGBA", ref.size)) is ref


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_stock_fan_variants_keep_attachment_and_palette():
    models = individual.templates(Workshop(), leaf=True)
    group = models[10, -1, 1]
    variants = dict(individual.variants(group, models, reach=30))
    assert {k[0] for k in variants} == {6, 8, 10, 12}
    for key, parts in variants.items():
        n, side, origin = individual.match_plume(parts, models)
        assert n == key[0] and side == -1
        assert np.allclose(origin, 0)
        assert parts[-1].part == "3565" and parts[-1].color == 2


def test_stalk_rejects_shared_support():
    ids = ["3020"] * 6 + ["3941"] * 12 + ["4032", "553"]
    parts = [
        Instance(pid, 4, np.array([0, -24 * i, 0]), np.eye(3))
        for i, pid in enumerate(ids)
    ]
    pairs = [(i, i + 1) for i in range(len(parts) - 1)]
    assert len(list(slender.stalks(parts, pairs))) == 1
    assert not list(slender.stalks(parts, pairs + [(5, 10)]))


def test_no_budget_left_still_records_winning_local_fit(tmp_path, monkeypatch):
    source = tmp_path / "v1"
    source.mkdir()
    (source / "parts.json").write_text(json.dumps({"counts": {"3941": 20}}))

    def trial(w, src, dest, photo):
        dest.mkdir()
        (dest / "model.ldr").write_text("winner")
        (dest / "parts.json").write_text(json.dumps({"counts": {"85861": 4}}))
        return dest

    def score(photo, path):
        return {"iou": 0.72 if path.name == "rail-fit" else 0.60}

    monkeypatch.setattr(stock_fit.slender, "candidate", trial)
    monkeypatch.setattr(stock_fit, "outline", score)
    monkeypatch.setattr(engine, "outline", score)
    monkeypatch.setattr(engine.provider, "spend", lambda run: engine.provider.USD)
    data = {
        "accepted": 1,
        "inventory": [["3941", 2, 1], ["85861", 2, 2]],
        "predicted_ids": ["85861"],
    }
    engine.finish_accepted(None, tmp_path, [None], "test", 1, data)
    engine.record_parts(tmp_path, data)
    assert (tmp_path / "model.ldr").read_text() == "winner"
    assert data["selected_parts"]["folder"] == "v1/rail-fit"
    assert data["selected_parts"]["predictions"] == {"85861": 4}
