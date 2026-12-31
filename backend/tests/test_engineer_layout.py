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


@pytest.mark.parametrize("pivot", ["4073", "85861"])
def test_column_moves_its_full_stack_and_rejects_shared_posts(pivot):
    ps = [
        part("3020", [0, 0, 0]),
        part(pivot, [0, 0, -8]),
        part(pivot, [0, 0, -16]),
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


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_drop_removes_only_complete_unshared_courses():
    from pip_engineer.drop_fit import stacks

    base = Instance("3031", 272, np.array([0, 0, 0]), np.eye(3))
    ps = [base] + [
        replace(
            base,
            part="3710",
            xyz=np.array([10, -8, 0]),
            matrix=np.array(frame(yaw=90)[1]),
        )
    ]
    ps.extend(
        replace(ps[1], part="3937", xyz=np.array([10, -32, z])) for z in (-20, 20)
    )
    ps.extend([base] * 32)
    pairs = (
        [(0, 1), (1, 2), (1, 3), (2, 4), (3, 4)]
        + [(4, i) for i in range(5, 12)]
        + [(0, i) for i in range(12, len(ps))]
    )
    group, removed, delta = next(stacks(ps, pairs))
    assert group == set(range(2, 12))
    assert removed == {1}
    assert delta.tolist() == [0, 8, 0]
    ps[15] = replace(base, xyz=np.array([10, -32, 0]))
    assert not list(stacks(ps, pairs + [(1, 15)]))
    assert not list(stacks(ps, pairs + [(3, 15)]))


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_side_attachment_uses_socket_and_rejects_opposed_studs():
    from pip_engineer.ornaments import attachments, bracket
    from pip_engineer.surfaces import opposed_studs

    root = replace(part("4073", [0, 0, 0]), section="small_fish")
    ps = [part("87087", [0, -10, 18])] + list(bracket(root, ("64648", 179), 3, -90))
    assert not list(opposed_studs(ps))
    assert not list(attachments(ps, list(nx.path_graph(len(ps)).edges)))
    ps[-2] = replace(
        ps[-2], matrix=root.matrix @ np.array(frame(roll=90)[1]), xyz=ps[-1].xyz
    )
    assert list(opposed_studs(ps)) == [(len(ps) - 2, len(ps) - 1)]
    draft = ps[:5]
    assert len(list(attachments(draft, list(nx.path_graph(5).edges)))) == 1
    assert not list(attachments(draft, list(nx.path_graph(5).edges) + [(0, 3)]))


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_bridge_panels_require_matching_inner_posts():
    from pip_engineer.bridge_fit import cover, spans

    beam = Instance("4282", 272, np.array([0, 0, 60]), np.eye(3))
    ps = [beam] + [
        replace(beam, part="11211", xyz=np.array([x, -24, z]))
        for x, z in [(-120, 50), (120, 50), (40, 10)]
    ]
    pairs = [(0, 1), (0, 2)]
    assert not list(spans(ps[:3], pairs))
    [(root, color)] = list(spans(ps, pairs))
    assert root.xyz.tolist() == [80, -24, 50]
    assert len(list(cover(root, color, 4))) == 15


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="needs meshes")
def test_foliage_keeps_shared_or_non_botanical_tips():
    from pip_engineer.finishes import foliage

    base = Instance("3062b", 288, np.array([0, 0, 0]), np.eye(3))
    tip = replace(base, part="4589", xyz=np.array([0, -24, 0]))
    graph = nx.path_graph(2)
    assert foliage([base, tip], graph)[1].part == "6255"
    assert foliage([base, replace(tip, color=0)], graph)[1].part == "4589"
    assert foliage([base, tip], nx.path_graph(3))[1] is tip


def test_recessed_eye_moves_to_a_nearby_cap_only():
    from pip_engineer.finishes import raise_mark

    eye = replace(part("98138", [0, 0, -16]), section="eye", color=0)
    parts = [
        part("87087", [0, 0, 10]),
        part("6141", [0, 0, -8]),
        eye,
        part("4070", [20, 0, -40]),
        part("98138", [20, 0, -48]),
    ]
    graph = nx.Graph([(0, 1), (1, 2), (3, 4)])
    result = raise_mark(parts, graph)
    assert result[-1].part == "98138" and result[-1].color == 0
    assert result[2].color == 272 and result[4].part == "3023"
    assert len(result) == 6
    parts[-1] = part("98138", [240, 0, -48])
    assert raise_mark(parts, graph) is parts
