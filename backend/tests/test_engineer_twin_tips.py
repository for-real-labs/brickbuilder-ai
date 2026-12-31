import json
from dataclasses import replace

import networkx as nx
import numpy as np
import pytest
from PIL import Image

from pip_engineer import stem_seats, stock_fit, twin_tips
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB


def piece(pid):
    return Instance(pid, 1, np.zeros(3), np.eye(3))


def test_stems_must_have_no_secondary_support():
    parts = [piece(i) for i in ("3020", "62462", "40378", "3941", "3941")]
    graph = nx.path_graph(len(parts))
    assert list(stem_seats.stems(parts, graph)) == [(1, [1, 2, 3, 4], 0)]
    graph.add_edge(0, 4)
    assert not list(stem_seats.stems(parts, graph))
    assert graph.has_edge(0, 1)


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
@pytest.mark.parametrize("width", [6, 8])
def test_rounded_panel_rebuilds_connected_grid(width, tmp_path):
    w = Workshop()
    source = f"""sheet([(x,z) for x in range({width}) for z in range(4)],4,0,vertical=True,short=True)
put('15068',4,.5,2,2.5,-90)
"""
    row = instances(w.runner.run(source).build)
    trial = twin_tips.rim(w, row)
    assert sum(q.part == "29119" for q in trial) == 2
    assert sum(q.part == "29120" for q in trial) == 2
    assert sum(q.part == "3024" for q in trial) == 4
    assert all(q.color == 4 for q in trial)
    assert twin_tips.verify(w, tmp_path / "rounded", trial, {})
    assert not twin_tips.rim(w, [*row[:-1], replace(row[-1], color=1)])


def test_twin_tips_without_required_stock_are_skipped(tmp_path):
    (tmp_path / "parts.json").write_text(json.dumps({"counts": {"61406p05": 1}}))
    assert twin_tips.candidate(None, tmp_path, tmp_path / "new", None) is None
    assert not list(twin_tips.assemblies([piece("61406p05")] * 2, [(0, 1)]))


@pytest.mark.parametrize("score,selected", [(0.77, True), (0.73, False)])
def test_search_is_independent_of_fans_and_keeps_better_outline(
    tmp_path, monkeypatch, score, selected
):
    (tmp_path / "parts.json").write_text(json.dumps({"counts": {"61406p05": 2}}))
    for module in (stock_fit.slender, stock_fit.stem_fit):
        monkeypatch.setattr(module, "candidate", lambda *args: None)
    monkeypatch.setattr(twin_tips, "candidate", lambda w, s, d, p: d)
    monkeypatch.setattr(
        stock_fit, "outline", lambda p, d: {"iou": 0.74 if d == tmp_path else score}
    )
    result = stock_fit.refine(None, tmp_path, Image.new("RGB", (32, 32)))
    assert bool(result) == selected
    if selected:
        assert result[0] == tmp_path / "tip-pair"


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
def test_both_offset_positions_build_as_flat_subassemblies(tmp_path):
    w = Workshop()
    script = """
module('wall')
A=frame(pitch=90)
sheet([(x,z) for x in range(-3,3) for z in range(-8,1)],4,0,f=A,short=True,layers=4)
module('bracket')
B=pivot(0,4,0,-24,4,f=A,lift=5,pid='85861')
sheet([(x,z) for x in range(-3,3) for z in range(-2,3)],4,0,f=B,short=True,vertical=True)
put('15068',4,-2.5,2,1.5,-90,f=B)
for s in [-1,1]:
    tip=pivot(2,2,s,0,0,f=B,lift=3,pid='85861')
    put('61406p05',0,3.5,0,s*.5,-90,f=tip)
C=pivot(2,2,0,0,80,f=B,lift=2,pid='85861')
put('3710',80,1.5,0,0,0,f=C)
"""
    source = tmp_path / "panel"
    w.review(script, source)
    row = instances(w.runner.run(script).build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    assembly = next(twin_tips.assemblies(row, pairs))
    pivot, _, _, _, axes, _, _ = assembly
    w.allowed_ids = {q.part for q in row} | {"3024", "11477", "29119", "29120"}
    choices = dict(twin_tips.profiles(w, row, assembly))
    assert set(choices) == {-10, 10}
    for lane, items in choices.items():
        flat = [
            replace(q, xyz=axes.T @ (q.xyz - row[pivot].xyz), matrix=axes.T @ q.matrix)
            for q in items
        ]
        assert twin_tips.verify(w, tmp_path / str(lane), flat, {})
    w.allowed_ids.remove("29120")
    assert not list(twin_tips.profiles(w, row, assembly))
