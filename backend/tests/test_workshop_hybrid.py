"""Integration checks with offline, deterministic provider responses."""

import json
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import (
    car_library,
    embeddings,
    experience,
    features,
    hybrid,
    notes,
    provider,
    retrieval,
    search_catalog,
    search_queries,
    techniques,
)
from pip_premium_chatgpt.engine.designer import Options
from pip_premium_chatgpt.engine.paths import LIB, write_json


def unit(axis=0):
    v = np.zeros(embeddings.DIMENSIONS, dtype="f")
    v[axis] = 1
    return v


def response(data):
    return SimpleNamespace(status_code=200, json=lambda: data)


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setattr(provider, "LEDGER", tmp_path / "spend.sqlite")
    monkeypatch.setattr(embeddings, "api_key", "fake-key")
    queries = []

    def post(key, texts):
        assert key == "fake-key"
        queries.append(texts)
        return response(
            {
                "model": provider.EMBED_MODEL,
                "usage": {"prompt_tokens": len(texts)},
                "data": [
                    {"index": i, "embedding": unit(int("alt" in texts[i])).tolist()}
                    for i in reversed(range(len(texts)))
                ],
            }
        )

    monkeypatch.setattr(embeddings, "_post", post)
    return queries


def test_catalog_reuses_index_by_content_only_and_never_saves_query(fake, tmp_path):
    first = embeddings.Encoder("one", 0.1, "fake-key", tmp_path)
    out = first.encode(["roof", "alt panel", "roof"], catalog=True)
    assert out["alt panel"][1] == 1 and out["roof"][0] == 1
    first.encode(["private critique"] * 3)
    first.encode(["private critique"])
    second = embeddings.Encoder("two", 0.1, "fake-key", tmp_path)
    second.encode(["alt panel", "changed roof"], catalog=True)
    second.encode(["private critique"])
    assert second.stats == {"cached": 1, "indexed": 1, "queries": 1, "calls": 2}
    assert fake == [
        ["roof", "alt panel"],
        ["private critique"],
        ["changed roof"],
        ["private critique"],
    ]
    assert provider.spend() == 5 * provider.EMBED_RATE
    with sqlite3.connect(first.path) as db:
        assert len(db.execute("SELECT digest FROM vectors").fetchall()) == 3
    for path in (first.path, provider.LEDGER):
        assert all(
            s not in path.read_bytes() for s in [b"private critique", b"fake-key", b"changed roof"]
        )


def test_shared_generation_ceiling_and_untrusted_responses(fake, tmp_path, monkeypatch):
    encoder = embeddings.Encoder("one", 1e-8, "fake-key", tmp_path)
    with pytest.raises(provider.BudgetError):
        encoder.encode(["try"])
    assert not fake
    encoder.cap = 0.1
    monkeypatch.setattr(
        embeddings,
        "_post",
        lambda *_: response(
            {
                "model": provider.EMBED_MODEL,
                "usage": {"prompt_tokens": 1},
                "data": [{"index": 0, "embedding": [float("nan")] * embeddings.DIMENSIONS}],
            }
        ),
    )
    with pytest.raises(provider.ProviderError):
        encoder.encode(["wrong"], catalog=True)
    assert not encoder.memory and provider.calls()[-1]["status"] == "unknown"
    assert provider.spend() == provider.EMBED_RATE
    monkeypatch.setattr(embeddings, "_post", lambda *_: SimpleNamespace(status_code=401))
    with pytest.raises(provider.ProviderError, match="401"):
        encoder.encode(["private"])
    assert provider.spend() == provider.EMBED_RATE


def test_semantic_recall_with_no_literal_overlap_and_600_closer_wrong_mounts():
    original = techniques.library()["matched-bows"]
    catalog = {f"wrong-{i}": {**original, "requires": {"spacing": [i]}} for i in range(600)}
    catalog.update({"target": original, "other": {**original, "mounts": ["woodland"]}})
    docs = list(search_catalog.records(catalog, {}, []))
    ranker = hybrid.Ranker(docs, {d.text: unit() for d in docs})
    query = {"section": "Surface", "detail": "Remove daylight between adjacent panels"}
    hits = ranker.query(query, vector=unit())
    assert not hits["technique:target"]["matches"]
    got = hybrid.methods(hits, catalog, {"coupe"}, {"spacing": False}, {"technique:wrong-0": 100})
    assert [r["id"] for r in got] == ["target"]
    assert hybrid.methods(hits, catalog, {"plumage"}, {}, {}) == []


