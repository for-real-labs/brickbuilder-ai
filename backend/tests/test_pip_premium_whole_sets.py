"""Whole-set discovery, geometry provenance, and offline fallbacks."""

import csv
import json
from contextlib import contextmanager
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from zipfile import ZipFile

import httpx
import pytest
from PIL import Image

from pip_agent.examples.premium_library import SetShelf
from pip_premium import agent, omr, set_parts, systems, whole_models, whole_sets
from pip_premium.tools import Studio
from scripts import build_premium_set_index as builder

PROMPT = "A blue sports car, 8 studs wide"


def numbers(text):
    return [row["number"] for row in whole_sets.find(text)]


def test_whole_set_search_uses_theme_inventory_scale_and_prompt():
    assert numbers(PROMPT)[:2] == ["76902-1", "76920-1"]
    assert numbers("a blue eight-stud-wide supercar") == numbers(PROMPT)
    assert not set(numbers("a blue sports car, 6 studs wide")) & set(numbers(PROMPT))
    assert numbers("a red sports car, 8 studs wide") != numbers(PROMPT)
    assert numbers("a blue 8-stud-wide model") == []
    assert numbers("set #76902") == ["76902-1"]
    assert numbers("21006-1") == ["21006-1"]
    assert numbers("The white house in washington dc")[:2] == ["21006-1", "21054-1"]
    assert any("fire" in r["name"].lower() for r in whole_sets.find("red fire truck"))
    assert any("butterfly" in r["name"].lower() for r in whole_sets.find("blue butterfly"))
    rows, _ = whole_sets._index()
    blocked = (Path(builder.__file__).with_name("omr-excluded-examples.txt").read_text().splitlines())
    assert not {s.split("-")[0] for s in blocked} & {r["number"].split("-")[0] for r in rows}


def test_index_uses_latest_inventory_without_spares_or_transparent_accents(monkeypatch):
    def item(key, color, qty, spare="False"):
        return {"inventory_id": key, "part_num": "29119", "quantity": qty, "color_id": color, "is_spare": spare}

    row = {"theme_id": "1", "num_parts": "30", "name": "Example", "year": "2020", "img_url": "https://other.example/a.jpg"}
    data = {
        "themes": [{"id": "1", "name": "Transport"}],
        "colors": [{"id": "1", "name": "Blue", "is_trans": "False"}, {"id": "2", "name": "Glass", "is_trans": "True"}],
        "sets": [dict(row, set_num=n) for n in ("111-1", "112-2")],
        "inventories": [
            {"set_num": "111-1", "id": "2", "version": "10"}, {"set_num": "111-1", "id": "1", "version": "9"},
            {"set_num": "112-2", "id": "3", "version": "1"},
        ],
        "inventory_parts": [item("1", "1", "1"), item("2", "1", "3"), item("2", "1", "1", "True"),
                            item("2", "2", "4"), item("3", "1", "1")],
    }
    monkeypatch.setattr(builder, "read_rows", lambda rows: rows)
    entry, = builder.build(data, {"112"})["sets"]
    assert entry["palette"] == {"Blue": 3} and entry["parts"] == {"29119": 7}
    assert entry["photo"] is None and entry["number"] == "111-1"


