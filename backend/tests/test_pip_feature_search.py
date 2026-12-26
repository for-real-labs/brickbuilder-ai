"""Local section evidence. The search must never consult private builds or label files."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from pip_agent.examples.premium_library import SetShelf
from pip_agent.ldraw import default_library_dir
from pip_premium import evidence, refinement
from pip_premium.feature_search import Index, Query, Search
from pip_premium.geometry import Library, Piece
from pip_premium.part_choices import Identities
from pip_premium.tools import Studio


def test_analogy_beats_title_and_does_not_force_a_match():
    shelf = SimpleNamespace(
        descriptions={"a": "New robot dinosaur", "b": "Cargo plane", "c": "Raven perched on a tree"},
        assemblies={
            "a#eye.ldr": "Robot with a large eye",
            "b#wing.ldr": "Wing with large jet engine",
            "c#wing.ldr": "Bird wing with tapered layered feathers on hinge and wedge plates",
        },
    )
    index = Index(shelf)
    query = Query("feather wing", "robin bird", "tapered feather hinge")
    assert index.rank(query)[0][1] == "c"
    assert not index.rank(Query("unspecified"))
    assert index.rank(Query("wing", "airplane", "jet engine"))[0][1] == "b"


def test_packaged_candidates_are_private_until_selected():
    events = []
    shelf = SetShelf(lambda *args: events.append(args))
    key = next(iter(shelf.paths))
    data = shelf.read(key)
    assert "0 FILE" in data and not events and not shelf.presented
    with pytest.raises(KeyError):
        shelf.read("index.json")
    assert shelf.load(key) == data and len(events) == 1


@pytest.mark.parametrize(
    "row",
    [
        "1 16 1 0 0 1 0 0 0 1 0 0 0 1 3.dat",
        "1 16 0 0 0 -1 0 0 0 1 0 0 0 1 3.dat",
        "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3.dat",
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3.dat\n2 24 0 0 0 1 1 1",
    ],
)
def test_only_trusted_identity_redirects_are_bidirectional(tmp_path, row):
    titles = {"1.dat": "~Moved to 3", "2.dat": "=Plate", "3.dat": "Plate"}
    lib = SimpleNamespace(titles=titles, files={name: tmp_path / name for name in titles})
    lib.files["1.dat"].write_text("0 ~Moved to 3\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3.dat")
    lib.files["2.dat"].write_text(row)
    resolver = Identities(lib, {"1": [4], "2": [0]})
    part = Piece("3.dat", 4, np.ones(3), np.eye(3))
    assert resolver.resolve(part).name == "1.dat"
    part.color = 0
    assert resolver.resolve(part) is part
    assert Identities(lib, {"3": [4]}).resolve(Piece("1.dat", 4, part.xyz, part.rotation)).name == "3.dat"


@pytest.mark.skipif(not (default_library_dir() / "parts/3023b.dat").exists(), reason="Installed LDraw")
def test_full_archive_connected_local_excerpt_and_same_color_alias():
    studio = Studio(Library(default_library_dir()), {}, {}, SetShelf(None))
    refinement.prepare(studio, {})
    search = Search(studio)
    query = Query("seat backrest", "sports car", "curved slope seat", 5)
    hits = search.find(query)
    assert len(hits) == 5 and not studio.shelf.presented
    sample = evidence.excerpt(studio, hits[0], query, search.stock)
    assert len(sample["rows"]) <= 6 and sample["rows"][0][4]
    assert len(json.dumps(sample)) < 3000
    assert search.ids.canonical("4073") == "6141"


def test_part_index_finds_actual_nested_hardware_without_reading_comments():
    from pip_premium.section_parts import index_model, related

    row = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 "
    text = "\n".join(
        [
            "0 FILE box.ldr",
            "0 // Decorative flowers",
            row + "brace.ldr",
            row + "brace.ldr",
            "0 FILE brace.ldr",
            row + "clip.dat",
            row.replace("1 16", "1 47") + "plate.dat",
        ]
    )

    def terms(name):
        return {name.split(".")[0]}

    (assembly,) = list(index_model(text, terms, {"47"}))
    assert assembly[0:2] == ("box.ldr", 4)
    assert assembly[2] == {"clip": 2, "plate": 2, "transparent": 2}
    index = {"clip": {"A": (16, 4), "B": (10, 5)}, "transparent": {"A": (16, 2)}}
    assert list(related(index, {"clip", "transparent"})) == ["A"]


def test_spanning_members_and_glazed_rooms_are_distinct_from_solid_blocks():
    from pip_premium.openings import score

    lo = np.array([[0, 30, 0], [120, 30, 0], [0, 0, 0]])
    hi = np.array([[20, 136, 20], [140, 136, 20], [140, 30, 20]])
    assert score({"portal"}, [], None, lo, hi) > 0
    assert score({"arch", "mudguard"}, [], None, lo, hi) == 0
    hi[0, 0] = 120
    assert score({"gantry"}, [], None, lo, hi) < 0
    lib = SimpleNamespace(colors={44: ("Trans_Blue", ())})
    parts = [SimpleNamespace(color=code) for code in (0, 44, 0)]
    low = np.array([[0, 0, 0], [0, 10, 0], [0, 60, 0]])
    high = np.array([[60, 10, 60], [60, 60, 60], [60, 70, 60]])
    assert score({"skylight"}, parts, lib, low, high) > score({"skylight"}, parts[:2], lib, low[:2], high[:2])


def test_parent_mate_uses_the_section_frame_and_measured_joints(monkeypatch):
    import pip_premium.feature_search as module

    name = "body.ldr"
    child = "insert.ldr"
    mat = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
    part = Piece("3005.dat", 4, np.zeros(3), np.eye(3))
    root = Piece(child, 16, np.array([20, 8, 20]), mat)
    support = Piece("3004.dat", 1, np.array([20, 32, 20]), mat)
    hit = SimpleNamespace(section=child, key="one", parts=[part], bounds=[[-10, 0, -10], [10, 24, 10]])
    search = module.Search.__new__(module.Search)
    search._groups = lambda _: {name: [root, support], child: [part]}
    search.studio = SimpleNamespace(
        profiles=SimpleNamespace(wheels=SimpleNamespace(resolve=lambda p: p)),
        lib=SimpleNamespace(titles={"3004.dat": "Brick"}),
    )
    search.ids = SimpleNamespace(resolve=lambda p: p)

    def joints(peers, profiles, sites):
        assert np.allclose(peers[1].xyz, [0, 24, 0]) and np.allclose(peers[1].rotation, np.eye(3))
        sites[0, 1] = {(0, 24, 0)}
        return [{1: {(0, -1, 0)}}, {0: {(0, 1, 0)}}]

    monkeypatch.setattr(module, "contacts", joints)
    section, mates = search.parent_joints(hit)
    assert section == name and mates[0][0] == 0 and mates[0][3] == [(0, 24, 0)]
    root.rotation = np.diag([-1, 1, 1])
    assert search.parent_joints(hit) == ("", [])


@pytest.mark.parametrize("failed", [True, False])
def test_planner_sees_all_renderable_options_and_builders_only_get_selected_studies(monkeypatch, failed):
    import base64
    from io import BytesIO
    from unittest.mock import Mock

    from PIL import Image

    search = Mock(stock={})
    studio = Mock()
    studio.shelf.descriptions = {str(i): f"{i} model" for i in range(5)}
    studio.ws.read.return_value = "0 Author: Reference artist"
    hits = [
        SimpleNamespace(
            key=str(i),
            section=f"piece{i}.ldr",
            parts=[i],
            bounds=[[0, 0, 0], [80, 8, 20]],
            description=f"shape {i}",
            gaps={},
            summary=dict,
        )
        for i in range(5)
    ]
    search.find.return_value = hits
    search.rejected = {}
    monkeypatch.setattr(evidence, "Search", lambda _: search)

    def render(lib, parts, **kwargs):
        if failed and not parts[0]:
            raise ValueError("unrenderable mesh")
        return Image.new("RGB", (320, 240))

    monkeypatch.setattr(evidence, "render", render)
    monkeypatch.setattr(
        evidence, "excerpt", lambda studio, hit, *args: {"observed_mates": [], "source": hit.section}
    )
    session = Mock()
    question = Mock()
    question.model_dump.return_value = {"feature": "scalloped edges"}
    index, options, previews = evidence.shortlist(session, studio, [question, question])
    assert len(previews) == 2 and len(options) == 5 - int(failed)
    assert f"#{len(options)} shape 4" in previews[0]["text"]
    assert ("shape 0" not in previews[0]["text"]) is failed
    with Image.open(BytesIO(base64.b64decode(previews[1]["source"]["data"]))) as board:
        assert board.width == 144 * len(options) and board.width * board.height <= 540 * 150
    with Image.open(BytesIO(base64.b64decode(options[len(options)][2]["source"]["data"]))) as full:
        assert full.size == (320, 240)
    studio.load_reference.assert_not_called()
    last = len(options)
    plan = SimpleNamespace(modules=[SimpleNamespace(studies=[last, 16]), SimpleNamespace(studies=[last])])
    examples, credits = evidence.select(session, studio, index, options, plan)
    studio.load_reference.assert_called_once_with("4")
    assert list(examples) == [last] and examples[last][0]["source"] == "piece4.ldr"
    assert "piece4.ldr" in credits and "piece1.ldr" not in credits and "Reference artist" in credits


def test_an_uncaptioned_mechanism_can_be_found_by_two_requested_elements_alone():
    shelf = SimpleNamespace(
        descriptions={"x": "Factory", "y": "Cottage"},
        assemblies={"x#motor.ldr": "Feed system", "y#door.ldr": "Entrance"},
    )
    index = Index(shelf)
    motor = ("x", "motor.ldr")
    parts = {"hinge": {motor: (10, 3), ("y", "door.ldr"): (8, 2)}, "turntable": {motor: (10, 1)}}
    query = Query("adjustable tablet holder", "writing desk", "turntable hinge")
    assert not index.rank(query)
    assert [row[1] for row in index.rank(query, parts)] == ["x"]


def test_curved_glazing_requires_shape_and_transparency_on_the_same_piece():
    from pip_premium.feature_search import geometry_score

    query = Query("visor", technique="transparent curved dome")
    lib = SimpleNamespace(
        titles={"1.dat": "Round dome", "2.dat": "Flat panel"},
        colors={47: ("Trans_Clear", ()), 4: ("Red", ())},
    )
    bounds = np.array([[0, 0, 0], [80, 20, 60]])
    dome, panel = [Piece(name, color, np.zeros(3), np.eye(3)) for name, color in (("1.dat", 47), ("2.dat", 4))]
    shaped = geometry_score(lib, query, [dome, panel], bounds)
    dome.color, panel.color = panel.color, dome.color
    assert geometry_score(lib, query, [dome, panel], bounds) < shaped


def test_inventory_and_donor_analogies_do_not_leak_into_local_mechanism_search():
    from pip_premium.feature_search import contextualize, detail_terms

    query = Query("inspection window", "visible meshed gears", "gears on shafts like a watch")
    restored = contextualize(query, "An aircraft.\nUse only items for a sports car")
    assert restored.subject == "visible meshed gears aircraft"
    assert "gear" in detail_terms(restored)
    assert not detail_terms(Query("recess", "gear housing", "slope like a gear"))
    shelf = SimpleNamespace(
        descriptions={"a": "Furniture", "b": "Cottage"},
        assemblies={"a#desk.ldr": "Lift assembly", "b#pane.ldr": "Window"},
    )
    index = Index(shelf)
    ref = ("a", "desk.ldr")
    assert ref not in [r[1:3] for r in index.rank(query)]
    assert ref in [r[1:3] for r in index.rank(query, {"gear": {ref: (12, 3)}})]


def test_shape_scoring_recognizes_compounds_and_ignores_directional_side():
    from pip_premium.feature_search import geometry_score

    lib = SimpleNamespace(titles={"1.dat": "Mudguard", "2.dat": "Panel"}, colors={})
    cover, panel = [Piece(name, 4, np.zeros(3), np.eye(3)) for name in lib.titles]
    bounds = np.array([[0, 0, 0], [80, 20, 60]])

    def score(label, part):
        return geometry_score(lib, Query(label), [part] * 4, bounds)

    assert score("Wheel Arches", cover) == score("wheel-arch", cover) > score("wheel arch", panel)
    assert score("side intake", panel) == score("intake", panel) < score("side wall", panel)


def test_two_coordinated_parts_keep_the_unfamiliar_one_in_search():
    shelf = SimpleNamespace(
        descriptions={"a": "Skylight", "b": "Cathedral"},
        assemblies={"a#skylight.ldr": "Skylight", "b#window.ldr": "Window"},
    )
    index = Index(shelf)
    query = Query("skylight and window", "vaulted ceiling", "sloped panels")
    assert {row[1] for row in index.rank(query)} == {"a", "b"}
