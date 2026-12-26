"""Offline selection, bounded downloads and fallback. Never contact LDraw or a provider in CI."""

from time import monotonic
from types import SimpleNamespace

import httpx
import pytest
from pip_premium import omr, research, subject

MPD = """0 FILE wing.ldr
0 Author: Illustrator
0 !LICENSE CC BY 4.0
1 4 0 0 0 1 0 0 0 1 0 0 0 1 100.dat
"""
KEY = "refs/library/1.mpd"
LINKS = {
    "source_url": omr.HOST + "/omr/sets/34",
    "preview_url": omr.HOST + "/media/omr_models/23/conversions/123-1-thumb.png",
}


@pytest.fixture
def server(monkeypatch):
    response = {"body": MPD, "status": 200, "requests": []}

    def respond(request):
        response["requests"].append(str(request.url))
        assert request.url.host == "library.ldraw.org"
        assert request.headers["accept-encoding"] == "identity"
        if request.url.path.startswith("/omr/sets/"):
            return httpx.Response(200, stream=httpx.ByteStream(
                b'<img src="https://library.ldraw.org/media/omr_models/45/123-1_Bird.png?v=123">'
            ))
        if response["status"] == 408:
            raise httpx.ReadTimeout("offline")
        return httpx.Response(response["status"], stream=httpx.ByteStream(response["body"].encode()),
                              headers={"location": "https://example.org/"})

    client = httpx.Client
    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(httpx, "Client", lambda **opts: client(transport=transport, **opts))
    return response


def fetch(file="123-1.mpd", links=LINKS, timeout=6):
    shelf = SimpleNamespace(presented={KEY: links}, paths={KEY: {"file": file}})
    return omr.fetch(shelf, KEY, MPD, monotonic() + timeout)


def test_verifies_download_and_strips_untrusted_comments(server):
    server["body"] = MPD.replace("0 Author", "0 // Untrusted prose\n0 Author") + "0 FILE own.dat\n2 3 4"
    model, url = fetch()
    assert "100.dat" in model and "Untrusted" not in model and "own.dat" not in model
    assert url == omr.HOST + "/media/omr_models/23/123-1.mpd"
    assert server["requests"] == [url]


def test_alternate_build_uses_exact_filename_and_numeric_media_id(server):
    _, url = fetch("123-1_Bird.mpd")
    assert url == omr.HOST + "/media/omr_models/45/123-1_Bird.mpd"
    assert server["requests"] == [LINKS["source_url"], url]
    assert fetch("123-1_House.mpd") == (MPD, None)


@pytest.mark.parametrize("status", [302, 408, 410, 503])
def test_reference_service_failure_uses_reviewed_local_geometry(server, status):
    server["status"] = status
    assert fetch() == (MPD, None)
    assert len(server["requests"]) == 1


def test_download_limits_and_identity(server, monkeypatch):
    for token in ("100.dat", "wing.ldr", "Illustrator", "CC BY 4.0"):
        server["body"] = MPD.replace(token, "changed")
        assert fetch() == (MPD, None)
    server["body"] = MPD
    monkeypatch.setattr(omr, "MAX_BYTES", len(MPD) - 1)
    assert fetch() == (MPD, None)
    server["requests"].clear()
    assert fetch(timeout=0) == (MPD, None)
    assert fetch("123-1_../../abc.mpd") == (MPD, None)
    assert fetch(links={"source_url": "https://other.invalid/omr/sets/34"}) == (MPD, None)
    assert fetch(links={}) == (MPD, None)
    assert not server["requests"]


def test_rank_specific_section_from_relevant_set_and_skip_unrelated_searches():
    shelf = SimpleNamespace(
        descriptions={"one": "1 Crane", "two": "2 Yellow truck", "three": "3 Tow truck"},
        assemblies={"one#boom.ldr": "lifting boom", "two#main.ldr": "Yellow truck",
                    "three#main.ldr": "Truck with a lifting boom", "three#boom.ldr": "Lifting boom"},
    )
    feature = {"set": "tow truck", "feature": "lifting boom", "parts": "hook"}
    unrelated = {"set": "butterfly", "feature": "wing", "parts": "hinge"}
    assert list(research.select(shelf, [feature, unrelated])) == [(feature, "three", "boom.ldr")]