def test_part_numbers_and_incompatible_measurements():
    cat = techniques.library()
    ranker = hybrid.Ranker(search_catalog.records(cat, {}, []))
    hits = ranker.query({"section": "Rolling stock", "detail": "Use 56908 here"})
    assert hits["technique:large-wheel"]["parts"] == ["56908"]
    for config in [{}, {"diameter": 48}]:
        assert not hybrid.methods(hits, cat, {"coupe"}, config, {})
    assert hybrid.methods(hits, cat, {"coupe"}, {"diameter": 56}, {})[0]["id"] == "large-wheel"


def test_all_registered_methods_can_be_found_in_the_production_index():
    cat = techniques.library()
    ranker = hybrid.Ranker(search_catalog.registered_records())
    for key, item in cat.items():
        hits = ranker.query({"section": item["feature"], "detail": item["shape"]})
        config = {k: vals[0] for k, vals in item.get("requires", {}).items()}
        assert key in [r["id"] for r in hybrid.methods(hits, cat, set(item["mounts"]), config, {})]


def test_bodies_and_regions_use_separate_evidence_before_truncation():
    items = [
        {"file": str(i), "error": 0.08, "outline_iou": 0.90, "marks": {}, "ratios": {"rake": 40}}
        for i in range(60)
    ]
    specs = {r["file"]: {"layout": "coupe"} for r in items}
    specs["3"]["layout"] = "passenger"
    specs["2"]["requires"] = {"rake": [25]}
    specs["2"]["section_fit"] = {"roof": {"requires": {"rake": [25]}}}
    items[4]["outline_iou"] = 0.4
    items[4]["ratios"]["rake"] = 91
    hits = {f"body:{i}": {"score": 1} for i in (2, 3, 4, 58)}
    regions = {f"section:{i}/roof": {"score": 1, "similarity": 0.82} for i in (2, 3, 4, 57)}
    search = SimpleNamespace(hits={0: hits, 1: regions}, history={}, combined=lambda ids: regions)
    short = car_library.shortlist(items, specs, "coupe", search, {"rake": 40})
    assert [x["file"] for x in short] == ["58", "0", "1"]
    plan = [{"section": "upper profile", "id": 1}]
    obs = {"marks": {}, "ratios": {"rake": 40}, "layout": "coupe"}
    ranked = car_library.regional_rank(obs, plan, items, specs, search, {"rake": 40})
    names = [r["file"] for r in ranked["roof"]["ranked"]]
    assert names[0] == "57" and set(names).isdisjoint({"2", "3", "4"})


def job(tmp_path, mode="auto"):
    target = [
        {
            "id": 1,
            "section": "Bonnet",
            "detail": "A continuous surface with 42918",
            "source": "photo",
            "priority": "essential",
        },
        {
            "id": 2,
            "section": "Wheel",
            "detail": "fictional",
            "source": "inference",
            "priority": "optional",
        },
    ]
    write_json(
        tmp_path / "target.json",
        {"vehicle": {"layout": "coupe"}, "features": target, "subject": "Car"},
    )
    return SimpleNamespace(
        path=tmp_path,
        lookup=True,
        feature_plan=None,
        target=target,
        sys="",
        sets=[],
        o=Options("trial", "Car, private prompt", workshop=True, retrieval=mode, cap=2),
    )


