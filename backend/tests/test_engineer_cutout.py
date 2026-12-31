from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from pip_engineer import cutout, stock_fit
from pip_engineer.surfaces import crossings
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.paths import LIB


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
@pytest.mark.parametrize("side", [1, -1])
def test_cutout_support_and_leaf_use_listed_molds(side, tmp_path):
    w = Workshop()
    models = cutout.originals(w)
    row = models[8, side, 1]
    allowed = {"3666", "3710", "3623", "50950", "15068", "80178", "3565"}
    origin = np.zeros(3)
    choices = list(cutout.variants(row, origin, models, allowed))
    assert len(choices) == 2
    for i, blade in enumerate(choices):
        assert {q.part for q in blade} == allowed
        assert blade[-1].color == row[-1].color
        assert not list(crossings(blade))
        assert cutout.verify(w, tmp_path / str(i), blade, {})
    assert not list(cutout.variants(row, origin, models, allowed - {"3623"}))
    altered = [replace(row[0], xyz=row[0].xyz + [2, 0, 0]), *row[1:]]
    assert not list(cutout.variants(altered, origin, models, allowed))


def test_chroma_prefers_neutral_trim_on_same_side():
    photo = Image.new("RGBA", (20, 20), "gray")
    photo.paste("navy", (0, 0, 20, 10))
    score = cutout.agreement(photo)
    assert score(photo) > score(photo.transpose(Image.Transpose.FLIP_TOP_BOTTOM))


def test_stock_only_breaks_close_ties(tmp_path, monkeypatch):
    old, new = tmp_path / "old", tmp_path / "new"

    def load(path):
        return [
            SimpleNamespace(part="80177", color=272 if path.parent == new else 1)
        ] * 2

    monkeypatch.setattr(stock_fit, "load", load)
    stock = [("80177", 272, 1)]
    assert stock_fit.prefers_stock(old, new, {"old": 0.74, "new": 0.7395}, stock)
    assert not stock_fit.prefers_stock(old, new, {"old": 0.74, "new": 0.738}, stock)
    assert not stock_fit.prefers_stock(
        old, new, {"old": 0.74, "new": 0.74}, stock + [("80177", 1, 1)]
    )