def test_observer_bounds_untrusted_searches_and_preserves_ordinary_cues():
    valid = {"set": "owl", "feature": "wings", "parts": "hinge clip"}
    cue = dict.fromkeys(subject.FIELDS, "owl")
    cue.update(display="fixed", features=[dict(valid, url="bad"), dict(valid, parts=1), valid, valid])
    block = SimpleNamespace(type="tool_use", name="describe", input=cue)
    assert subject.read_subject(SimpleNamespace(content=[block]))["features"] == [valid]
    for enabled in (False, True):
        schema = subject.observation("owl", research=enabled)["tools"][0]["input_schema"]
        assert ("features" in schema["required"]) is enabled


def test_audit_requires_connected_neighbors_and_keeps_attribution_out_of_geometry():
    from pip_premium import kit, recipes
    from pip_premium.geometry import expand, sections
    from pip_premium.workspace import Workspace

    plan = {"A": {
        "parts": [["100", 4, [0, y, 0], list(kit.I)] for y in (0, -8, -16)],
        "joins": [[1], [0, 2], [1]], "path": KEY, "section": "wing.ldr",
        "set": "123-1", "source": LINKS["source_url"],
    }}
    model = kit.Model()
    model.add(100, 14, 60, 40, 10, kit.rz(90))
    model.add(100, 14, 76, 40, 10, kit.rz(90))
    text = "\n".join(model.groups["main.ldr"])
    assert recipes.coverage(expand(sections(text)), plan) == {"A": 0}
    model.add(100, 14, 84, 40, 10, kit.rz(90))
    text = "\n".join(model.groups["main.ldr"])
    studio = SimpleNamespace(ws=Workspace({KEY: MPD}), published=(text, ""), instructions=text+"\n")
    assert recipes.coverage(expand(sections(text)), plan) == {"A": 2}
    studio.instructions += recipes._credits(studio, [plan["A"]])
    assert LINKS["source_url"] in studio.instructions and "Author: Illustrator" in studio.instructions
    assert "CC BY 4.0" in studio.instructions and len(expand(sections(studio.instructions))) == 3


def test_private_catalog_exposes_only_metadata_and_accepts_only_known_choices(tmp_path):
    from pip_premium.builder_store import BuilderStore

    store = BuilderStore(tmp_path / "A")
    spec = {"feature": "Lorry", "unit": "length", "size": 8, "other_size": 12, "color": 4,
            "other_color": 1, "code": "sensitive-source", "scope": "whole"}
    key = store.save({"spec": spec})
    cards = store.shortlist([{"type": "text", "text": "red lorry"}, {"type": "image"}])
    assert not BuilderStore(tmp_path / "B").shortlist("red lorry")
    with pytest.raises(ValueError, match="unavailable"):
        BuilderStore(tmp_path / "B").load(key)
    request = subject.observation("Empty lorry", builders=cards, research=True)
    assert "sensitive-source" not in str(request)
    options = request["tools"][0]["input_schema"]["properties"]["reuse"]["properties"]
    assert options["id"]["enum"] == [key]
    assert options["scope"]["enum"] == ["whole", "component", "adapt"]
    assert options["size"]["enum"] == ["default", "larger"]