def test_live_path_expands_and_vetoes_then_reuses_decision_for_unchanged_critique(
    fake, tmp_path, monkeypatch
):
    d = job(tmp_path)
    calls = []
    docs = list(
        search_catalog.records({"matched-bows": techniques.library()["matched-bows"]}, {}, [])
    )
    monkeypatch.setattr(search_catalog, "registered_records", lambda: docs)
    original = retrieval.Search
    monkeypatch.setattr(retrieval, "Search", lambda *a: original(*a, directory=tmp_path))

    def complete(run, phase, system, messages, **kwargs):
        content = messages[0]["content"][0]["text"]
        assert "private prompt" not in content and "fictional" not in content
        calls.append((phase, kwargs["model"]))
        rows = json.loads(content)
        if system == search_queries.EXPAND:
            return json.dumps(
                {k: ["bonnet edge", "hood bow", "continuous curve"] for k in rows}
            ), "ok"
        assert "matched-bows" not in content and set(rows) == {"1"}
        if "vision" in phase:
            assert "lose the ridge" in content and "42918" in content
            return '{"1":[1,"match the adjacent arcs"]}', "ok"
        return '{"1":[0,"requires different detailing"]}', "ok"

    monkeypatch.setattr(provider, "complete", complete)
    features.refresh(d, "Car")
    assert not techniques.suggestions(d)
    review = {"focus": [1], "checks": [{"id": 1, "observed": "step", "action": "lose the ridge"}]}
    for n in range(2):
        answer = techniques.suggestions(d, review=review, phase=f"vision-{n + 1}")
        assert "matched-bows" in str(answer)
    assert [x[1] for x in calls] == ["sonnet", "opus", "opus"]
    assert d.retrieval.log["stages"]["vision-1"]["expanded"] == 0
    d.retrieval = None
    assert not techniques.suggestions(d)
    assert len(calls) == 3 and d.retrieval is None
    assert len(fake) == 3
    result = notes.describe(tmp_path)
    trace = result["retrieval"]
    assert trace["stages"]["draft"]["opus"]["1"]["id"] is None
    assert trace["stages"]["vision-1"]["opus"]["1"]["reason"] == "match the adjacent arcs"
    assert "fake-key" not in json.dumps(result)
    assert notes.reason_rows(tmp_path, [{"id": "matched-bows"}])[0]["retrieval"]["parts"] == [
        "42918"
    ]


@pytest.mark.parametrize("failure", ["cap", "key", "provider", "bad-output", "fallback"])
def test_sensible_fallback_without_exposing_requests(fake, tmp_path, monkeypatch, failure):
    d = job(tmp_path)
    if failure == "cap":
        d.o.cap = 0.2
    elif failure == "key":
        monkeypatch.setattr(embeddings, "api_key", None)
    elif failure == "fallback":
        write_json(
            tmp_path / "target.json", {"fallback": "No targets", "vehicle": {"layout": "coupe"}}
        )

    def fail(*a, **kw):
        if failure == "provider":
            raise provider.ProviderError("PRIVATE DETAILS")
        assert failure == "bad-output"
        return '{"1":[999,"not allowed"]}', "ok"

    monkeypatch.setattr(provider, "complete", fail)
    monkeypatch.setattr(embeddings, "_post", lambda *_: SimpleNamespace(status_code=401))
    search = retrieval.Search
    monkeypatch.setattr(retrieval, "Search", lambda *a: search(*a, directory=tmp_path))
    features.refresh(d, "Car")
    assert "matched-bows" in str(techniques.suggestions(d))
    assert "PRIVATE DETAILS" not in str(notes.describe(tmp_path))
    if failure in ("cap", "key", "fallback"):
        assert not provider.calls()
    if failure == "fallback":
        assert not (tmp_path / "retrieval.json").exists()


@pytest.mark.parametrize("bad", ['{"1":[-1,"no"]}', '{"1":[2,"oops"]}', '{"1":[true,"yes"]}', "{}"])
def test_chooser_cannot_invent_options(monkeypatch, bad):
    monkeypatch.setattr(provider, "complete", lambda *a, **kw: (bad, "ok"))
    with pytest.raises(ValueError):
        search_queries.choose(
            "run", "phase", {1: ("hood", ["matched-bows"])}, techniques.library(), 0.2
        )


