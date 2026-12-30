"""Replay the ten curated Premium programs with their saved build guides."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import audit, ldraw, portfolio, premium_studies, review
from pip_premium_chatgpt.engine.repair import construct

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)

TRIALS = [
    ("classic-turbo", "Red Porsche 911 with black stripe", 919),
    ("mustang-2020", "Blue Ford Mustang with white stripe and smooth hood", 978),
    ("display-peacock", "Peacock with a teal fan and round yellow spots", 412),
    ("ring-necked-pheasant", "Pheasant with raised yellow bands and brown wings", 125),
    ("perched-toucan", "Perched toucan with a ridged red bill", 630),
    ("toco-toucan", "Toco toucan with a rounded yellow beak and red flowers", 666),
    ("autumn-lakehouse", "Lakehouse with twin chimneys and dark green roof", 1718),
    ("mountain-a-frame", "A-frame cabin with tall chimney and dark red roof", 2096),
    ("fir-layered", "Tall fir with green canopy", 193),
    ("maple-slender", "Short spring maple", 67),
]


@geometry
@pytest.mark.parametrize("name,prompt,count", TRIALS)
def test_saved_program_and_guide(tmp_path, name, prompt, count, monkeypatch):
    # The Standard archive is outside this adaptation path.
    placements = portfolio.placements

    def reviewed_only(row):
        assert row["book"].startswith("reviewed-")
        return placements(row)

    monkeypatch.setattr(portfolio, "placements", reviewed_only)
    assert premium_studies.select(prompt) == name
    report = premium_studies.build(tmp_path, name, prompt)
    folder = tmp_path / "verified"
    assert report["assembly_verified"] and report["parts"] == count
    result = audit.verify(folder)
    assert result["assembly"]["replay_verified"] and result["components"] == 1
    assert report["guide_steps"] == result["guide_steps"] > 0
    assert not result["weak_links"]
    draft = construct((folder / "design.lua").read_text())
    assert draft.ready()
    assert [draft.parts[i].line() for i in draft.order] == [
        p.line() for p in ldraw.load(folder / "model.ldr")
    ]
    if name in premium_studies.STYLES:
        assert (
            portfolio.fingerprint(draft.parts)
            != portfolio.catalog()["reviewed-" + name]["placement_sha256"]
        )


@pytest.mark.parametrize(
    "code",
    [
        'reviewedModel("standard-lakehouse","original")',
        'reviewedModel("../untrusted","original")',
        'reviewedModel("toco-toucan","twin-flue")',
        'reviewedModel("perched-toucan","original","bill",16)',
        'reviewedModel("display-peacock","original","spots",1,"spots",4)',
        'reviewedModel("mountain-a-frame","original","wing",4)',
        'reviewedModel("display-peacock","original") brick(0,0,0,2,2,4)',
    ],
)
def test_only_bound_recipes_and_materials(code):
    with pytest.raises(ValueError):
        construct(code)


@geometry
def test_selected_parent_with_photo_feature_enters_review(tmp_path):
    plan = {
        "domain": "bird",
        "studies": {"model": {"id": "reviewed-ring-necked-pheasant"}},
        "features": [],
    }
    design = SimpleNamespace(
        path=tmp_path,
        feature_plan=plan,
        o=SimpleNamespace(
            workshop=True, strategy="G", prompt="Build the animal in my photo"
        ),
        target=[{"source": "photo", "detail": "raised yellow bands on the tail"}],
    )
    blocks = premium_studies.evidence(design)
    folder = tmp_path / "premium-study/verified"
    code = (folder / "design.lua").read_text()
    assert '"raised-bands", "tail", 14' in code and code in blocks[0]["text"]
    assert blocks[1].path == folder / "angle.png"
    (tmp_path / "feature-studies.json").write_text(json.dumps(plan))
    _, info = review.stage(tmp_path, "v1", code, size=300)
    assert review.eligible(info)


def test_selection_stays_in_domain_and_does_not_run_for_unrelated_requests(tmp_path):
    assert (
        premium_studies.select("A peacock beside a maple", "woodland")
        == "maple-slender"
    )
    assert (
        premium_studies.select("A car with racing stripes", "car", "mustang-2020")
        == "mustang-2020"
    )
    assert premium_studies.select("a bird", "bird", "standard-parrot") is None
    design = SimpleNamespace(
        path=tmp_path,
        feature_plan={"domain": "bird"},
        o=SimpleNamespace(workshop=True, strategy="G", prompt="A heron"),
        target=[{"source": "set", "detail": "A peacock"}],
    )
    assert premium_studies.evidence(design) == [] and not list(tmp_path.iterdir())


def test_reviewed_section_can_supply_a_parent_without_importing_other_domains():
    plan = {
        "domain": "bird",
        "studies": {
            "model": {"id": "standard-parrot"},
            "sections": [
                {"parent": "reviewed-maple-slender"},
                {"parent": "reviewed-toco-toucan"},
            ],
        },
    }
    assert premium_studies.preferred_source(plan) == "toco-toucan"
    assert '"original"' in premium_studies.program(
        "toco-toucan", "a toucan with a round base"
    )
    assert '"original"' in premium_studies.program(
        "autumn-lakehouse", "lakehouse without twin chimneys"
    )
    with pytest.raises(ValueError):
        premium_studies.program("maple-slender", "a 199 plate maple")


def test_tree_trunks_and_roof_cues_route_to_the_correct_family():
    from pip_premium_chatgpt.engine import features

    assert features.subject("Short spring maple tree with a slender trunk") == "woodland"
    assert features.subject("Mountain A-frame with a red roof") == "architecture"
    assert features.subject("An elephant swinging its trunk beside a tree") == "fauna"
    assert features.subject("A car with an open trunk beside a pine") == "car"


def test_invalid_options_rejected_before_loading_palette(monkeypatch):
    monkeypatch.setattr(ldraw, "palette", lambda: pytest.fail("Unexpected palette lookup"))
    for code in (
        'seatedFigure("rest",24,28,-1,0,-1,-1,0,0,4,0)',
        'reviewedModel("perched-toucan","original","bill",24)',
        'reviewedModel("display-peacock","original","spots",1,"spots",4)',
    ):
        with pytest.raises(ValueError):
            construct(code)