def test_part_queries_use_function_stock_dimensions_and_real_usage():
    from pip_premium.catalog import Catalog

    lib = SimpleNamespace(colors={4: ("Red", (255, 0, 0)), 1: ("Blue", (0, 0, 255))},
                          titles={"1.dat": "Car Mudguard", "2.dat": "Tile  2 x  4", "3.dat": "Tile 1 x 2",
                                  "4.dat": "Windscreen  2 x  6", "5.dat": "Minifig Red Head",
                                  "6.dat": "Car Mudguard", "7.dat": "Technic Axle  7", "8.dat": "Technic Axle 11"})
    catalog = Catalog(lib)
    stock = {"1": [1], "2": [4], "3": [4], "4": [1], "6": [4]}
    assert next(iter(catalog.search("front glass", 4, stock))) == "4.dat"
    assert next(iter(catalog.search("smooth 4x2", 4, stock))) == "2.dat"
    assert catalog.search("red wheel arch", 4, stock) == {"6.dat": "Car Mudguard"}
    assert next(iter(catalog.search("fender", 2, stock, [{"part": "6"}]))) == "6.dat"
    assert next(iter(catalog.search("Technic axle 7", 2))) == "7.dat"
    assert not catalog.search("7", 8, stock)


def test_subassembly_name_ranks_ahead_of_the_parent_set_title():
    from pip_premium.catalog import blueprint_score, tokens

    words = tokens("Ferrari engine hood")
    title = tokens("Ferrari with hood and engine")
    named = blueprint_score(words, {"engine", "hood"}, {"vent"}, title)
    unrelated = blueprint_score(words, {"mirror"}, {"mirror", "side"}, title)
    assert named > unrelated == 0


def test_planning_does_not_truncate_distinct_systems_and_deduplicates_queries():
    features = [{"set": "owl", "feature": str(n), "parts": "feather", "brief": "paired"} for n in range(20)]
    data = dict.fromkeys(subject.FIELDS, "observed")
    data.update(display="fixed", architecture="axes", features=[*features, features[0]])
    block = SimpleNamespace(name="describe", type="tool_use", input=data)
    cues = subject.read_subject(SimpleNamespace(content=[block]))
    assert cues["architecture"] == "axes" and cues["features"] == features
    assert "maxItems" not in subject.observation("owl", research=True)["tools"][0]["input_schema"]["properties"]["features"]


def test_technical_search_ranks_local_construction_and_diversifies_set_families():
    shelf = SimpleNamespace(
        paths={
            "a": {"file": "11-1.mpd", "sections": {"top.ldr": None, "cab.ldr": None}},
            "b": {"file": "21-1_variant.mpd", "sections": {"top.ldr": None, "seat.ldr": None}},
            "c": {"file": "21-1_alternate.mpd", "sections": {"top.ldr": None, "seat.ldr": None}},
            "d": {"file": "31-1.mpd", "sections": {"top.ldr": None, "seat.ldr": None}},
        },
        descriptions={"a": "excavator", "b": "race car", "c": "roadster", "d": "truck"},
        assemblies={
            "a#cab.ldr": "Excavator with a bucket, seat and steering wheel",
            "b#top.ldr": "Bucket seat cockpit and steering wheel",
            "b#seat.ldr": "Car seat built with plates and a curved back",
            "c#seat.ldr": "Car seat using a bracket and tiles",
            "d#seat.ldr": "Cab seat mounted on plates",
        },
    )
    feature = {
        "set": "car interior",
        "feature": "bucket seat cockpit",
        "parts": "plates, seat, steering wheel",
    }
    ranked = list(research.select(shelf, [feature], per_feature=5, require_technique=True))
    assert ranked[0][2] == "seat.ldr"
    assert sum(key in ("b", "c") for _, key, _ in ranked) == 1
    assert all(section != "top.ldr" for _, _, section in ranked)
    assert any(key == "d" for _, key, _ in ranked)
    # The original broad search still has access to the complete designs.
    assert any(section == "top.ldr" for _, _, section in research.select(shelf, [feature], per_feature=5))


