"""Independent whole-car and section matching with no provider calls."""

import json
from types import SimpleNamespace

from pip_premium_chatgpt.engine import car_library as library
from pip_premium_chatgpt.engine import coupe_examples as examples
from pip_premium_chatgpt.engine.paths import write_json


def test_fifty_entries_allow_a_region_outside_the_body_finalists():
    obs = {"marks": {"peak": [50, 3]}, "ratios": {"rake": 40, "tire": 0.16}}
    plan = [
        {"id": 2, "section": "Roof and glass"},
        {"id": 3, "section": "Rim and wheel"},
        {"id": 4, "section": "Rear", "source": "inference"},
    ]
    cars = [
        {
            "file": str(i),
            "ratios": {"rake": 40 + (i != 39) * 5, "tire": 0.16 + (i != 12) * 0.02},
            "outline_iou": 0.92 - i * 0.004,
            "marks": {"peak": [50, 3]},
        }
        for i in range(50)
    ]
    specs = {c["file"]: {"layout": "coupe"} for c in cars}
    specs["1"]["layout"] = "passenger"
    choices = library.shortlist(cars, specs, "coupe")
    assert [v["file"] for v in choices] == ["0", "2", "3"]
    ranked = library.regional_rank(obs, plan, cars, specs)
    assert set(ranked) == {"roof", "wheels"}
    assert ranked["roof"]["ranked"][0]["file"] == "39"
    assert ranked["wheels"]["ranked"][0]["file"] == "12"


def test_only_registered_files_and_scoped_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "ROOT", tmp_path)
    path = tmp_path / "examples/cars"
    path.mkdir(parents=True)
    (path / "orphan.lua").write_text("invalid")
    (path / "registered.lua").write_text("test")
    meta = {
        "title": "Hatch",
        "layout": "passenger",
        "technique": "liftgate",
        "sections": {"roof": "bow"},
    }
    write_json(path / "registered.json", meta)
    assert library.registered({}) == {"cars/registered.lua": meta}
    write_json(tmp_path / "search.json", {"observations": {"layout": "coupe", "view": {"yaw": 45}}})
    record = {
        "images": ["body.png"],
        "title": "Primary",
        "technique": "carrier",
        "sections": [
            {
                "ids": [1],
                "region": "hood",
                "image": "hood.png",
                "technique": "hood",
                "lesson": "clips",
            },
            {
                "ids": [2],
                "region": "roof",
                "image": "roof.png",
                "technique": "roof",
                "lesson": "bow",
            },
        ],
    }
    write_json(tmp_path / "coupe-example.json", record)
    monkeypatch.setattr(examples.provider, "image_block", lambda p, _: p.name)
    parts = examples.evidence(tmp_path, focus={1})
    assert "body.png" in parts and "hood.png" in parts and "roof.png" not in parts


def test_reopen_rebuilds_masks_and_keeps_first_study(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import body_study as body

    parent = tmp_path / "body-study"
    base = {"span": 25, "shift": 0, "rake": 44, "back": 68}
    configs = [base, dict(base, haunch="high"), dict(base, rake=48)]
    write_json(parent / "decision.json", {"config": base})
    write_json(
        parent / "search.json",
        {
            "observations": {"layout": "coupe"},
            "trials": [{"error": i, "config": c} for i, c in enumerate(configs)],
        },
    )
    monkeypatch.setattr(body.provider, "spend", lambda _: 0)
    calls = []

    def measure(config, obs, folder):
        calls.append(config)
        write_json(folder / "sections.json", {"config": config})
        return {"config": config, "error": 0}

    def select(d, result, *, path, retry):
        chosen = result["candidates"][2]
        write_json(path / "decision.json", chosen)
        return dict(chosen, method="opus")

    monkeypatch.setattr(body, "measure", measure)
    monkeypatch.setattr(body, "select", select)
    d = SimpleNamespace(path=tmp_path, o=SimpleNamespace(run="trial", cap=2))
    new = body.reopen(d, parent, {"round": 2, "base": "v2"})
    assert calls == configs and parent != new
    assert json.loads((new / "decision.json").read_text())["config"]["rake"] == 48
    assert json.loads((parent / "decision.json").read_text())["config"] == base
    assert (new / "3/sections.json").is_file()


def test_corrupt_preview_is_rebuilt_and_published_atomically(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setattr(library, "CACHE", tmp_path)
    cached = tmp_path / "car-index" / "approved" / "view-1.png"
    cached.parent.mkdir(parents=True)
    cached.touch()
    seen = []

    def draw(*a, **kw):
        seen.append(1)
        return Image.new("RGB", (10, 6), "green")

    monkeypatch.setattr(examples, "render", draw)
    for name in ["first.png", "second.png"]:
        examples._preview(tmp_path, {"cache": "approved"}, [], 1, name)
        with Image.open(tmp_path / name) as photo:
            photo.verify()
    assert seen == [1]


def test_search_does_not_treat_catalog_examples_as_measured_regions():
    hits = {
        "section:portfolio/car-41999-1-brickwith-axles": {"score": 99, "parts": 1},
        "section:vehicle/hood": {"score": 12, "parts": 1},
    }
    search = SimpleNamespace(hits={7: hits})
    assert library.region_ids([{"id": 7, "section": "accent"}], search) == {"hood": [7]}