def test_success_memory_excludes_weak_failed_unseen_and_rejected_applications(tmp_path):
    trace = {
        "finished": True,
        "techniques": [
            {"id": "yes", "suggested_for": [1]},
            {"id": "no", "suggested_for": [3]},
            {"id": "unseen"},
        ],
    }
    final = {
        "valid": True,
        "assembly": {"replay_verified": True},
        "body_study": {"preserved": True},
    }
    winner = {"checks": [{"id": i, "status": "match"} for i in (1, 2, 3)]}
    target = {"features": [{"id": 1}, {"id": 2}, {"id": 3, "source": "inference"}]}
    ref = {
        "method": "opus",
        "source": "examples/sample.lua",
        "assembly_replayed": True,
        "sections": [{"file": "other.lua", "region": "nose", "ids": [1]}],
    }
    used = experience.verified(trace, final, winner, target, ref)
    assert used == ["body:sample.lua", "section:other.lua/nose", "technique:yes"]
    measured = {"built": {"rake": 48}, "actual_iou": 0.89, "change_points": -0.5}
    for change, good in [({}, True), ({"preserved": False}, False), ({"change_points": -5}, False)]:
        result = experience.verified(
            trace, {**final, "body_study": {**measured, **change}}, winner, target, ref
        )
        assert ("body:sample.lua" in result) == good
    for change in ({"valid": False}, {"weak_links": [1]}, {"assembly": {}}):
        assert not experience.verified(trace, {**final, **change}, winner, target, ref)
    for n in (1, 1, 2):
        experience.remember("coupe", used, {"started": n, "run": "build"}, tmp_path)
    assert experience.load("coupe", tmp_path) == dict.fromkeys(used, 2)
    assert not experience.load("passenger", tmp_path)
    assert 0 < hybrid.bonus(2) < hybrid.bonus(1000) < 0.035


def test_semantic_catalog_recall_still_respects_subject_and_glass_gates():
    branch = {
        "set": "21318",
        "section": "Maple - Canopy",
        "techniques": "branch foliage",
        "inventory": {"2417": 5},
        "fragment": True,
    }
    hit = {"similarity": 0.8}
    assert features.relevant(branch, "architecture", {"garden"}, set(), hit) > 0
    assert not features.relevant(branch, "car", {"garden"}, set(), hit)
    lattice = {
        "set": "5770",
        "section": "Cabin - Entrance",
        "techniques": "door lattice",
        "inventory": {"60607": 1},
        "fragment": True,
    }
    assert not features.relevant(lattice, "architecture", {"glass"}, {"transparent"}, hit)
    assert (
        features.relevant(lattice, "architecture", {"entry"}, {"60607"}, {"parts": ["60607"]}) > 0
    )


def test_cost_breakdown_excludes_construction_and_repricing(tmp_path):
    write_json(tmp_path / "retrieval.json", {"mode": "hybrid", "scope": "car"})
    write_json(
        tmp_path / "attempt.json",
        {
            "usage": {
                "draft": {"usd": 0.44},
                "search-pick-draft-0": {"usd": 0.002},
                "search-expand-draft-0": {"usd": 0.001},
                "embeddings-queries-1": {"usd": 0.000001},
                "example-selection": {"usd": 0.029},
            }
        },
    )
    result = notes.describe(tmp_path)
    assert result["retrieval"]["cost_usd"] == {
        "technique_selection": 0.002,
        "queries": 0.000001,
        "index": 0,
        "expansion": 0.001,
        "visual_references": 0.029,
    }


def test_numbered_car_parts_and_model_year_are_distinct():
    from pip_premium_chatgpt.engine import coupe_examples

    cars = car_library.registered(coupe_examples.LIBRARY)
    ranker = hybrid.Ranker(search_catalog.records({}, cars, []))
    keys = ranker.query({"section": "Design", "detail": "Need 42918 or 2020"})
    assert keys["body:mustang-2020.lua"]["parts"] == ["42918"]
    assert keys["section:mustang-2020.lua/hood"]["parts"] == ["42918"]


def test_previously_successful_use_only_breaks_a_close_tie():
    rows = [
        {"file": "a", "error": 0.07},
        {"file": "b", "error": 0.07},
        {"file": "c", "error": 0.29},
    ]
    winners = hybrid.references(rows, {}, "body", {"body:b": 1, "body:c": 5000})
    assert [r["file"] for r in winners] == ["b", "a", "c"]
    assert winners[0]["search"]["successes"] == 1


