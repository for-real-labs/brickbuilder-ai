"""Whole-set discovery, geometry provenance, and offline fallbacks."""

import json
from contextlib import contextmanager
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from pip_agent.examples.premium_library import SetShelf
from pip_premium import agent, omr, whole_sets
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
