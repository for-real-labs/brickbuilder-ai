import json

import networkx as nx
import numpy as np
import pytest

from pip_engineer import footprint, shells
from pip_engineer.design import catalog
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB

meshes = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes"
)


def test_queries_are_bounded(monkeypatch):
    calls = []
    monkeypatch.setattr(footprint, "matches", lambda *args: calls.append(args) or ())
    assert not footprint.searches(
        "4x2 STUDS 2x1 "
        + " FIND 6x8 STUDS 4x1" * 2
        + "".join(f" FIND 4x{i} STUDS 1x1" for i in range(3, 9))
    )
    assert len(calls) == 4 and calls[0] == (6, 8, 4, 1)


@meshes
def test_cross_category_stud_layout():
    assert "45705" in footprint.searches("FIND 6x10 STUDS 4x2")
    assert "45705" not in footprint.searches("FIND 6x10 STUDS 2x4")
    assert "45705" not in footprint.searches("FIND 6x10 STUDS 2x2")
    assert "at yaw 90" in footprint.searches("find 10×6 studs 2×4")["45705"]
    assert "45705 Windscreen" in catalog("FIND 6x10 STUDS 4x2")
    assert "3795" in footprint.searches("FIND 6x2 STUDS 6x2")


@meshes
def test_panel_substitution_on_horizontal_frame(tmp_path):
    w = Workshop()
    script = """module('floor')
F=frame(3,0,2,yaw=90)
sheet([(x,z) for x in range(-4,4) for z in range(-10,0)],4,0,frame(.5,0,.5,parent=F),layers=2)
module('skin')
for z in (-8,-6,-4,-2,0):
    put('3795' if z<-2 else '3034',4,0,2,z,f=F)
fairing(0,3,-1.5,4,F)
for x in (-1.5,-.5,.5,1.5):
    put('4073',14,x,3,-.5,f=F)
"""
    source = tmp_path / "source"
    review = w.review(script, source)
    assert review.guide, review.feedback
    target = tmp_path / "other"
    assert shells.candidate(w, source, target) == target
    data = json.loads((target / "fit.json").read_text())
    assert data["panel"]["part"] == "45705"
    assert data["steps"] > 0
    assert (target / "model.ldr").exists()


def test_fins_preserve_connected_decorations():
    def part(pid, x, y, z, color):
        return Instance(pid, color, np.array([x, y, z]), np.eye(3), "section")

    parts = [
        part("6162", 0, -40, 0, 0),
        *(part("4286", x, -64, -30, 4) for x in (-30, -10, 10)),
        part("3005", -10, -64, -90, 47),
        part("4073", -10, -72, -90, 14),
    ]
    graph = nx.Graph([(0, i) for i in range(1, 5)] + [(4, 5)])
    assert not shells.fins(parts, graph)[1]
    graph.remove_node(5)
    added, details = shells.fins(parts[:-1], graph)
    assert details["trim"] == [4]
    assert sum(p.part == "60481a" for p in added) == 2


def test_selected_matches_exclude_rejected_candidates(tmp_path):
    from pip_engineer.__main__ import record_parts

    folder = tmp_path / "v3" / "posed" / "shell"
    folder.mkdir(parents=True)
    (folder / "parts.json").write_text(json.dumps({"counts": {"45705": 1, "3001": 6}}))
    data = {
        "accepted": 3,
        "detail_folder": "posed/shell",
        "pose_folder": "posed",
        "footprint_matches": {"45705": "Windscreen", "87613": "Plane"},
        "predicted_ids": ["3001", "87613"],
    }
    record_parts(tmp_path, data)
    assert data["selected_parts"] == {
        "folder": "v3/posed/shell",
        "predictions": {"3001": 6},
        "footprint_matches": {"45705": 1},
    }


@meshes
def test_wide_cover_uses_measured_photo_match(tmp_path):
    w = Workshop()
    src = tmp_path / "src"
    script = """module("mount")
sheet([(x,z) for x in range(-5,5) for z in range(-10,2)],272,0,layers=2)
module("cover")
fairing(-.5,2,-1,321,wide=True)
"""
    result = w.review(script, src)
    assert result.guide, result.feedback
    assert not shells.candidate(w, src, tmp_path / "none")
    w.footprint_matches = footprint.searches("FIND 6x10 STUDS 4x2")
    target = tmp_path / "panel"
    assert shells.candidate(w, src, target) == target
    assert json.loads((target / "parts.json").read_text())["counts"]["45705"] == 1
