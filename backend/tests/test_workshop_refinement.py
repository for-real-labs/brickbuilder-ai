"""Only a visible repair can displace the current validated model."""

import json

import pytest

from pip_premium_chatgpt.engine import designer, pipeline, provider, refinement, review
from pip_premium_chatgpt.engine.designer import Options
from pip_premium_chatgpt.engine.paths import LIB

pytestmark = pytest.mark.skipif(not (LIB / "parts/3001.dat").is_file(), reason="Needs the LDraw parts library")


PLAN = [
    {
        "id": 1,
        "section": "Roof",
        "detail": "Sloped roof",
        "priority": "essential",
        "source": "request",
    },
    {
        "id": 2,
        "section": "Walls",
        "detail": "Blue walls",
        "priority": "essential",
        "source": "request",
    },
    {"id": 3, "section": "Chimney", "detail": "Red", "priority": "optional", "source": "inference"},
]


def grade(level, wall="match", *, ask=True):
    roof = {0: "missing", 4: "match"}.get(level, "partial")
    return {
        "scores": [7] * 6,
        "note": "Check the roof ridge",
        "checks": [
            {
                "id": 1,
                "status": roof,
                "fit": level,
                "observed": "low at the back",
                "action": "Lift the ridge",
            },
            {"id": 2, "status": wall},
            {"id": 3, "status": "missing"},
        ],
        "repair_ids": ([1, 3] if ask else []),
        "reopen": [3],
    }


def test_progress_needs_targeted_gain_without_hidden_or_lost_essential():
    g = refinement.improvement
    assert g(PLAN, [1], grade(1), grade(2))["improved"] == [1]
    assert g(PLAN, [1], grade(1), grade(2))["proven"]
    assert not g(PLAN, [2], grade(1), grade(2))["proven"]
    assert not g(PLAN, [1], grade(2), grade(1))["proven"]
    assert not g(PLAN, [1], grade(2), grade(3, "hidden"))["proven"]
    assert g(PLAN, [1], grade(2), grade(3, "partial"))["regressed"] == [2]
    assert refinement.request(PLAN, grade(2), [grade(3)])["shared"] == [1]
    assert refinement.request(PLAN, grade(4), [grade(3)])["shared"] == []
    assert not refinement.request(PLAN, grade(4))["reopen"]
    assert not refinement.request(PLAN, grade(3, ask=False))["focus"]
    assert not refinement.request(PLAN, grade(4, "hidden"))["focus"]


