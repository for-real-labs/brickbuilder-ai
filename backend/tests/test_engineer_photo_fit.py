from dataclasses import replace

import numpy as np
import pytest

from pip_engineer import deck_fit, fan_pivot, layout, paired_tips
from pip_engineer.frames import frame
from pip_engineer.surfaces import crossings
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.ldraw import Instance
from pip_premium_chatgpt.engine.paths import LIB


def piece(pid, xyz=(0, 0, 0)):
    return Instance(pid, 272, np.array(xyz), np.eye(3))


def test_clip_keeps_embedded_end_and_fuses_three_courses():
    seat = piece("87087")
    rail = piece("3666", [10, 0, 40])
    [cut] = paired_tips.trim(rail, seat)
    assert cut.part == "3623"
    assert cut.xyz.tolist() == [-20, 0, 40]
    assert paired_tips.trim(replace(rail, xyz=np.array([10.5, 0, 40])), seat) is None
    assert paired_tips.trim(piece("3024", [20, 0, 0]), seat) == []
    stack = [replace(cut, xyz=cut.xyz + [0, i * 8, 0]) for i in range(3)]
    assert paired_tips.fuse(stack)[0].part == "3622"
    stack[-1] = replace(stack[-1], color=15)
    assert paired_tips.fuse(stack) is stack


def test_undirected_duplicates_do_not_remove_the_same_link_twice(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(layout, "geometry", lambda pid: SimpleNamespace(studs=range(8)))
    assert not list(
        layout.islands([piece("3062b", [0, -24, 0]), piece("3460")], [(0, 1), (1, 0)])
    )


def test_deck_moves_only_the_dais():
    code = "F=frame(x=0.5)\nstuds=dais(10,9,0,F)\nput('3005',0,1,5,1,f=F)"
    changed = deck_fit.adjusted(code, (-10, 0))
    assert "dais(10, 9, 0, frame(x=-0.5, z=0.0, parent=F))" in changed
    assert changed.count("f=F") == 1
    assert deck_fit.adjusted(code + "\ndais(6,6,0)", (10, 10)) is None


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
def test_half_stud_phase_determined_from_all_top_seats(tmp_path):
    w = Workshop()
    source = """module('display')
dais(6,6,0,f=frame(-0.5,0,0.5))
module('top')
sheet([(x,z) for x in range(-4,5) for z in range(-3,4)],321,5,layers=2)
"""
    assert deck_fit.offset(instances(w.runner.run(source).build)) == (10, 10)
    folder = tmp_path / "original"
    orig = w.review(source, folder)
    changed, new = deck_fit.retry(w, source, folder, orig)
    assert changed != source and new.guide and not orig.guide
    assert deck_fit.offset(instances(w.runner.run(changed).build)) is None
    assert (folder / "before-grid.py").read_text() == source


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
def test_turntable_ring_facets_match_and_cover_is_clear(sign):
    cap = replace(piece("15068"), matrix=np.array(frame(pitch=90, yaw=-10 * sign)[1]))
    angle = fan_pivot.angles(cap, sign, 18)[0]
    assert angle == pytest.approx(12.5)
    trial = list(fan_pivot.place(cap, sign, angle, 5, 12, 6.5, 321, 0))
    assert [p.part for p in trial[4:6]] == ["3680", "3679"]
    assert not list(crossings(trial))


def test_new_pivot_reuses_only_a_terminal_round_cap():
    parts = [
        piece("3666"),
        piece("4073", [0, -8, 0]),
        piece("4073", [20, -8, 0]),
        piece("4073", [20, -16, 0]),
    ]
    posed = parts[:2] + [
        replace(parts[2], xyz=parts[1].xyz),
        replace(parts[3], xyz=np.array([0, -16, 0])),
    ]
    pairs = [(0, 1), (0, 2), (2, 3)]
    trial, links, dropped = layout.merge_caps(parts, posed, pairs)
    assert dropped == [1] and len(trial) == 3 and links == [(0, 1), (1, 2)]
    assert not layout.merge_caps(parts, posed, pairs + [(1, 3)])[2]


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="requires meshes")
def test_truncated_revision_still_finishes_accepted_model(tmp_path, monkeypatch):
    from PIL import Image

    from pip_engineer import __main__ as engine
    from pip_premium_chatgpt.engine import provider

    photo = tmp_path / "example.png"
    Image.new("RGB", (100, 100), "blue").save(photo)
    monkeypatch.setattr(engine, "RUNS", tmp_path)
    monkeypatch.setattr(provider, "LEDGER", tmp_path / "ledger.db")
    replies = {
        "study": ("Brick #3005", "ok"),
        "design": ("put('3005',4,0,0,0)", "ok"),
        "compare": ("1\nDIFFERENT", "ok"),
        "sculpt-0": ("<<< 1 1", "max_tokens"),
    }
    monkeypatch.setattr(
        provider, "complete", lambda run, phase, *args, **kwargs: replies.pop(phase)
    )
    finished = []
    monkeypatch.setattr(
        engine, "finish_accepted", lambda *args: finished.append(args[-1]["accepted"])
    )
    report = engine.generate([photo], 0.99, 2)
    assert not replies and finished == [0] and "max_tokens" in report["revision_stop"]
    assert (tmp_path / "engineer/model.ldr").is_file()


def test_eye_ornament_must_be_isolated():
    import networkx as nx

    parts = [
        piece("87087"),
        piece("4073"),
        piece("3710"),
        replace(piece("98138", [0, -16, 0]), color=0),
        replace(piece("3023"), section="frame"),
    ]
    graph = nx.path_graph(4)
    assert paired_tips.pendant_eye(parts, graph, 1) == (3, {2, 3})
    graph.add_edge(2, 4)
    assert paired_tips.pendant_eye(parts, graph, 1) == (None, set())


def test_deck_requires_a_separable_paired_hinge():
    import networkx as nx

    from pip_engineer import hinge_deck

    parts = [
        piece("3001"),
        replace(piece("3710", [0, -8, 0]), section="head_hinge"),
        replace(piece("3937", [0, -32, -20]), section="head_hinge"),
        replace(piece("3937", [0, -32, 20]), section="head_hinge"),
    ] + [piece("3023") for _ in range(18)]
    graph = nx.path_graph(len(parts))
    graph.add_edge(1, 3)
    center, surface, removed, mobile, base = hinge_deck.split(parts, graph)
    assert center.tolist() == [0, -8, 0]
    assert surface == 0 and removed == {1} and len(mobile) == 20 and base == 1
    graph.add_edge(0, 4)
    assert hinge_deck.split(parts, graph) is None
