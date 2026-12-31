from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import features, figure_edits, ldraw, repair

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)

CODE = """adaptFigure("rest")
tintRange(1,2,1)
omitRange(138,139)
fitLocal(128,"3023b",1,0,-8,0)"""


def test_occupation_without_family_uses_anatomy():
    cues = [{"section": label} for label in ["face", "sleeves and arms", "boots"]]
    assert features.plan_domain("paramedic", cues) == "figure"
    assert features.plan_domain("paramedic", cues[:1]) == ""
    assert features.plan_domain("truck", cues) == "car"


@geometry
def test_local_edits_keep_assembly_and_check_occupancy():
    draft = repair.construct(CODE)
    assert draft.ready() and draft.report["assembly"]["replay_verified"]
    assert not draft.report["weak_links"]
    duplicate = repair.construct(CODE + '\nfitLocal(128,"3023b",1,0,-8,0)')
    assert not duplicate.ready()


@geometry
@pytest.mark.parametrize(
    "extra",
    [
        "omitRange(-1,2)",
        "omitRange(0,40)",
        "tintRange(0,148,1)",
        'fitLocal(400,"3023b",1,0,-8,0)',
        'fitLocal(128,"../../x",1,0,-8,0)',
        'fitLocal(128,"3023b",1,0,-8,0,42)',
        'fitLocal(128,"3023b",1,0,-8,321)',
        'fitLocal(128,"3023b",99999,0,-8,0)',
        'seatedFigure("guard")',
    ],
)
def test_bounded_operations(extra):
    with pytest.raises(ValueError):
        repair.construct(CODE + "\n" + extra)


def test_pose_and_image_constraints():
    d = SimpleNamespace(
        feature_plan={"domain": "figure"},
        o=SimpleNamespace(
            strategy="G", workshop=True, prompt="standing medic", photos=()
        ),
    )
    assert not figure_edits.compatible(d)
    d.o.prompt = "medic"
    assert figure_edits.compatible(d)
    d.o.photos = ("sample.png",)
    assert not figure_edits.compatible(d)


@geometry
def test_repair_uses_feedback_and_records_actual_parts(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import designer, notes

    monkeypatch.setattr(figure_edits, "instructions", lambda: "reference")
    calls = []

    def call(phase, items, **kwargs):
        calls.append(phase)
        assert kwargs["limit"] < 2
        if len(calls) == 1:
            return CODE + '\nfitLocal(128,"3023b",1,0,-8,0)', "ok"
        assert "duplicate_placement" in items[0]["text"]
        return CODE, "ok"

    d = SimpleNamespace(
        path=tmp_path,
        call=call,
        o=designer.Options("medic", "medic", cap=2, workshop=True),
    )
    assert figure_edits.draft(d, []) == (CODE, "ok")
    assert calls == ["draft", "draft-fit-1"]
    results = notes.describe(tmp_path)["figure_edits"]["attempts"]
    assert [x["verified"] for x in results] == [False, True]
    assert repair.construct(CODE).report["figure_adaptation"]["retained"] == 146


@pytest.mark.parametrize(
    "prompt, photos, expected",
    [
        ("Police officer", (), True),
        ("Standing police officer", (), False),
        ("Police officer", ("portrait.jpg",), False),
        ("Astronaut", (), False),
    ],
)
def test_styling_does_not_displace_compatible_anatomy(prompt, photos, expected):
    d = SimpleNamespace(
        feature_plan={"domain": "figure"},
        o=SimpleNamespace(strategy="G", workshop=True, prompt=prompt, photos=photos),
    )
    assert figure_edits.compatible(d) is expected