@pytest.mark.parametrize("source", ["photo", "request"])
def test_inspection_searches_each_assembly_and_action_in_mixed_scene(tmp_path, monkeypatch, source):
    from PIL import Image

    from pip_premium_chatgpt.engine import targets
    from pip_premium_chatgpt.engine.designer import Design

    photo = tmp_path / "scene.png"
    Image.new("RGB", (16, 16)).save(photo)
    options = Options(
        "scene",
        "" if source == "photo" else "A boat passing a cabin",
        photos=(str(photo),) if source == "photo" else (),
        workshop=True,
        reference_search=False,
        retrieval="keywords",
    )
    d = Design(options)
    d.path = tmp_path

    def inspect(run, phase, system, messages, **kwargs):
        assert phase == "target" and '"parents"' in system and '"action"' in system
        return json.dumps(
            {
                "subject": "boat",
                "features": [
                    {
                        "section": "slats",
                        "detail": "Thin parallel bands",
                        "family": "architecture",
                        "parents": ["cabin", "siding"],
                        "action": "horizontal boards",
                        "source": source,
                        "priority": "essential",
                    },
                    {"section": "hull", "detail": "Blue", "family": "marine", "source": source},
                ],
            }
        ), "ok"

    monkeypatch.setattr(provider, "complete", inspect)
    monkeypatch.setattr(provider, "spend", lambda run: 0)
    targets.prepare(d)
    assert d.feature_plan["domain"] == "marine"
    assert d.retrieval.log["stages"]["draft"]["hierarchy"] == {"1": 3}
    assert "cabin siding horizontal boards" in d.retrieval.texts[1]
    assert "boards" not in d.retrieval.texts[2]
    key = "reviewed-autumn-lakehouse-walls"
    assert d.retrieval.hits[1]["section:study/" + key]["level"] == 2
    assert key in str(features.blocks(d))
    assert "lesson-autumn-lakehouse-board-siding" in str(techniques.suggestions(d))
    cached = techniques.suggestions(d)
    assert "lesson-autumn-lakehouse-board-siding" in str(cached)
    assert json.loads((tmp_path / "techniques/draft.json").read_text())["shown"][
        "lesson-autumn-lakehouse-board-siding"
    ] == [1]


def test_hierarchy_is_bounded_and_requires_evidence():
    from pip_premium_chatgpt.engine.targets import read_features

    row = {
        "section": "hand",
        "detail": "wrapped around bar",
        "source": "request",
        "family": "Figure",
        "parents": ["human", "arm", "arm", "hidden"],
        "action": "x" * 300,
    }
    valid, guessed, malformed = read_features(
        [row, {**row, "source": "photo"}, {**row, "family": [], "parents": "arm", "action": {}}],
        [],
        [],
    )
    assert valid["parents"] == ["human", "arm"] and len(valid["action"]) == 90
    assert features.plan_domain("unrecognized", [valid]) == "figure"
    for other in (guessed, malformed):
        assert not {"action", "family", "parents"}.intersection(other)
    assert guessed["source"] == "inference"


def test_nested_grip_searches_hand_arm_and_action_without_changing_the_subject(
    tmp_path, monkeypatch
):
    d = job(tmp_path, "keywords")
    d.o.prompt = "Boat with a passenger"
    d.target = [
        {
            "id": 1,
            "section": "hand",
            "detail": "wrapped around a pole",
            "source": "request",
            "family": "figure",
            "parents": ["human", "arm"],
            "action": "gripping",
        },
    ]
    write_json(tmp_path / "target.json", {"subject": "boat", "features": d.target})
    records = [
        search_catalog.Record("section", key, key, "") for key in ("human", "arm", "hand")
    ] + [search_catalog.Record("technique", "hold", "gripping", "")]
    monkeypatch.setattr(search_catalog, "registered_records", lambda: records)
    retrieval.begin(d, "marine")
    hits = d.retrieval.hits[1]
    assert (
        hits["section:hand"]["score"]
        > hits["section:arm"]["score"]
        > hits["section:human"]["score"]
    )
    assert "technique:hold" in hits
    assert d.retrieval.subject == "boat"
    assert d.retrieval.hits[0] == {}