def roof_study():
    ideas = [
        {"analogy": name, "construction": "Link two rafters", "search": ["hinge"]}
        for name in ("tent", "book", "ladder")
    ]
    return json.dumps({"feature": "ridge", "voids": "attic", "ideas": ideas}), "ok"


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setattr(designer, "RUNS", tmp_path)
    monkeypatch.setattr(provider, "LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(provider, "_post", lambda *a, **kw: pytest.fail("Live request in test"))


@pytest.mark.parametrize(
    "first,second,winner", [(2, 3, "v3"), (1, 4, "v3"), (2, 2, "v2"), (4, None, "v2")]
)
def test_opus_reopens_visible_issue_and_uses_verified_parent_only(
    tmp_path, monkeypatch, first, second, winner
):
    calls = []

    def response(run, phase, system, messages, **kw):
        assert kw["model"] == "opus"
        if phase.startswith("vision-"):
            assert "Preserve articulated joints" in str(messages[-1])
            assert "studyRotate" in str(messages[-1])
            assert "Check the outline first" not in str(messages[-1])
            assert "intentional openings" in str(messages[-1])
        if phase.startswith(("critique-", "selection")):
            assert "Penalize flat substitutes" in str(messages[-1])
        calls.append(phase)
        if phase == "target":
            return json.dumps({"subject": "shed", "features": PLAN}), "ok"
        if phase == "invent":
            return roof_study()
        if phase == "draft":
            return "brick(0,0,0,2,2,1)", "ok"
        if phase == "critique-1":
            rows = [grade(1)]
        elif phase == "vision-1":
            assert "Lift the ridge" in str(messages[-1])
            return "brick(0,0,0,2,3,1)", "ok"
        elif phase == "selection":
            rows = [grade(1), grade(first)]
        elif phase == "vision-2":
            assert (
                "2,3,1" in messages[1]["content"]
                if first > 1
                else "2,2,1" in messages[1]["content"]
            )
            assert '"shared": [1]' in str(messages[-1])
            return "brick(0,0,0,2,4,1)", "ok"
        else:
            assert phase == "selection-2"
            rows = [grade(first), grade(second)]
        return json.dumps({"models": rows}), "ok"

    monkeypatch.setattr(provider, "complete", response)
    monkeypatch.setattr(review, "complete", response)
    out = pipeline.run(
        Options("shed", "Sloped blue shed", workshop=True, revisions=2, reference_search=False)
    )
    assert calls.count("invent") == 1
    assert out["selected"] == winner
    root = tmp_path / "shed"
    trace = json.loads((root / "refinement.json").read_text())
    assert not list(root.rglob("outline-*.png"))
    assert not list(root.rglob("outlines.json"))
    assert (root / "v1/angle.png").is_file()
    ranking = json.loads((root / "rounds/1/ranking.json").read_text())
    assert all("outline" not in row for row in ranking["scores"].values())
    assert len(trace["rounds"]) == (2 if second else 1)
    assert ("selection-2" in calls) == bool(second)
    assert (root / "rounds/1/selection.json").exists()
    if first == 1:
        assert trace["rounds"][0]["result"]["verdict"]["proven"] is False
    if second:
        assert (root / "rounds/2/selection.json").exists()
        assert "critique-2" not in calls


def test_perfect_target_skips_all_paid_revisions(monkeypatch, tmp_path):
    def fake(run, phase, system, messages, **kw):
        if phase == "target":
            return json.dumps({"features": PLAN}), "ok"
        if phase == "invent":
            return roof_study()
        if phase == "draft":
            return "brick(0,0,0,2,2,1)", "ok"
        assert phase == "critique-1"
        return json.dumps({"models": [dict(grade(4), model="untrusted")]}), "ok"

    monkeypatch.setattr(provider, "complete", fake)
    monkeypatch.setattr(review, "complete", fake)
    out = pipeline.run(
        Options("done", "a roof", workshop=True, revisions=3, reference_search=False)
    )
    assert out["selected"] == "v1" and list(out["variants"]) == ["v1"]
    assert json.loads((tmp_path / "done/critique-1.json").read_text())["model"] == "opus"
    assert not (tmp_path / "done/vision-1.lua").exists()


def test_identical_second_edit_reuses_latest_review_without_stale_scores(monkeypatch, tmp_path):
    def fake(run, phase, system, messages, **kw):
        if phase == "target":
            return json.dumps({"features": PLAN}), "ok"
        if phase == "invent":
            return roof_study()
        if phase == "draft":
            return "brick(0,0,0,2,2,1)", "ok"
        if phase.startswith("vision-"):
            return "brick(0,0,0,2,3,1)", "ok"
        assert phase in {"critique-1", "selection"}
        grades = [grade(1)] if phase == "critique-1" else [grade(1), grade(2)]
        return json.dumps({"models": grades}), "ok"

    monkeypatch.setattr(provider, "complete", fake)
    monkeypatch.setattr(review, "complete", fake)
    result = pipeline.run(
        Options("repeat", "a roof", workshop=True, revisions=2, reference_search=False)
    )
    assert result["selected"] == "v2"
    vote = tmp_path / "repeat/rounds/2"
    record = json.loads((vote / "ranking.json").read_text())
    assert record == {"selected": "v2", "scores": {}, "reused": "critique-2.json"}
    assert json.loads((vote / "selection-prompt.json").read_text()) == {"reused": record["reused"]}
