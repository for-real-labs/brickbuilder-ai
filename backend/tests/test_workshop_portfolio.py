"""Exercise real registries, prompts, archived evidence and physical replay offline."""

import json
from collections import Counter
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from pip_premium_chatgpt.engine import (
    build,
    designer,
    features,
    hybrid,
    ldraw,
    notes,
    physical,
    portfolio,
    sandbox,
    search_catalog,
    techniques,
)
from pip_premium_chatgpt.engine import catalog as stock
from pip_premium_chatgpt.engine.paths import LIB, REF, write_json
from scripts.register_workshop_study import fingerprint, register

HAS_LIBRARY = pytest.mark.skipif(not (LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")


def design(tmp_path, subject, heading, detail):
    d = designer.Design(designer.Options("portfolio", subject, workshop=True, retrieval="keywords"))
    d.path = tmp_path
    d.target = [
        {"id": 1, "section": heading, "detail": detail, "source": "photo", "priority": "essential"}
    ]
    write_json(tmp_path / "target.json", {"subject": subject, "features": d.target})
    features.refresh(d, subject)
    return d


def test_premium_only_searches_reviewed_portfolio_entries():
    catalog = portfolio.catalog()
    assert not (REF / "portfolio/standard.zip").exists()
    assert {row["kind"] for row in catalog.values()} == {"model", "section", "lesson"}
    assert {row["book"] for row in catalog.values()} == {
        brief.with_suffix(".zip").name for brief in (REF / "portfolio").glob("reviewed-*.json")
    }
    assert not any(key.startswith(("recipe-", "worked-", "style-")) for key in techniques.choices())
    rows = search_catalog.registered_records()
    assert {r.id for r in rows if r.kind != "technique"} == {
        portfolio.document(row) for row in catalog.values() if row["kind"] in ("model", "section")
    }
    assert len(rows) == len({r.id for r in rows})
    ranker = hybrid.Ranker(rows)
    choices = techniques.choices()
    misses = []
    for key, row in catalog.items():
        assert row["author"] and row["license"] and row["source"] and row["how"].strip()
        hit = ranker.query({"section": row["feature"], "detail": row["shape"]})
        if row["kind"] == "lesson":
            item = choices[key]
            assert item["advisory"] and key not in techniques.library()
            found = hybrid.methods(hit, choices, set(item["mounts"]), {}, {})
            if key not in {v["id"] for v in found}:
                misses.append(key)
            assert row["studies"] and all(
                catalog[j].get("count") or catalog[j].get("source_count") for j in row["studies"]
            )
        else:
            assert portfolio.document(row) in hit
    assert not misses


def test_old_car_and_set_examples_do_not_enter_generation(tmp_path):
    from pip_premium_chatgpt.engine import opportunities, premium_studies, study_edits

    d = design(tmp_path, "Ford Mustang 2020", "hood", "hinge and raised wings")
    assert not d.refs and not d.sets
    assert not premium_studies.evidence(d)
    assert study_edits.candidate(d) is None
    donors = {row["key"].split(":")[0] for row in opportunities.catalog()}
    assert donors and donors <= study_edits.sources().keys()
    assert not donors.intersection(premium_studies.CARS)
    assert all("reviewed-" + name in portfolio.catalog() for name in study_edits.sources())


def test_all_searchable_studies_use_the_canonical_brickwith_inventory():
    available = stock.db("available")
    for row in search_catalog.registered_records():
        assert set(row.parts) <= available.keys(), row.id

    def check(key, lines):
        counts = Counter()
        for line in lines:
            color, _, _, filename = ldraw.read1(line)
            number = filename.removesuffix(".dat")
            assert str(color) in available.get(number, {}), (key, number, color)
            counts[number] += 1
        return counts

    for path in (REF / "portfolio").glob("*.zip"):
        with ZipFile(path) as book:
            for key, row in json.loads(book.read("index.json")).items():
                assert set(row.get("parts_list", ())) <= available.keys()
                if "count" in row:
                    data = json.loads(book.read(key + ".json"))
                    counts = check(key, data["placements"])
                    assert counts.keys() == set(row["parts"]), key


def test_archive_images_and_subassemblies_refer_to_real_placements():
    for path in sorted((REF / "portfolio").glob("*.zip")):
        with ZipFile(path) as book:
            rows = json.loads(book.read("index.json"))
            for key, row in rows.items():
                if row["kind"] == "lesson":
                    continue
                if row.get("visual_only"):
                    assert row["source_count"] > 0 and key + ".json" not in book.namelist()
                    with Image.open(BytesIO(book.read(key + ".webp"))) as image:
                        image.verify()
                    continue
                sample = json.loads(book.read(key + ".json"))
                assert len(sample["placements"]) == row["count"] > 0
                assert sample["sample"] and max(sample["sample"]) < row["count"]
                assert {x[0] for x in sample["studs_index_xyz_normal"]} <= set(sample["sample"])
                with Image.open(BytesIO(book.read(key + ".webp"))) as image:
                    image.verify()
                if row.get("sections_only"):
                    assert row["host_replay_verified"] and row["parent"] == path.stem
                    assert row["parent"] not in rows
                    assert row["parent"] + ".json" not in book.namelist()
                elif "parent" in row:
                    assert row["parent"] in rows


@pytest.mark.parametrize(
    "subject,heading,detail,section,expected",
    [
        (
            "brown lakehouse",
            "front door",
            "gold diamond lattice",
            "reviewed-autumn-lakehouse-door",
            "diamond-lattice",
        ),
        (
            "A-frame mountain cabin",
            "glazed gable",
            "triangular glass facade",
            "reviewed-mountain-a-frame-glass",
            "glazed-gable",
        ),
        (
            "layered fir tree",
            "branches",
            "dense evergreen leaf tiers",
            "reviewed-fir-layered-crown",
            "layered-canopy",
        ),
        (
            "perched toucan",
            "eyes",
            "natural flush pupils without a gap",
            "reviewed-toco-toucan-eyes",
            "flush-eye",
        ),
        (
            "peacock",
            "fan",
            "radial flower eyespots",
            "reviewed-display-peacock-fan",
            "display-plumes",
        ),
        (
            "ring-necked pheasant",
            "tail",
            "long barred trailing feather",
            "reviewed-ring-necked-pheasant-tail",
            "trailing-tail",
        ),
    ],
)
def test_sections_and_techniques_reach_designer_and_notes(
    tmp_path, subject, heading, detail, section, expected
):
    d = design(tmp_path, subject, heading, detail)
    methods = techniques.suggestions(d)
    plan = d.feature_plan["studies"]
    assert section in {s["id"] for s in plan["sections"]}
    content = features.blocks(d) + methods
    text = "\n".join(b.get("text", "") for b in content)
    assert expected in text and section in text
    assert any(b.get("type") == "image" and b.path.name == section + ".webp" for b in content)
    record = notes.describe(tmp_path)
    assert record["construction_studies"] == plan
    assert expected in record["offered"]["draft"]
    assert not record.get("techniques")


def test_generic_and_wrong_family_matches_cannot_take_over(tmp_path):
    d = design(tmp_path, "bird", "wing", "folded feathers")
    assert not d.feature_plan["studies"].get("model")
    assert "driver" not in str(d.feature_plan["studies"])
    other = design(tmp_path / "other", "lakehouse", "front", "front wall and porch")
    assert not any("car-" in s["id"] for s in other.feature_plan["studies"]["sections"])
    assert not any("car-" in str(v) for v in other.feature_plan["studies"].values())
    assert "style-wheels" not in str(techniques.suggestions(other))
    assert techniques.applied(["style-roof-gable"], "-- @technique style-roof-gable | Listed") == []


def test_review_can_find_a_different_study_and_preserve_its_reason(tmp_path):
    d = design(tmp_path, "dragon", "wings", "raised")
    techniques.suggestions(d)
    review = {
        "focus": [1],
        "checks": [
            {
                "id": 1,
                "observed": "Missing lower jaw and teeth",
                "action": "Fit the jaw pivot and teeth to the face",
            }
        ],
    }
    techniques.suggestions(d, review=review, phase="vision-1")
    record = notes.describe(tmp_path)
    assert "reviewed-medieval-dragon-31161-wings" in str(record["construction_studies"])
    assert "reviewed-medieval-dragon-31161-face" in str(record["revision_studies"]["vision-1"])


def test_executed_methods_are_reported_by_the_real_sandbox():
    methods = []
    sandbox.interpret(
        'face(0,0,0,"R",0,"framedEye",0,191,322)\n'
        'woodland(0,0,0,60,"fir",nil,19,70,"layered")\n'
        "gable(-13,-14,8,26,28,58,72,19,28,{glass=true})",
        methods=methods,
    )
    assert set(methods) >= {
        "flush-eye",
        "layered-canopy",
        "glazed-gable",
        "hinged-gable",
        "branch-canopy",
    }
    assert "slender-canopy" not in methods


@HAS_LIBRARY
@pytest.mark.parametrize(
    "path", sorted((REF / "portfolio").glob("reviewed-*.json")), ids=lambda p: p.stem
)
def test_each_reviewed_build_replays_and_sections_are_exact(path):
    brief = json.loads(path.read_text())
    with ZipFile(path.with_suffix(".zip")) as book:
        if brief.get("sections_only"):
            index = json.loads(book.read("index.json"))
            assert path.stem not in index and brief["sections"]
            for section in brief["sections"]:
                key = path.stem + "-" + section["id"]
                assert index[key]["host_ordered_sha256"] == brief["ordered_sha256"]
                selected = json.loads(book.read(key + ".json"))["placements"]
                assert len(selected) == len(set(section["placements"]))
                pieces = [
                    ldraw.Instance(name[:-4], color, xyz, matrix)
                    for color, xyz, matrix, name in map(ldraw.read1, selected)
                ]
                assert fingerprint(pieces, ordered=True) == section["ordered_sha256"]
            return
        lines = json.loads(book.read(path.stem + ".json"))["placements"]
        for section in brief["sections"]:
            selected = json.loads(book.read(path.stem + "-" + section["id"] + ".json"))
            assert selected["placements"] == [lines[i - 1] for i in section["placements"]]
    parts = []
    for line in lines:
        color, xyz, matrix, key = ldraw.read1(line)
        parts.append(ldraw.Instance(key[:-4], color, xyz, matrix))
    assert fingerprint(parts) == brief["placement_sha256"]
    assert fingerprint(parts, ordered=True) == brief["ordered_sha256"]
    report, _, order, _ = physical.analyze(parts)
    assert report["valid"] and report["exportable"] and not report["weak_links"]
    assert report["assembly"]["replay_verified"] and len(order) == len(parts)
    experimental, _, sequence, _ = physical.analyze(parts, backfill=True)
    assert experimental == report and sequence == order


@HAS_LIBRARY
def test_small_bird_crown_is_level_and_keeps_the_requested_green():
    plan = build.Plan(sandbox.interpret("roundedHead(0,0,0,288,4,28,15,484,false)"))
    parts, sources = plan.compile()
    assert len(parts) == len(sources)
    cap = [p for p in parts if p.part == "7126"]
    assert len(cap) == 6 and {(p.color, p.xyz[1]) for p in cap} == {(288, -112)}
    assert sum(p.part == "98138pz0" and p.color == 0 for p in parts) == 2


@HAS_LIBRARY
def test_teal_peacock_supports_stay_connected_when_a_finish_is_missing():
    from pip_premium_chatgpt.engine import repair

    draft = repair.construct("""
        local neck = keelFrame(0,0,10,1,321,272,3,321)
        section("feet")
        talons(-2,1,0,14,14)
        talons(1,1,0,14,14)
        section("body")
        mantle(-1,4,15,"L",321,3,272)
        mantle(0,4,15,"R",321,3,272)
        bib(0,8,15,1)
        crown(0,7,neck,1,15,14,3,1,272)
        plumes(0,0,10,5,3,22,27,5,27,321)
    """, repair=False)
    assert draft.ready() and draft.report["assembly"]["replay_verified"]
    assert not draft.report["weak_links"]
    assert all(str(p.color) in stock.db("available")[p.part] for p in draft.parts)
    assert sum(p.part == "87747" and p.section == "feet" for p in draft.parts) == 4


def test_study_refuses_wrong_build_or_unsafe_id(tmp_path):
    brief = {
        "id": "test",
        "domain": "bird",
        "title": "Bird",
        "shape": "Round",
        "lesson": "Check",
        "author": "Test",
        "license": "MIT",
        "placement_sha256": "different",
    }
    with pytest.raises(ValueError, match="differs"):
        register([], brief, directory=tmp_path)
    with pytest.raises(ValueError, match="slug"):
        register([], {**brief, "id": "../other"}, directory=tmp_path)
    assert not list(tmp_path.iterdir())


def test_part_numbers_find_the_studied_section_and_measured_method(tmp_path):
    d = design(
        tmp_path, "brown lakehouse", "wood cladding", "Use 30136 to suggest horizontal boards"
    )
    plan = d.feature_plan["studies"]
    assert "reviewed-autumn-lakehouse-walls" in str(plan)
    prompts = techniques.suggestions(d)
    assert "lesson-autumn-lakehouse-board-siding" in str(prompts)
    assert "30136" in d.retrieval.hits[1]["technique:lesson-autumn-lakehouse-board-siding"]["parts"]
    assert hybrid.part_numbers("98138p0y, 3069b, 30136") == {"98138p0y", "3069b", "30136"}
    assert features.subject("A colorful beetle") == "insect"
    assert features.subject("Volkswagen Beetle") == "car"


def test_all_learned_part_ids_come_from_their_supporting_section():
    catalog = portfolio.catalog()
    measured = [r for r in catalog.values() if r["kind"] == "lesson"]
    assert len(measured) >= 8
    for row in measured:
        assert set(row["parts_list"]) <= set(catalog[row["source"]]["parts"])
        assert techniques.choices()[row["id"]]["advisory"]


def test_specialized_openings_stay_with_their_host_and_context_is_not_a_section(tmp_path):
    for key, scope in [
        ("lesson-display-peacock-floral-eyespot", "bird"),
        ("lesson-medieval-dragon-31161-fan-trim", "fauna"),
    ]:
        row = techniques.choices()[key]
        assert not hybrid.compatible(row, {"study-architecture"}, {})
        assert hybrid.compatible(row, {"study-" + scope}, {})
    d = design(tmp_path, "lakehouse", "front door", "tall glazed door below a shallow roof")
    offered = str(techniques.suggestions(d))
    assert "lesson-display-peacock" not in offered and "lesson-medieval-dragon" not in offered
    assert "roof" not in d.feature_plan["studies"]["sections"][0]["id"]
    other = design(
        tmp_path / "other", "glass mountain cabin", "conifers", "Fir trees behind the roof"
    )
    assert "frame-roof" not in str(other.feature_plan["studies"])


def test_linked_methods_compare_close_fits_only_for_review():
    base, alt = "curved-bill", "lesson-perched-toucan-wedge-bill"
    catalog = techniques.choices()
    assert catalog[alt]["variant_of"] == base
    assert "four-stud-wide" in catalog[alt]["how"]
    hits = {
        "technique:" + k: {"score": s, "matches": ["bill", "tapered"]}
        for k, s in ((base, 0.9), (alt, 0.85))
    }
    mounts = {"nature", "study-bird"}
    assert [r["id"] for r in hybrid.methods(hits, catalog, mounts, {}, {})] == [base]
    pair = hybrid.methods(hits, catalog, mounts, {}, {}, compare=True)
    assert [r["id"] for r in pair] == [base, alt] and pair[1]["alternative_to"] == base
    assert len(hybrid.methods(hits, catalog, {"nature"}, {}, {}, compare=True)) == 1
    hits["technique:" + alt]["score"] = 0.2
    assert len(hybrid.methods(hits, catalog, mounts, {}, {}, compare=True)) == 1


def test_linked_sections_reach_the_designer_and_notes_only_on_a_relevant_review(tmp_path):
    from types import SimpleNamespace

    base, alt = "reviewed-toco-toucan-bill", "reviewed-perched-toucan-bill"
    target = [{"id": 1, "section": "bill", "detail": "beak"}]
    hits = {
        "section:study/" + key: {"score": 0.92, "matches": ["bill", "beak"]} for key in (base, alt)
    }
    search = SimpleNamespace(subject="bird", hits={1: hits})
    first = portfolio.select("bird", target, search)
    assert len(first["sections"]) == 1
    review = portfolio.select("bird", target, search, {1: {"observed": "blunt beak"}})
    assert {r["id"] for r in review["sections"]} == {base, alt}
    assert review["sections"][1]["search"]["alternative_to"] == review["sections"][0]["id"]
    blocks = portfolio.blocks(SimpleNamespace(path=tmp_path), {1}, review)
    assert len([b for b in blocks if b.get("type") == "image"]) == 2
    assert "Compare fit and choose one" in str(blocks)


def test_reject_unknown_and_recursive_variants():
    from scripts.register_workshop_study import variant

    for original in ("missing-original", "reviewed-perched-toucan-bill", "reviewed-toco-toucan"):
        with pytest.raises(ValueError):
            variant(
                {"variant_of": original, "use_when": "a taper is needed"}, "section", "bird", "new"
            )


@pytest.mark.parametrize(
    "subject",
    [
        "human",
        "humanoid robot",
        "person",
        "people",
        "seated fisherman",
        "angler",
        "basketball player",
        "astronaut",
        "guitarist",
        "head",
        "body",
        "feet",
        "hand",
    ],
)
def test_figure_prompts_and_isolated_anatomy(subject):
    assert features.subject(subject) == "figure"


@pytest.mark.parametrize(
    "subject, domain",
    [
        ("car body", "car"),
        ("bird feet", "bird"),
        ("chair arm", "household"),
        ("clock hands", ""),
        ("foot bridge", "bridge"),
        ("boat with a fisherman", "marine"),
    ],
)
def test_ambiguous_anatomy_keeps_the_host_domain(subject, domain):
    assert features.subject(subject) == domain


@HAS_LIBRARY
def test_local_keywords_reach_designer_without_fishing_terms(tmp_path, monkeypatch):
    # A small registration fixture exercises indexing, not the shape of a real figure.
    source = tmp_path / "fixture.ldr"
    source.write_text("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
    parts = ldraw.load(source)
    brief = {
        "id": "test-angler",
        "domain": "figure",
        "title": "Fisherman",
        "shape": "seated",
        "keywords": ["human"],
        "author": "Test",
        "license": "MIT",
        "lesson": "Test fixture",
        "placement_sha256": fingerprint(parts),
        "ordered_sha256": fingerprint(parts, ordered=True),
        "sections": [],
    }
    for name in ("head", "torso", "foot", "hand"):
        aliases = {"3001": ["handle support"]} if name == "hand" else {}
        cues = ["grip"] if name == "hand" else []
        brief["sections"].append(
            {
                "id": name,
                "feature": name,
                "keywords": cues,
                "lesson": "Placement fixture",
                "placements": [1],
                "part_keywords": aliases,
                "techniques": [
                    {
                        "id": name,
                        "feature": name,
                        "shape": "compact",
                        "how": "Test placement",
                        "benefit": name + " fixture",
                        "parts": ["3001"],
                        "keywords": cues,
                        "part_keywords": aliases,
                    }
                ],
            }
        )
    directory = tmp_path / "portfolio"
    register(parts, brief, directory=directory)
    # Exercise this temporary registration independently of other figure donors.
    monkeypatch.setattr(portfolio, "REF", tmp_path)
    portfolio.catalog.cache_clear()
    techniques.choices.cache_clear()
    try:
        for subject, query, section in [
            ("humanoid", "face", "head"),
            ("human", "body", "torso"),
            ("astronaut", "feet", "foot"),
            ("basketball player", "hands", "hand"),
            ("guitarist", "grasping", "hand"),
            ("person", "handle support", "hand"),
        ]:
            d = design(tmp_path / subject, subject, query, "")
            plan = d.feature_plan["studies"]
            if subject in {"humanoid", "human", "person"}:
                assert plan["model"]["title"] == "Fisherman"
            assert [s["id"] for s in plan["sections"]] == ["reviewed-test-angler-" + section]
            assert "reviewed-test-angler-" + section in str(features.blocks(d))
            assert "lesson-test-angler-" + section in str(techniques.suggestions(d))
        other = design(tmp_path / "other", "bird", "feet", "")
        assert "test-angler" not in str(features.blocks(other) + techniques.suggestions(other))
    finally:
        portfolio.catalog.cache_clear()
        techniques.choices.cache_clear()


def test_part_aliases_are_scoped_and_bounded():
    from pip_premium_chatgpt.engine.study_keywords import expanded

    assert expanded("car", {}, "body", []) == "body"
    assert expanded("figure", {"keywords": ["foot", "Foot"]}, "foot", []) == "foot feet"
    for invalid in [
        {"keywords": "grip"},
        {"keywords": [""]},
        {"part_keywords": {"9999": ["handle"]}},
        {"keywords": ["x" * 81]},
        {"part_keywords": {"3001": [True]}},
    ]:
        with pytest.raises(ValueError):
            expanded("figure", invalid, "hand", ["3001"])


def test_fisherman_matches_validated_source_and_measured_sections(tmp_path, monkeypatch):
    path = REF / "portfolio/reviewed-waters-edge.json"
    brief = json.loads(path.read_text())
    parts = ldraw.load(REF.parents[1] / "tests/fixtures/waters-edge-r22.ldr")
    assert len(parts) == 516
    assert fingerprint(parts) == brief["placement_sha256"]
    assert fingerprint(parts, ordered=True) == brief["ordered_sha256"]
    catalog = portfolio.catalog()
    available = stock.db("available")
    assert len(brief["sections"]) == 16
    assert sum(len(s["techniques"]) for s in brief["sections"]) == 16
    assert "visual-waters-edge" not in catalog
    assert catalog[path.stem]["replay_verified"]
    for section in [None, *brief["sections"]]:
        key = path.stem + ("-" + section["id"] if section else "")
        row = catalog[key]
        selected = [parts[i - 1] for i in section["placements"]] if section else parts
        assert row["count"] == len(selected)
        assert not row.get("visual_only")
        with ZipFile(path.with_suffix(".zip")) as book:
            measured = json.loads(book.read(key + ".json"))
        assert measured["placements"] == [part.line() for part in selected]
        if key.endswith("-seated-figure"):
            assert len(selected) == 148 and 510 in section["placements"]
        assert set(row["parts"]) == {
            p.part for p in selected if str(p.color) in available.get(p.part, {})
        }
        if section:
            for method in section["techniques"]:
                entry = techniques.choices()["lesson-waters-edge-" + method["id"]]
                assert entry["advisory"] and entry["studies"] == [key]
                assert "assembly unverified" not in entry["how"]
    monkeypatch.setattr(physical, "analyze", lambda _: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="ordering"):
        register(parts[::-1], brief, directory=tmp_path)


@HAS_LIBRARY
def test_visual_registration_requires_no_physical_profiles(tmp_path, monkeypatch):
    path = REF / "portfolio/reviewed-waters-edge.json"
    brief = json.loads(path.read_text())
    parts = ldraw.load(REF.parents[1] / "tests/fixtures/waters-edge-r22.ldr")
    brief["mode"] = "visual"
    monkeypatch.setattr(physical, "analyze", lambda _: pytest.fail("unexpected replay"))
    register(parts, brief, directory=tmp_path)
    name = "visual-" + brief["id"]
    assert fingerprint(ldraw.load(tmp_path / f"{name}.ldr"), ordered=True) == brief["ordered_sha256"]
    with ZipFile(tmp_path / f"{name}.zip") as book:
        rows = json.loads(book.read("index.json"))
        assert len(rows) == 33 and rows[name]["source_count"] == 516
        assert all(r["visual_only"] and not r["replay_verified"] for r in rows.values())
        assert name + ".json" not in book.namelist()


@pytest.mark.parametrize(
    "subject,query,section",
    [
        ("android", "elbow", "elbow"),
        ("small mech", "shoulder sockets", "shoulders"),
        ("robot skeleton", "pelvis", "hips"),
        ("human", "head", "neck"),
        ("person", "knee", "knee"),
        ("character", "hands", "grip"),
        ("humanoid", "body", "waist"),
        ("android", "feet", "ankle"),
    ],
)
def test_frame_reaches_designer(tmp_path, subject, query, section):
    d = design(tmp_path, subject, query, "")
    assert d.feature_plan["domain"] == "figure"
    studies = d.feature_plan["studies"]
    assert studies["model"]["id"] == "reviewed-ultimate-human-frame"
    assert "reviewed-ultimate-human-frame-" + section in str(features.blocks(d))
    assert "lesson-ultimate-human-frame-" + section in str(techniques.suggestions(d))


def test_subject_fallback_respects_classification_and_ambiguity(monkeypatch):
    rows = {
        "a": dict(kind="model", feature="Moon rover", domains=["car"], keywords=["explorer"]),
        "b": dict(kind="model", feature="Explorer", domains=["figure"], keywords=["space explorer"]),
        "c": dict(kind="section", feature="Claw", domains=["figure"]),
    }
    monkeypatch.setattr(portfolio, "catalog", lambda: rows)
    assert features.plan_domain("moon rover", []) == "car"
    assert features.plan_domain("space explorer", []) == "figure"
    assert features.plan_domain("explorer", []) == ""
    assert features.plan_domain("claw", []) == ""
    assert features.plan_domain("car with space explorer", []) == "car"


@pytest.mark.parametrize(
    "subject,query,section,method",
    [
        ("old man sitting on chair", "seated posture", "seated-figure", "seated-proportions"),
        ("older person", "tilted neck", "neck", "tilted-neck"),
        ("fisherman", "round stool", "stool", "round-perch"),
        ("fisherman", "flowers", "pond-plants", "floating-foliage"),
        ("seated human", "head", "head", "layered-face"),
        ("seated person", "body", "torso", "jacket-shell"),
        ("guitarist", "grasping", "hand", "rod-grip"),
        ("seated person", "hands", "hand", "rod-grip"),
        ("seated person", "26047", "hand", "rod-grip"),
        ("seated person", "horizontal handle plate", "hand", "rod-grip"),
        ("seated person", "feet", "feet", "shoe-shaping"),
        ("fisherman", "elbow", "forearm", "bent-arms"),
        ("seated person", "sleeve", "shoulder", "sleeve-cap"),
        ("seated person", "pelvis", "hips", "seated-hips"),
        ("seated person", "knee", "legs", "bent-knee"),
        ("fisherman", "clear water", "water", "water-layers"),
        ("fisherman", "shoreline", "bank", "bank-edge"),
        ("fisherman", "shaft", "rod", "shaft-segments"),
        ("fisherman", "terrier", "dog", "raised-ears"),
    ],
)
def test_measured_fisherman_sections_reach_designer(tmp_path, subject, query, section, method):
    d = design(tmp_path, subject, query, "")
    blocks = str(features.blocks(d))
    assert "reviewed-waters-edge-" + section in blocks
    assert "assembly unverified" not in blocks and "Stud sites" in blocks
    assert "lesson-waters-edge-" + method in str(techniques.suggestions(d))
    if subject in {"seated person", "seated human", "fisherman"}:
        assert d.feature_plan["studies"]["model"]["id"] == "reviewed-waters-edge"


@pytest.mark.parametrize("subject,query", [("bird", "feet"), ("car", "body")])
def test_reviewed_figure_stays_out_of_other_domains(tmp_path, subject, query):
    d = design(tmp_path, subject, query, "")
    assert "waters-edge" not in str(features.blocks(d) + techniques.suggestions(d))


def test_medieval_dragon_study_reaches_the_designer(tmp_path):
    slug = "medieval-dragon-31161"
    d = design(tmp_path, "A horned drake with folded wings", "wings", "bat wing ribbed fan")
    content = features.blocks(d) + techniques.suggestions(d)
    assert d.feature_plan["studies"]["model"]["id"] == "reviewed-" + slug
    assert any(
        b.get("type") == "image" and b.path.stem == f"reviewed-{slug}-wings"
        for b in content
    )
    assert f"lesson-{slug}-fan-trim" in str(content)
    torso = design(tmp_path, "A green dragon", "torso", "armored chest shoulder bridge")
    assert f"reviewed-{slug}-torso" in str(features.blocks(torso))
    assert features.subject("A male drake swimming on a pond") != "fauna"
    assert features.subject("A bird with a mythical drake on its crest") == "bird"
    other = design(tmp_path, "A robin with bird feet", "feet", "talons")
    assert slug not in str(features.blocks(other) + techniques.suggestions(other))


@pytest.mark.parametrize("prompt", ["a dog", "grey wolf", "tabby cat", "German shepherd", "a horse"])
def test_animal_uses_reviewed_body_despite_species_miss(tmp_path, prompt):
    from pip_premium_chatgpt.engine import study_edits

    d = design(tmp_path, prompt, "front paws", "small soft pads")
    d.target.append(dict(d.target[0], id=2, section="torso", detail="brown"))
    d.retrieval.hits.clear()
    features.refresh(d, prompt)
    plan = d.feature_plan["studies"]
    assert plan["model"]["id"] == "reviewed-medieval-dragon-31161"
    assert {s["id"].rsplit("-", 1)[-1] for s in plan["sections"]} == {"legs", "torso"}
    assert study_edits.candidate(d) == "medieval-dragon-31161"
    d.o.photos = ("animal.png",)
    assert study_edits.candidate(d) == "medieval-dragon-31161"


@pytest.mark.parametrize("prompt", ["hot dog", "dog house", "a truck with a dog", "a toucan"])
def test_animal_assembly_stays_with_its_subject(prompt):
    assert features.subject(prompt) != "fauna"