@pytest.mark.parametrize("cut", ["outline", "feature", "first"])
def test_truncated_plan_keeps_search_available(tmp_path, monkeypatch, cut):
    from pip_premium_chatgpt.engine import designer, targets

    rows = [
        {"section": name, "detail": detail, "family": "fauna", "source": "request"}
        for name, detail in [
            ("torso", "A deep chest and narrow waist"),
            ("head", "Long muzzle above the chest"),
            ("hind legs", "Four legs with bent knees"),
            ("tail", "A long raised tail"),
        ]
    ]
    prefix = '{"subject":"standing dog","features":['
    completed = ",".join(map(json.dumps, rows))
    text = {
        "outline": prefix + completed + '],"outlines":[{"points":[',
        "feature": prefix + completed + ',{"section":"unfinished',
        "first": prefix + '{"section":"unfinished',
    }[cut]

    def respond(run, phase, *args, **kwargs):
        assert phase == "target"
        assert kwargs["max_tokens"] == 8000
        assert kwargs["cap"] < 2
        return text, "max_tokens"

    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(provider, "complete", respond)
    options = Options(
        "dog",
        "a dog",
        workshop=True,
        reference_search=False,
        retrieval="hybrid+opus" if cut == "first" else "keywords",
        cap=2,
    )
    design = designer.Design(options)
    design.path = tmp_path
    targets.prepare(design)
    record = json.loads((tmp_path / "target.json").read_text())
    assert design.retrieval.mode == "keywords"
    assert design.retrieval.log["stages"]["draft"]["queries"] > 0
    assert design.o.cap == 2
    if cut == "first":
        assert record["fallback"]
        assert design.target[0]["detail"] == "a dog"
        assert design.retrieval.subject == "a dog"
    else:
        assert "fallback" not in record
        assert record["truncated_after"] == "features"
        assert design.feature_plan["domain"] == "fauna"
        assert [f["section"] for f in design.target] == [r["section"] for r in rows]
        assert "outlines" not in record


@pytest.mark.parametrize("upload", [False, True])
def test_workshop_uses_only_user_images(tmp_path, monkeypatch, upload):
    from PIL import Image

    from pip_premium_chatgpt.engine import designer, targets

    photo = tmp_path / "original.png"
    Image.new("RGB", (32, 32), "blue").save(photo)
    phases = []

    def respond(run, phase, system, messages, **kwargs):
        phases.append(phase)
        assert "photo|subject" not in system
        assert "polygon" not in system
        blocks = messages[0]["content"]
        assert [b["type"] for b in blocks] == (
            ["text", "image"] if upload else ["text"]
        )
        return json.dumps(
            {
                "subject": "shed",
                "selected": [1],
                "outlines": [{"source": "photo", "image": 1}],
                "features": [
                    {
                        "section": "roof",
                        "detail": "blue",
                        "source": "photo" if upload else "subject",
                    }
                ],
            }
        ), "ok"

    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(provider, "complete", respond)
    monkeypatch.setattr(features, "refresh", lambda *args: None)
    # Even a historical configuration with the old flag enabled cannot fetch images.
    d = designer.Design(
        Options(
            "shed",
            "a shed",
            workshop=True,
            reference_search=True,
            photos=(str(photo),) if upload else (),
        )
    )
    d.path = tmp_path
    targets.prepare(d)
    assert phases == ["target"]
    assert "outlines" not in json.loads((tmp_path / "target.json").read_text())
    assert d.target[0]["source"] == ("photo" if upload else "inference")
    assert not d.examples and not targets.examples(d)
    assert not (tmp_path / "reference-search.json").exists()
    if upload:
        assert (tmp_path / "inputs/original-1.png").read_bytes() == photo.read_bytes()


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").is_file(), reason="Needs LDraw colors")
def test_uploaded_car_profile_is_private_to_vehicle_fit(tmp_path, monkeypatch):
    from PIL import Image

    from pip_premium_chatgpt.engine import designer, targets

    photo = tmp_path / "car.png"
    Image.new("RGB", (100, 50), "blue").save(photo)
    d = designer.Design(Options("car", "", workshop=True, photos=(str(photo),)))
    d.path = tmp_path
    trace = {
        "source": "photo",
        "image": 1,
        "yaw": 90,
        "elevation": 0,
        "confidence": "high",
        "points": [[0, 50], [0, 30], [40, 0], [80, 15], [100, 30], [100, 50]],
    }

    def respond(run, phase, system, messages, **kwargs):
        assert "Only for a passenger car or coupe" in system
        return json.dumps(
            {
                "subject": "car",
                "features": [{"section": "roof", "detail": "blue", "source": "photo"}],
                "vehicle": {"layout": "coupe", "source": "photo", "image": 1},
                "outlines": [trace],
            }
        ), "ok"

    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(provider, "complete", respond)
    monkeypatch.setattr(features, "refresh", lambda *args: None)
    targets.prepare(d)
    record = json.loads((tmp_path / "target.json").read_text())
    assert record["outlines"][0]["points"] == trace["points"]
    assert "points" not in str(targets.checklist(d))
