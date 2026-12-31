from dataclasses import replace

import networkx as nx
import numpy as np
import pytest

from pip_engineer import cheek_fit, tail_fit, wedge_fit
from pip_engineer.frames import frame
from pip_engineer.surfaces import crossings
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
@pytest.mark.parametrize("side", [-1, 1])
def test_long_wedge_on_mirrored_vanes(side, tmp_path):
    workshop = Workshop()
    source = f"module('tip')\nvane(8,272,side={side})"
    result = workshop.runner.run(source)
    row = instances(result.build)
    wedge, cap = row[-2:]
    longer = row[:-2] + wedge_fit.extend(wedge, cap)
    assert not list(crossings(longer))
    assert wedge_fit.verify(workshop, tmp_path / "new", longer, {})


def test_fitting_keeps_last_success_when_later_candidates_do_not_fit(
    monkeypatch, tmp_path
):
    calls = []

    def proposal(workshop, source, dest, photo):
        calls.append((source, dest))
        return dest if len(calls) == 1 else None

    monkeypatch.setattr(wedge_fit, "candidate", proposal)
    result = wedge_fit.finish(None, tmp_path / "source", tmp_path, "image")
    assert result == tmp_path / "wedges"
    assert calls[-1] == (result, tmp_path / "spread")


def test_tail_requires_shared_mount():
    p = Instance(
        "30363", 272, np.array([0, 0, 0]), np.array(frame(pitch=90)[1]), section="tail"
    )
    other = replace(p, xyz=p.xyz + [40, 0, 0])
    assert tail_fit.fit([p, other], nx.Graph([(0, 2), (1, 3)])) is None


def test_cheek_requires_a_complete_color_run():
    p = Instance("6141", 272, np.zeros(3), np.array(frame(pitch=90)[1]), section="eye")

    def pos(pid, xyz, color):
        return replace(p, part=pid, xyz=p.matrix @ xyz, color=color)

    parts = [
        p,
        pos("11477", [-30, 8, -24], 272),
        pos("11477", [10, 8, -24], 15),
        pos("98138", [40, 0, -24], 25),
        pos("98138", [40, 0, 0], 25),
    ]
    g = nx.star_graph(4)
    trial = cheek_fit.stripe(parts, g, 0)
    assert trial[3].part == "11477" and trial[4].color == 272
    assert parts[3].part == "98138"
    assert cheek_fit.stripe(parts[:-1], g, 0) is None
    g.add_edge(1, 2)
    assert cheek_fit.stripe(parts, g, 0) is None


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
def test_half_stud_feather_centers_and_support_color():
    basis = np.array(frame(pitch=90)[1])
    support = Instance("3020", 321, np.array([0, -160, -16]), basis, section="support")
    slopes = [
        replace(
            support,
            part="30363",
            color=272,
            section="tail",
            xyz=np.array([x, -170, -40]),
        )
        for x in (-20, 20)
    ]
    result, meta = tail_fit.fit([support, *slopes], nx.star_graph(2))
    assert meta == {"spread": 7, "trimmed": 0}
    assert result[0].color == 272 and support.color == 321
    assert [p.xyz[0] for p in result if p.part == "15573"] == [-20, 20]
    assert not list(crossings(result))