def test_technical_search_uses_sibling_hardware_for_unfamiliar_compounds():
    shelf = SimpleNamespace(
        descriptions={"road": "road building", "house": "fire station", "castle": "medieval fortress"},
        assemblies={
            "road#drum.ldr": "Front roller assembly built with an axle and two bushes",
            "house#door.ldr": "Roller door assembly with an axle and bushes",
            "castle#gate.ldr": "Gate with tiles, clips and a hinge",
        },
    )
    feed = {"set": "tape machine", "feature": "magnetic tape roller", "parts": "clip plate"}
    drive = {"set": "tape drive", "feature": "drive shaft", "parts": "axle bush"}
    # An adjacent mechanism identifies the hardware. The door has similar
    # parts but uses the requested noun as a modifier.
    found = list(research.select(shelf, iter([feed, drive]), per_feature=5, require_technique=True))
    assert [key for feature, key, _ in found if feature == feed] == ["road"]
    assert not list(research.select(shelf, [feed], require_technique=True))
    unknown = {"set": "tape machine", "feature": "magnetic gate", "parts": "hinge tile"}
    assert not list(research.select(shelf, [unknown], require_technique=True))
    assert list(research.select(shelf, [unknown])) == [(unknown, "castle", "gate.ldr")]


def test_technical_search_rewards_adjacent_terms_and_keeps_related_partial_matches():
    shelf = SimpleNamespace(
        descriptions={"a": "fishing boat", "b": "fishing boat", "c": "fishing boat"},
        assemblies={
            "a#arm.ldr": "Arm support with a hinge",
            "b#arm.ldr": "Support arm with a hinge",
            "c#cabin.ldr": "Cabin built from panels",
        },
    )
    arm = {"set": "fishing boat", "feature": "support arm", "parts": "hinge"}
    cabin = {"set": "fishing boat", "feature": "tinted cabin", "parts": "glass"}
    assert list(research.select(shelf, [arm, cabin], require_technique=True)) == [
        (arm, "b", "arm.ldr"),
        (cabin, "c", "cabin.ldr"),
    ]


def test_technical_search_prefers_confirmed_hardware_and_related_local_components():
    shelf = SimpleNamespace(
        descriptions={"a": "freight train", "b": "rover", "c": "garden"},
        assemblies={
            "a#car wheels.ldr": "Train car wheels with a pin and axle",
            "b#road.ldr": "Front wheels with a tire, axle and pin",
            "b#cab.ldr": "Windscreen with a hinged frame",
            "b#fender.ldr": "Mudguard with a curved slope",
            "c#back.ldr": "Rear trunk covered in decorative tiles",
        },
    )
    wheel = {"set": "car wheels", "feature": "low profile wheel", "parts": "wheel tyre axle pin"}
    front = {"set": "cab", "feature": "windscreen", "parts": "hinge"}
    arch = {"set": "car", "feature": "mudguard", "parts": "curved slope"}
    chain = {"set": "animal trunk", "feature": "segmented trunk", "parts": "joint plate"}
    found = list(research.select(shelf, iter([wheel, front, arch, chain]), require_technique=True))
    assert (wheel, "b", "road.ldr") in found
    assert all(f != chain for f, _, _ in found)
    assert list(research.select(shelf, [chain])) == [(chain, "c", "back.ldr")]


def test_technical_search_counts_neighboring_components_once_per_heading():
    shelf = SimpleNamespace(
        descriptions={"a": "kit", "b": "kit"},
        assemblies={
            "a#left.ldr": "Roller with a clip",
            "a#1.ldr": "Wheel with a tyre",
            "a#2.ldr": "Wheel with a tyre",
            "a#3.ldr": "Wheel with a tyre",
            "b#right.ldr": "Roller with a clip",
            "b#4.ldr": "Wheel with a tyre",
            "b#5.ldr": "Belt with a hinge",
        },
    )
    roller = {"set": "kit", "feature": "roller", "parts": "clip"}
    wheel = {"set": "kit", "feature": "wheel", "parts": "tyre"}
    belt = {"set": "kit", "feature": "belt", "parts": "hinge"}
    assert next(research.select(shelf, [roller], require_technique=True))[1] == "a"
    assert next(research.select(shelf, [roller, wheel, belt], require_technique=True))[1] == "b"


