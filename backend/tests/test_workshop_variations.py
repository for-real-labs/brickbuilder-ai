"""Verify section composition through the same builder and replay as the designer."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import features, ldraw, review
from pip_premium_chatgpt.engine import premium_studies as studies
from pip_premium_chatgpt.engine.repair import construct

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)


def assemble(prompt):
    name = studies.select(prompt)
    draft = construct(studies.program(name, prompt))
    assert draft.ready(), draft.report["errors"]
    assert draft.report["assembly"]["replay_verified"]
    return draft


@geometry
@pytest.mark.parametrize(
    "small,big,axis",
    [
        ("small officer", "bigger police officer", 1),
        ("pigeon", "pigeon with a long tail", 2),
        ("dwarf palm", "tall palm", 1),
        ("cherry blossom tree", "large cherry blossom tree", 1),
        ("snowy pine", "tall snowy spruce", 1),
        ("one story timber cottage", "three storey timber cottage", 1),
        ("house with carport", "house with double carport", 0),
    ],
)
def test_sizes_change_physical_bounds(small, big, axis):
    def extent(prompt):
        draft = assemble(prompt)
        lo, hi = ldraw.bounds(draft.parts)
        return (hi - lo)[axis]

    assert extent(small) < extent(big)


@geometry
@pytest.mark.parametrize(
    "prompt,joint,count",
    [
        ("extra tall officer with a raised arm", "ball_joints", 2),
        ("rock pigeon", "locking_hinges", 2),
        ("timber cottage with chimney", "tilt_hinges", 8),
    ],
)
def test_actual_connections(prompt, joint, count):
    assert assemble(prompt).report[joint] == count


@geometry
def test_photo_details_drive_verified_program(tmp_path):
    design = SimpleNamespace(
        path=tmp_path,
        feature_plan={"domain": "architecture"},
        o=SimpleNamespace(workshop=True, strategy="G", prompt="Build this house"),
        target=[
            {"source": "set", "detail": "carport"},
            {
                "source": "photo",
                "detail": "Two-storey timber cottage with navy blue door and shallow steps",
            },
        ],
    )
    blocks = studies.evidence(design)
    folder = tmp_path / "premium-study"
    report = json.loads((folder / "study.json").read_text())
    assert report["assembly_verified"] and report["comparison"]["shared_parts"] > 0
    assert report["source"] == "reviewed-autumn-lakehouse"
    code = (folder / "verified/design.lua").read_text()
    assert code in blocks[0]["text"]
    assert ",272)" in code and ",45," in code

    draft, info = review.stage(
        tmp_path, "edit", code.replace("w,d,2,", "w,d,1,"), size=250
    )
    assert (
        info["variation"]["dimensions_ldu"][1]
        < report["comparison"]["dimensions_ldu"][1]
    )
    assert "shaped stock" in review.feedback(draft, info)


def test_variants_stay_within_subject():
    assert features.subject("palm with a curved trunk") == "woodland"
    assert features.subject("a police car") == "car"
    assert studies.select("a police car", "car") is None
    assert studies.select("a cherry tree beside a cottage", "architecture") is None


@pytest.mark.parametrize(
    "domain,prompt,name",
    [
        (
            "figure",
            "Rail conductor figurine with peaked cap, badge and red uniform",
            "officer",
        ),
        ("bird", "A barred bird with short legs and folded wings", "pigeon"),
        ("woodland", "A curved trunk supporting arching green fronds", "palm"),
        (
            "architecture",
            "A gabled building with siding and white trim",
            "timber-house",
        ),
    ],
)
def test_unfamiliar_subject_can_select_by_form(domain, prompt, name):
    assert studies.select(prompt, domain) == name
    assert studies.select(prompt, "car") is None
