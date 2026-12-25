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
        assemblies={"a#eye.ldr": "Robot with a large eye", "b#wing.ldr": "Wing with large jet engine",
                    "c#wing.ldr": "Bird wing with tapered layered feathers on hinge and wedge plates"},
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


@pytest.mark.parametrize("row", [
    "1 16 1 0 0 1 0 0 0 1 0 0 0 1 3.dat",
    "1 16 0 0 0 -1 0 0 0 1 0 0 0 1 3.dat",
    "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3.dat",
    "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3.dat\n2 24 0 0 0 1 1 1",
])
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
