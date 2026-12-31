from dataclasses import replace

import networkx as nx
import numpy as np
import pytest
from PIL import Image

from pip_engineer import __main__ as engine
from pip_engineer import layout, ridge
from pip_engineer.frames import frame
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB


def part(pid, xyz):
    return Instance(pid, 272, np.array(xyz), np.array(frame(pitch=90)[1]))


def test_column_moves_its_full_stack_and_rejects_shared_posts():
    ps = [
        part("3020", [0, 0, 0]),
        part("4073", [0, 0, -8]),
        part("4073", [0, 0, -16]),
        part("3710", [30, 0, -24]),
    ]
    graph = nx.path_graph(4)
    ids, origin = layout.column(ps, graph, 2, [3])
    assert ids == [1, 2, 3]
    assert np.array_equal(origin, [0, 0, 0])
    graph.add_edge(1, 4)
    assert layout.column(ps, graph, 2, [3]) is None
    graph.remove_edge(1, 4)
    ps[0] = replace(ps[0], xyz=np.array([0, 0, 8]))
    assert layout.column(ps, graph, 2, [3]) is None


def test_opaque_photo_is_not_registered(tmp_path):
    path = tmp_path / "opaque.png"
    Image.new("RGB", (256, 256)).save(path)
    assert layout.projected_target(path, (0, 30, 200, 100)) is None


def test_retreat_only_over_a_free_end():
    ps = [part("3623", [0, 0, -8]), part("3024", [0, -20, -16])]
    ps[0] = replace(ps[0], matrix=np.array(frame(pitch=90, yaw=90)[1]))
    changed = ridge.shorten(ps, nx.path_graph(2), [(1, 0, -20)])
    assert len(ridge.shorten(ps, nx.path_graph(2), [(1, 800, -20)])) == 2
    assert [p.part for p in changed] == ["3023"]
    assert np.array_equal(changed[0].xyz, [0, 10, -8])
    assert len(ridge.shorten(ps, nx.path_graph(3), [(1, 0, -20)])) == 2


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_hinge_pair_moves_as_one_and_obeys_stud_grid():
    from time import monotonic

    base = Instance("3031", 272, np.array([0, 0, 0]), np.eye(3))
    parts = [base] + [
        replace(
            base,
            part="3937",
            xyz=np.array([10, -24, z]),
            matrix=np.array(frame(yaw=90)[1]),
        )
        for z in (-20, 20)
    ]
    parts.extend(
        replace(base, part="3005", xyz=np.array([10, -48 - 24 * i, 0]))
        for i in range(10)
    )
    parts.extend(replace(base, xyz=np.array([1000, 1000, 1000])) for _ in range(30))
    links = [(0, 1), (0, 2), (1, 3), (2, 3)] + [(i, i + 1) for i in range(3, 12)]

    def score(items):
        return sum(p.xyz[0] for p in items if p.part == "3937")

    moved, changes = layout.fit_islands(parts, links, score, monotonic() + 4)
    assert changes[0]["shift"] == [20, 0, 0]
    assert np.array_equal(moved[12].xyz, parts[12].xyz + [20, 0, 0])
    assert moved[0] is base


@pytest.mark.parametrize("index", [1, 2, 3])
def test_photo_review_selects_nested_export(monkeypatch, tmp_path, index):
    source = tmp_path / "v7"
    active = source / "a/forked"
    posed = active / "layout"
    edge = posed / "edges"
    for folder in (active, posed, edge):
        folder.mkdir(parents=True)
        (folder / "model.ldr").write_text(folder.name)
        (folder / "fit.json").write_text("{}")
        (folder / "parts.json").write_text('{"counts":{}}')
    (tmp_path / "model.ldr").write_text("forked")
    monkeypatch.setattr(layout, "candidate", lambda *a: posed)
    monkeypatch.setattr(ridge, "candidates", lambda *a: [edge])
    monkeypatch.setattr(engine, "outline", lambda *a: None)
    monkeypatch.setattr(engine, "compare", lambda *a: f"{index}\nDIFFERENT")
    data = {"detail_folder": "a/forked", "accepted": 7}
    engine.refine_layout(None, tmp_path, source, ["image"], "run", 1, data)
    engine.record_parts(tmp_path, data)
    selected = (active, posed, edge)[index - 1]
    assert data["selected_parts"]["folder"] == str(selected.relative_to(tmp_path))
    assert (tmp_path / "model.ldr").read_text() == selected.name
