"""New subjects inherit registered geometry through selection, never per-prompt recipes."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import (
    assemblies,
    figure_edits,
    ldraw,
    portfolio,
    premium_studies,
    repair,
    source_choice,
    study_edits,
    variations,
)
from pip_premium_chatgpt.engine.paths import REF
from pip_premium_chatgpt.engine.study_keywords import require_metadata


def test_every_measured_model_has_local_evidence():
    for path in (REF / "portfolio").glob("reviewed-*.json"):
        brief = json.loads(path.read_text())
        require_metadata(brief)
        key = path.stem
        row = portfolio.catalog()[key]
        assert row["construction"]["shaped_fraction"] > 0
        for section in brief["sections"]:
            entry = portfolio.catalog()[key + "-" + section["id"]]
            assert set(entry["key_parts"]) == set(section["part_keywords"])
            assert set(entry["key_parts"]) <= set(entry["parts"])
            for t in section.get("techniques", []):
                assert set(t["part_keywords"]) <= set(t.get("parts", entry["parts"]))


@pytest.mark.parametrize("field", ["keywords", "part_keywords"])
def test_missing_search_metadata_fails_at_every_level(field):
    brief = json.loads((REF / "portfolio/reviewed-waters-edge.json").read_text())
    section = brief["sections"][0]
    for obj in (brief, section, section["techniques"][0]):
        data = obj.pop(field)
        with pytest.raises(ValueError):
            require_metadata(brief)
        obj[field] = data


@pytest.mark.parametrize(
    "prompt",
    [
        "pigeon",
        "white dove",
        "coconut tree",
        "cherry blossom",
        "house with carport",
        "timber cottage",
        "police officer",
        "glass facade",
    ],
)
def test_no_subject_program_overrides_geometry(prompt):
    assert premium_studies.select(prompt) is None


def test_second_humanoid_wins_on_construction_and_pose(monkeypatch):
    catalog = dict(portfolio.catalog())
    source = "reviewed-new-rig"
    catalog[source] = dict(
        catalog["reviewed-waters-edge"],
        id=source,
        feature="Upright athlete",
        shape="standing tall articulated character",
        count=185,
        book=source + ".zip",
        dimensions_ldu=[80, 440, 90],
    )
    monkeypatch.setattr(portfolio, "catalog", lambda: catalog)
    monkeypatch.setattr(
        study_edits, "sources", lambda: {"new-rig": "figure", "waters-edge": "figure"}
    )
    search = SimpleNamespace(subject="standing runner", hits={})
    studies = portfolio.select("figure", [], search)
    assert studies["model"]["id"] == source
    assert studies["alternatives"][1]["rejected"]
    d = SimpleNamespace(
        o=SimpleNamespace(
            workshop=True, strategy="G", prompt=search.subject, photos=[]
        ),
        feature_plan={"domain": "figure", "studies": studies},
    )
    assert study_edits.candidate(d) == "new-rig"
    assert not figure_edits.compatible(d)


def test_two_compatible_humanoids_are_both_supplied_to_the_designer(monkeypatch):
    catalog = dict(portfolio.catalog())
    original = "reviewed-waters-edge"
    other = "reviewed-second-figure"
    catalog[other] = dict(
        catalog[original],
        id=other,
        feature="Seated traveller",
        shape="seated articulated figure",
        book=other + ".zip",
    )
    monkeypatch.setattr(portfolio, "catalog", lambda: catalog)
    search = SimpleNamespace(subject="seated character", hits={})
    plan = portfolio.select("figure", [], search)
    monkeypatch.setattr(portfolio, "example", lambda path, key, label: [key])
    blocks = portfolio.blocks(SimpleNamespace(path=None), None, plan)
    assert blocks == [plan["model"]["id"], *plan["references"]]
    assert set(blocks) == {original, other}


def test_relevant_features_expand_section_budget_and_mix_sources():
    catalog = portfolio.catalog()
    targets = []
    hits = {}
    for i, key in enumerate(
        [
            "ring-necked-pheasant-tail",
            "display-peacock-crest",
            "toco-toucan-eyes",
            "perched-toucan-wings",
            "ring-necked-pheasant-feet",
        ],
        1,
    ):
        row = catalog["reviewed-" + key]
        targets.append(
            {
                "id": i,
                "section": row["section"],
                "detail": row["feature"],
                "source": "request",
            }
        )
        hits[i] = {
            portfolio.document(row): {"score": 1, "matches": [], "similarity": 0.8}
        }
    search = SimpleNamespace(
        subject="perched bird with folded wings and a long tail", hits=hits
    )
    plan = portfolio.select("bird", targets, search)
    assert len(plan["sections"]) == 5
    assert len({s["parent"] for s in plan["sections"]}) == 4
    assert plan["references"] and plan["reason"]
    assert len(plan["alternatives"]) == 4


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").exists(), reason="Needs LDraw")
def test_whole_section_replay_and_attribution():
    key = "display-peacock:4ae3822f266afec6"
    module = assemblies.resolve(key)
    row = portfolio.catalog()["reviewed-display-peacock-crest"]
    assert len(module.indices) == row["count"] == 24
    d = repair.construct(
        'section("crown") plate(0,0,0,2,2,0) graft("' + key + '",0,0,1,16,"B")'
    )
    assert d.ready() and not d.report["weak_links"] and len(d.parts) == 25
    source = source_choice.contributions({}, d.report)["installed"][0]
    assert source["target"] == ["crown"] and source["donor_section"] == "crest"
    assert source["donor"] == "display-peacock"
    assert variations.compare(row, d.parts)["shared_parts"] == 24


def test_shape_scale_and_pose_affect_selection():
    assert (
        source_choice.outline_fit([10, 20, 10], [{"points": [[0, 0], [10, 20]]}]) == 1
    )
    assert (
        source_choice.outline_fit([20, 10, 10], [{"points": [[0, 0], [10, 20]]}]) < 0.5
    )
    rows = source_choice.rank("bird", "bird under 200 pieces", [], None)
    assert rows[0]["id"] == "reviewed-ring-necked-pheasant"
    assert all(r["rejected"] for r in rows[1:])
    spans, score = source_choice.proportion_fit(
        [{"section": "arms", "dimensions_ldu": [20, 80, 20]}],
        {"dimensions_ldu": [50, 100, 50]},
        [{"section": "arms", "detail": "long sleeves"}],
    )
    assert spans["arms"] == score == 0.8
    assert source_choice.rank("figure", "standing person", [], None)[0]["rejected"]


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").exists(), reason="Needs LDraw")
def test_controlled_cross_model_graft_and_invalid_cover():
    _, digest = study_edits.base("ring-necked-pheasant")
    base = f'editStudy("ring-necked-pheasant","{digest}")\n'
    with pytest.raises(ValueError, match="exact single cover"):
        repair.construct(base + 'studyDetail(0,-288,180,122,"54200",1,0)')
    fitted = repair.construct(base + 'studyDetail(0,-288,180,121,"54200",1,0)')
    assert fitted.ready()
    study = repair.construct(
        base
        + """