@pytest.fixture
def offline(tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr(whole_sets, "_photo", lambda *_: None)
    monkeypatch.setattr(omr, "fetch", lambda shelf, key, text, deadline: (text, None))
    session = agent.Session(None, tmp_path, Decimal(4), lambda k, v: events.append((k, v)))
    studio = Studio(SimpleNamespace(titles={}, colors={}), {}, {}, SetShelf(session.on_event))
    return session, studio, events


def test_complete_models_enter_context_with_accurate_provenance(offline):
    session, studio, events = offline
    context = whole_sets.augment(session, studio, PROMPT)
    assert context[0] == {"type": "text", "text": PROMPT}
    evidence = json.loads((session.directory / "whole_sets.json").read_text())
    assert [row["ldraw"]["number"] for row in evidence] == ["75892-1", "77262-1", "75878-1"]
    for row in evidence:
        ref = row["ldraw"]
        assert not row["image_loaded"]
        assert ref["match"] == "related" and ref["number"] != row["number"]
        assert ref["download"] is None and ref["inline"]
        raw = studio.ws.read(ref["path"])
        assert "0 !LICENSE" in raw and "0 Author:" in raw
        assert any(block["text"].endswith(raw) for block in context)
        assert studio.extract_ref(ref["path"])["count"] == ref["placements"]
    assert any(k == "example_selection" and len(v.get("whole_sets", [])) == 3 for k, v in events)
    assert not studio.ws.files.get("model.mpd")


def test_exact_match_stays_complete_in_workspace_even_when_expensive(offline):
    session, studio, _ = offline
    session.limit = Decimal("0.35")
    context = whole_sets.augment(session, studio, "set 21006")
    row, = json.loads((session.directory / "whole_sets.json").read_text())
    meta = row["ldraw"]
    assert meta["match"] == "exact" and meta["number"] == row["number"]
    assert meta["placements"] == 556 and meta["sections"] == 11
    assert not meta["inline"] and meta["path"] in str(context)
    assert "0 FILE 21006" in studio.ws.read(meta["path"])
    assert "0 FILE 21006" not in str(context)
    with pytest.raises(ValueError, match="read.only"):
        studio.use_blueprint("wheel", meta["path"])


def test_system_inventory_follows_named_component_and_avoids_ambiguous_titles(offline):
    session, studio, _ = offline
    whole_sets.augment(session, studio, "blue sports car")
    features = [
        {"set": "coupe car", "feature": "Lift-off roof and glazing", "parts": "windscreen curved panel tile"},
        {"set": "supercar engine", "feature": "Fastback rear deck and louvres", "parts": "slope curved grille tile"},
        {"set": "supercar", "feature": "Front bumper, intakes and splitter", "parts": "bracket grille tile wedge"},
    ]
    studio.ws.references["refs/stock.json"] = "{}"
    workshop = systems.prepare(session, studio, features, None)
    roof, deck = workshop.examples[1], workshop.examples[2]
    assert roof["inventory"]["number"] == "77262-1" and "roof" in roof["section"]
    # The museum name also matches 'louvres'. A car deck from outside the
    # primary references remains eligible even with whole-model context.
    assert "deck" in deck["section"] and deck["inventory"]["number"] != "21024-1"
    assert deck["path"] not in {s["path"] for s in studio.whole_sources}
    assert "front bumper" in workshop.examples[3]["section"]


def test_inventory_without_a_model_or_photo_reaches_part_selection(offline, monkeypatch):
    session, studio, _ = offline
    monkeypatch.setattr(whole_models, "load", lambda *_: {})
    studio.lib.titles.update({
        "3385.dat": "Car Base 6 x 12", "15068.dat": "Slope Brick Curved",
        "65632.dat": "Windscreen 6 x 6", "12.dat": "Windscreen 6 x 6", "13.dat": "Car Base 4 x 6",
    })
    stock = {"65632": [47], "12": [47], "13": [4]}
    studio.ws.references["refs/stock.json"] = json.dumps(stock)
    prompt = "set 76920"
    assert "65632" not in whole_sets.find(prompt)[0]["parts"]
    context = whole_sets.augment(session, studio, prompt)
    assert "find_set_parts" in studio.actions
    info, = json.loads((session.directory / "whole_sets.json").read_text())
    assert not info["image_loaded"] and "ldraw" not in info
    path = info["inventory"]["path"]
    data = studio.ws.read(path)
    rows = list(csv.DictReader(data.splitlines()))
    assert len(rows) == 122 and sum(int(r["Qty"]) for r in rows) == 347
    assert "15068pr0087,272,Dark Blue,2,15068.dat" in data
    assert "65632,1095,Trans-Black,1,65632.dat" in data
    assert any(data in block["text"] for block in context)
    with pytest.raises(ValueError, match="read.only"):
        studio.ws.write(path, "")

    # Equal semantic scores favor reference evidence. Other stocked candidates remain eligible.
    hits = studio.search_parts_semantic("windshield")
    assert list(hits) == ["65632.dat", "12.dat"]
    assert "76920-1 (1x Trans-Black)" in hits["65632.dat"]
    assert next(iter(studio.search_parts_semantic("12"))) == "12.dat"
    assert "3385.dat" not in studio.search_parts_semantic("chassis")
    assert "13.dat" in studio.search_parts_semantic("chassis")
    assert studio.find_set_parts("chassis")["3385.dat"]["stock_colors"] == []
    assert studio.find_set_parts("65632")["65632.dat"]["stock_colors"] == [47]
    assert json.loads(studio.ws.read("refs/stock.json")) == stock
    task = {"feature": "Front glass", "parts": "windscreen"}
    suggestions = systems.Workshop(session, studio, [task], {}).studies()[1]["stocked"]
    assert "76920-1" in suggestions["65632.dat"] and "12.dat" in suggestions


def test_inventory_pack_covers_the_index_and_works_without_inline_space(offline):
    session, studio, _ = offline
    with ZipFile(set_parts.ARCHIVE) as archive:
        assert set(archive.namelist()) == {"colors.json"} | {r["number"] + ".json" for r in whole_sets._index()[0]}
    session.limit = Decimal("0.35")
    context = whole_sets.augment(session, studio, "set 76920")
    info, = json.loads((session.directory / "whole_sets.json").read_text())
    original, related = info["inventory"], info["ldraw"]["inventory"]
    assert original["number"] == "76920-1" and related["number"] == "77262-1"
    assert not original["inline"] and original["path"] in str(context)
    assert studio.ws.read(original["path"]) != studio.ws.read(related["path"])
    assert "65632,1095,Trans-Black,1" in studio.ws.read(original["path"])


def test_ambiguous_title_keeps_the_skate_inventory_without_a_roller_coaster(offline):
    session, studio, _ = offline
    studio.lib.titles.update({"56145.dat": "Wheel Rim", "44309.dat": "Tyre"})
    studio.ws.references["refs/stock.json"] = json.dumps({"56145": [82], "44309": [0]})
    whole_sets.augment(session, studio, "set 31148")
    info, = json.loads((session.directory / "whole_sets.json").read_text())
    assert info["inventory"]["number"] == "31148-1"
    assert "ldraw" not in info and not studio.whole_sources
    assert "31148-1 (4x White)" in studio.find_set_parts("56145")["56145.dat"]["reference"]
    assert "31148-1 (4x Bright Pink)" in studio.search_parts_semantic("tire")["44309.dat"]


def test_component_inventories_stay_scoped_to_their_system(offline, monkeypatch):
    session, studio, _ = offline
    studio.lib.titles.update({"65632.dat": "Windscreen 6 x 6", "12.dat": "Windscreen 6 x 6"})
    studio.ws.references["refs/stock.json"] = json.dumps({"65632": [47], "12": [47]})
    whole_sets.augment(session, studio, "set 21006")
    features = [{"feature": key, "parts": "windscreen"} for key in ("Glass", "Frame")]
    examples = {str(i): {"feature": f["feature"], "set": number, "parts": [], "section": "example.ldr", "download": None}
                for i, (f, number) in enumerate(zip(features, ("76920-1_Alternate", "21006-1")), 1)}
    monkeypatch.setattr(systems.research, "collect", lambda *_: examples)
    workshop = systems.prepare(session, studio, features, None)
    tasks = workshop.studies()
    assert tasks[1]["reference"]["set"] == "76920-1_Alternate"
    assert tasks[1]["reference"]["inventory"]["number"] == "76920-1"
    assert "76920-1" in tasks[1]["stocked"]["65632.dat"]
    assert "76920-1" not in tasks[2]["stocked"]["65632.dat"]
    assert studio.find_set_parts("windscreen", system=1)
    assert not studio.find_set_parts("windscreen", system=2)
    assert "76920-1" in studio.search_parts_semantic("windscreen", system=1)["65632.dat"]
    assert "76920-1" not in studio.search_parts_semantic("windscreen")["65632.dat"]


def test_missing_parts_archive_keeps_the_catalog_and_geometry(offline, monkeypatch):
    session, studio, _ = offline
    monkeypatch.setattr(set_parts, "ARCHIVE", session.directory / "missing.zip")
    whole_sets.augment(session, studio, "set 21006")
    info, = json.loads((session.directory / "whole_sets.json").read_text())
    assert "inventory" not in info and info["parts"] and info["ldraw"]["match"] == "exact"
    assert "find_set_parts" not in studio.actions
    assert not studio.find_set_parts("plate")


def test_inventory_pack_is_reproducible_and_filters_excluded_sets(tmp_path, monkeypatch):
    rows = [{"set_num": number, "inventory": [["123", 4, 1]]} for number in ("111-1", "112-2")]
    monkeypatch.setattr(builder, "build_catalog", lambda files, imported_at: iter(rows))
    monkeypatch.setattr(builder, "read_rows", lambda file: [{"id": "4", "name": "Red"}])
    for path in [tmp_path / "a.zip", tmp_path / "b.zip"]:
        assert builder.write_parts({"colors": None}, {"111-1"}, path) == 1
        with ZipFile(path) as archive:
            assert archive.namelist() == ["colors.json", "111-1.json"]
            assert json.loads(archive.read("111-1.json")) == [["123", 4, 1]]
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()


def test_skips_personal_libraries_photos_and_missing_catalog(offline, monkeypatch):
    session, studio, _ = offline
    prompt = [{"type": "text", "text": PROMPT}, {"type": "image"}]
    assert whole_sets.augment(session, studio, prompt) is prompt
    with monkeypatch.context() as patch:
        patch.setattr(studio, "shelf", None)
        assert whole_sets.augment(session, studio, PROMPT) == PROMPT
    monkeypatch.setattr(whole_sets, "_index", missing)
    assert whole_sets.augment(session, studio, PROMPT) == PROMPT
    assert not (session.directory / "whole_sets.json").exists()


def missing():
    raise FileNotFoundError


def test_photo_accepts_real_catalog_png_fails_closed_on_unsafe_or_invalid_data(monkeypatch):
    buffer = BytesIO()
    Image.new("RGBA", (640, 480)).save(buffer, "PNG")
    data = [buffer.getvalue(), b"bogus", bytes(6_000_001), None]

    @contextmanager
    def stream(method, url, **kwargs):
        assert method == "GET" and url == "https://cdn.rebrickable.com/media/sets/123-1/42.jpg"
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        raw = data.pop(0)
        if raw is None:
            raise httpx.ReadTimeout("offline")
        yield httpx.Response(200, stream=httpx.ByteStream(raw), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "stream", stream)
    row = {"number": "123-1", "photo": "42"}
    deadline = monotonic() + 5
    assert whole_sets._photo(dict(row, photo="../../file"), deadline) is None
    assert whole_sets._photo(dict(row, number="//host"), deadline) is None
    assert whole_sets._photo(row, monotonic() - 1) is None
    assert whole_sets._photo(row, deadline)["source"]["media_type"] == "image/jpeg"
    for _ in range(3):
        assert whole_sets._photo(row, deadline) is None
    assert not data