def test_connection_index_checks_the_packaged_shelf_and_ignores_stale_copies(tmp_path):
    from pip_agent.examples.premium_library import ARCHIVE, SetShelf
    from pip_premium.candidate import connections

    rows = connections._library()
    assert {row[2] for row in rows} == {"rim-tyre", "axle", "pin", "bar-clip"}
    shelf = SetShelf(None)
    for path, ordinal, _, a, b, mounted, size in rows:
        assert 0 < ordinal < len(shelf.paths[path]["sections"])
        assert a and b and 2 <= size <= 160 and mounted in (0, 1)
    assert not list(connections._read(ARCHIVE, tmp_path / "missing"))
    other = tmp_path / "archive.zip"
    other.write_bytes(b"new edition")
    assert not list(connections._read(other, ARCHIVE.with_name("connections.csv")))


def test_pair_requests_require_the_joint_itself():
    from pip_premium.candidate import connections

    def need(feature, parts):
        return connections.request({"feature": feature, "parts": parts})

    assert not need("smooth panel", "hinge plate, clip, bar")
    assert not need("segmented casing", "round plate")
    pivot = need("segmented arm", "round plate, ball joint, axle")
    assert pivot.matches(["bar-clip"], ["Clip", "Bar"])
    assert not pivot.matches(["stud"], ["Clip", "Round Plate"])
    assert not pivot.matches(["axle"], ["Axle", "Brick with axlehole"])
    gear = need("drive gears", "tooth gear, axle")
    assert not gear.matches(["axle"], ["Bush", "Axle"])
    assert not gear.matches(["stud"], ["Gear", "Stud"])
    assert gear.matches(["axle"], ["Gear", "Axle"])
    assert need("cast wheel", "tire wheel").matches(["rim-tyre"], ["Tyre", "Rim"])


def test_local_contact_view_uses_only_direct_neighbors_in_the_source_frame():
    from pip_premium.candidate.studies import _local_grip

    source = ["not connected", "axle", "further", "gear", "support", "bush"]
    measured = [
        {"sourceIndex": 3, "contacts": {1: ["axle"]}},
        {"sourceIndex": 1, "contacts": {0: ["axle"], 2: ["axle"], 3: ["axle"]}},
        {"sourceIndex": 4, "contacts": {1: ["axle"], 4: ["stud"]}},
        {"sourceIndex": 5, "contacts": {1: ["axle"]}},
        {"sourceIndex": 2, "contacts": {2: ["stud"]}},
    ]
    assert _local_grip(source, measured, (0, 1)) == ["gear", "axle", "support", "bush"]


def test_synonym_search_uses_a_related_feature_only_with_local_hardware_and_a_literal_cue():
    shelf = SimpleNamespace(
        descriptions={"brake": "chassis", "sensor": "machine", "toy": "figure"},
        assemblies={
            "brake#rotor.ldr": "Brake disc with a wedge belt on an axle.",
            "sensor#gauge.ldr": "Temperature panel with a slope and dial.",
            "toy#block.ldr": "Panel with a slope and a round stud.",
        },
    )
    reading = {"set": "cabinet", "feature": "temperature disc", "parts": "slope wedge"}
    dial = {"set": "cabinet", "feature": "control dial", "parts": "tile"}

    def best(other):
        return next(research.select(shelf, [reading, other], require_technique=True))[1]

    # With just one occurrence apiece the sparse-phrase filter takes precedence.
    assert best(dial) == "brake"
    shelf.assemblies["toy#stand.ldr"] = "Rack for a disc."
    shelf.assemblies["toy#tea.ldr"] = "Temperature sticker."
    assert best(dict(dial, set="machine")) == "brake"
    assert best(dial) == "sensor"
    shelf.assemblies["sensor#gauge.ldr"] = "Temperature panel with a dial."
    assert best(dial) == "brake"
    shelf.assemblies["sensor#gauge.ldr"] = "Round panel with a slope and a dial."
    assert best(dial) == "brake"