studyPlan("head","redesign","test feather crest mount")
for i=120,125 do studyRemove(i) end
section("head")
studyPart("54200",1,-20,-288,220,0)
studyPart("54200",1,0,-288,220,0)
graft("display-peacock:4ae3822f266afec6",-1,9,36,16,"B")
"""
    )
    assert study.ready() and not study.report["weak_links"]
    result = source_choice.contributions({}, study.report)
    assert result["start"] == "ring-necked-pheasant"
    assert result["installed"][0]["donor"] == "display-peacock"
    assert result["installed"][0]["target"] == ["head"]
    assert len(study.parts) == 145


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").exists(), reason="Needs LDraw")
@pytest.mark.parametrize(
    "pose,command",
    [
        ("guard", 'wear("gloves",4,4)'),
        ("wave", 'wear("pack",15,4)'),
        ("wave", 'wear("helmet",15,0)'),
    ],
)
def test_equipment_is_independent_of_subject(pose, command):
    d = repair.construct(f'adaptFigure("{pose}") ' + command)
    assert d.ready() and d.report["figure_adaptation"]["equipment"]


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").exists(), reason="Needs LDraw")
def test_photo_can_reach_an_eligible_source_and_disallow_conflicting_pose():
    features = [
        {
            "id": 1,
            "section": "overall pose",
            "detail": "person seated",
            "source": "photo",
        }
    ]
    search = SimpleNamespace(subject="person seated", hits={})
    plan = portfolio.select("figure", features, search)
    design = SimpleNamespace(
        feature_plan={"domain": "figure", "studies": plan},
        o=SimpleNamespace(workshop=True, strategy="G", prompt="", photos=["photo"]),
    )
    assert study_edits.candidate(design) == "waters-edge"
    assert figure_edits.compatible(design)
    features[0]["detail"] = "standing person"
    assert source_choice.rank("figure", "", features, search)[0]["rejected"]


def test_registered_car_precise_bearing_keys_survive_migration():
    from pip_premium_chatgpt.engine import opportunities

    assert any(
        r["key"] == "classic-turbo:6b8aa23276d98427" for r in opportunities.catalog()
    )
