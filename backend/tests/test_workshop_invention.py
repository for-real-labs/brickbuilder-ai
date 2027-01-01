import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import invention, ldraw


def plan():
    idea = {
        "analogy": "loom",
        "construction": "weave",
        "search": ["beam", "clip", "other"],
    }
    return {"feature": "sail", "voids": "between threads", "ideas": [idea] * 3}


def test_reuse_and_bound_search(tmp_path, monkeypatch):
    (tmp_path / "invent.txt").write_text(json.dumps(plan()))
    monkeypatch.setattr(invention.stock_choices, "search", lambda q, n: ["x", "x"])
    monkeypatch.setattr(invention.stock_choices, "specialty_mount", lambda n: True)
    monkeypatch.setattr(invention, "probe", lambda n: {"id": n})
    data = invention.study(SimpleNamespace(path=tmp_path))
    assert data["samples"] == [{"id": "x"}]
    assert data["plan"]["ideas"][0]["search"] == ["beam", "clip"]


@pytest.mark.parametrize(
    "raw", ["bad", "{}", "[]", json.dumps(dict(plan(), ideas=[{}] * 3))]
)
def test_invalid_proposal_falls_back(tmp_path, raw):
    (tmp_path / "invent.txt").write_text(raw)
    assert invention.evidence(SimpleNamespace(path=tmp_path)) == [
        invention.provider.say(invention.PLATE_POLICY)
    ]
    assert not (tmp_path / "invention.json").exists()


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")
def test_mounted_and_rejected(tmp_path):
    sample = invention.probe("30374")
    assert sample["fitted"] == ["15712", "30374"]
    assert invention.probe("unknown") is None
    (tmp_path / "invention.json").write_text(
        json.dumps({"plan": plan(), "samples": [sample]})
    )
    for color, used in [(0, True), (16, False)]:
        d = invention.construct(
            f'plate(-3,-3,0,6,6,0)\npreferPart("30374",0,0,1,{color},"B","test")'
        )
        info = invention.usage(tmp_path, d)
        assert info["verified"]
        assert info["rectangles"]["plate"] == 1
        assert info["installed"] == (["30374"] if used else [])
        assert info["omitted"] == ([] if used else ["30374"])


@pytest.mark.parametrize("enabled", [False, True])
def test_draft_invention_setting(tmp_path, monkeypatch, enabled):
    from pip_premium_chatgpt.engine import (
        body_study,
        designer,
        figure_draft,
        premium_studies,
        targets,
    )

    for module in [targets, body_study]:
        monkeypatch.setattr(module, "prepare", lambda design: None)
    for module in [premium_studies, figure_draft]:
        monkeypatch.setattr(module, "evidence", lambda design: [])
    monkeypatch.setattr(invention.provider, "spend", lambda run: 200_000_000)
    calls = []

    def call(phase, items, **kwargs):
        if phase == "invent":
            assert kwargs["limit"] == pytest.approx(0.35)
        calls.append(phase)
        return (json.dumps(plan()) if phase == "invent" else "return", "ok")

    monkeypatch.setattr(invention.stock_choices, "search", lambda q, n: [])
    design = SimpleNamespace(
        path=tmp_path,
        target=[],
        o=designer.Options("test", "open lattice", workshop=True, invent=enabled),
        input=list,
        call=call,
    )
    assert designer.Design.draft(design) == ("return", "ok")
    designer.Design.draft(design, retry=True)
    assert calls == (["invent"] if enabled else []) + ["draft", "fresh"]


def test_rectangle_counts_exclude_mounts_and_round_tiles():
    ids = ["3023b", "3710", "2431", "3001", "15712", "98138", "63965a"]
    model = [SimpleNamespace(part=number) for number in ids]
    assert invention.rectangular_stock(model) == {
        "plate": 2,
        "tile": 1,
        "brick": 1,
        "total": 7,
    }


@pytest.mark.parametrize("enabled", [True, False])
def test_review_only_discourages_filler_in_experiment(tmp_path, monkeypatch, enabled):
    from pip_premium_chatgpt.engine import review

    report = {"invention": {"rectangles": {"plate": 17}}} if enabled else {}
    (tmp_path / "validation.json").write_text(json.dumps(report))
    monkeypatch.setattr(review, "view_names", lambda folders: [])

    def capture(*args, **kwargs):
        raise review.BudgetError("stop before sending")

    monkeypatch.setattr(review, "complete", capture)
    record = tmp_path / "review.json"
    with pytest.raises(review.BudgetError):
        review.assess("test", "selection", "fan", [], [tmp_path], record=record)
    text = " ".join(json.loads(record.read_text())["sequence"])
    assert ("visible plate grids" in text) == enabled
    assert ('"plate": 17' in text) == enabled


def test_matched_assemblies_precede_invention(tmp_path, monkeypatch):
    design = SimpleNamespace(
        path=tmp_path,
        feature_plan={"studies": {"sections": [{"targets": [1, 2]}]}},
        target=[{"id": 1, "section": "legs"}, {"id": 2, "section": "body"}],
    )
    monkeypatch.setattr(invention, "study", lambda d: pytest.fail("unnecessary invention"))
    assert "matched assemblies" in str(invention.evidence(design))
    design.target.append({"id": 3, "section": "ears"})
    assert invention.uncovered(design) == [design.target[-1]]
