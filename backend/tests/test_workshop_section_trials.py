"""Premium structural studs and miniature feedback."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import ldraw, review, section_trials, trial_modules
from pip_premium_chatgpt.engine.designer import Options
from pip_premium_chatgpt.engine.repair import construct

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
HINGE = 'anchorPart("3938",0,0,0,0) growPart("4073",1,4)'
SIDE = 'anchorPart("87087",0,0,0,0) growPart("4073",1,4) piece("round",0,0,3,4)'


def test_no_extra_calls_by_default():
    assert not Options(run="original", prompt="a car").section_trials


@geometry
def test_core_requires_side_stud_and_supports_normal_parts():
    draft = construct(SIDE, repair=False)
    assert draft.ready() and draft.report["joints"] == 2
    assert draft.parts[1].xyz.tolist() == [0, -14, -18]
    assert draft.parts[2].xyz.tolist() == [0, -32, 0]
    assert not construct(SIDE.replace("0,0,3", "3,0,3"), repair=False).ready()


@geometry
def test_growth_follows_tilted_leaf():
    base, leaf, child = section_trials.check_build(HINGE)
    assert (base.part, leaf.part, child.part) == ("3937", "3938", "4073")
    assert child.matrix == pytest.approx(leaf.matrix)
    assert child.matrix[2, 1] == pytest.approx(0.5)


@geometry
@pytest.mark.parametrize(
    "code",
    [
        'growPart("4073",1,0)',
        HINGE + ' growPart("4073",3,0)',
        HINGE + ' anchorPart("3938",0,0,0,0)',
        HINGE + ' anchorPart("unknown",0,0,0,0)',
        HINGE + " box(1,1,1,1,1,1,1)",
    ],
)
def test_invalid_trials_rejected(code):
    with pytest.raises(ValueError):
        section_trials.check_build(code)


def workshop(path, call):
    return SimpleNamespace(
        path=path,
        sys="",
        target=[],
        call=call,
        examples=[],
        o=SimpleNamespace(photos=[], prompt="a wing", cap=2),
    )


def blocks(*codes):
    return "\n".join(f"```lua\n{code}\n```" for code in codes)


BAD = 'growPart("bad",1,0)'
STACK = 'anchorPart("4073",0,0,0,0) growPart("4073",1,4) growPart("98138",1,4)'


def test_section_plan_is_variable_distinct_and_capped():
    assert section_trials.sections('["Wing", " wing ", "", "Eye"]') == ["Wing", "Eye"]
    assert section_trials.sections(json.dumps([str(i) for i in range(9)])) == list(
        "0123456"
    )


@geometry
@pytest.mark.parametrize("count", [1, 4, 8])
def test_each_section_has_its_own_competition_and_refinement(tmp_path, count):
    calls = {}

    def call(phase, inputs, **kwargs):
        calls[phase] = inputs
        if phase == "section-plan":
            return json.dumps([f"joint {i}" for i in range(count)]), "ok"
        if phase.endswith("design"):
            return blocks(BAD, HINGE, STACK), "ok"
        return "PICK 2\n" + blocks(STACK), "ok"

    items = section_trials.study(workshop(tmp_path, call))
    winners = trial_modules.read(tmp_path)
    assert len(winners) == min(count, 7)
    assert len(calls) == 1 + 2 * len(winners)
    for i, row in enumerate(winners.values(), 1):
        assert f"section-{i}-design" in calls
        feedback = calls[f"section-{i}-refine"]
        assert any("failed" in block.get("text", "") for block in feedback)
        assert sum(block["type"] == "image" for block in feedback) == 1
        assert "98138" in row["source"]
    assert "bad" not in " ".join(i.get("text", "") for i in items)
    assert sum(i["type"] == "image" for i in items) == len(winners)


@geometry
def test_picked_candidate_survives_invalid_refinement_and_is_mandatory(tmp_path):
    def call(phase, inputs, **kwargs):
        if phase == "section-plan":
            return '["tilted wing"]', "ok"
        if phase.endswith("design"):
            return blocks(STACK, HINGE), "ok"
        return "PICK 2\n" + blocks(BAD), "ok"

    section_trials.study(workshop(tmp_path, call))
    code = trial_modules.include(tmp_path, "plate(1,2,0,2,2,0) trial1(1,2,1)")
    assert trial_modules.include(tmp_path, code) == code
    assert "3938" in code
    draft, report = review.stage(tmp_path, "pass", code, size=128)
    assert draft.ready() and review.eligible(report)
    assert report["required_sections"] == {"trial1": True}
    for i, modified in enumerate(
        [
            code.replace("trial1(1,2,1)", "-- trial1(1,2,1)"),
            code.replace('growPart("4073",1,4)', 'growPart("4073",1,0)'),
            code.replace('growPart("4073",1,4)', 'growPart("4073",2,4)'),
        ]
    ):
        _, report = review.stage(tmp_path, f"reject-{i}", modified, size=128)
        assert not review.eligible(report)
        assert report["errors"][0] == ["missing_required_assembly", "trial1"]


@geometry
def test_repair_only_for_sections_without_a_winner(tmp_path):
    phases = []

    def call(phase, inputs, **kwargs):
        phases.append(phase)
        if phase == "section-plan":
            return '["eye","hinge"]', "ok"
        if phase.startswith("section-1") or phase.endswith("repair"):
            return blocks(STACK, HINGE), "ok"
        return blocks(BAD, BAD), "ok"

    section_trials.study(workshop(tmp_path, call))
    assert phases[-1] == "section-2-repair"
    assert "section-1-repair" not in phases
    assert len(trial_modules.read(tmp_path)) == 2


@geometry
def test_mount_cannot_disappear_during_loose_detail_repair():
    # A pair of detached parts would ordinarily qualify for trimming at this size.
    core = "for i=0,49 do plate(0,0,i,2,2,0) end"
    source = core + ' anchorPart("4073",10,0,0,0) growPart("4073",1,4)'
    result = construct(source)
    assert not result.ready()
    assert sum(p.part == "4073" for p in result.parts) == 2


def test_no_budget_for_optional_calls(tmp_path):
    def call(*args, **kwargs):
        raise section_trials.provider.BudgetError()

    design = SimpleNamespace(
        path=tmp_path,
        sys="",
        target=[],
        call=call,
        examples=[],
        o=SimpleNamespace(photos=[], prompt="wing", cap=0.05),
    )
    with pytest.raises(ValueError, match="No miniature"):
        section_trials.study(design)
    assert "BudgetError" in (tmp_path / "miniatures.json").read_text()


def test_resume_refuses_to_drop_the_section_requirements(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import pipeline

    design = SimpleNamespace(
        path=tmp_path, o=Options(run="saved", prompt="wing", section_trials=True)
    )
    monkeypatch.setattr(
        pipeline, "calls", lambda _: [{"phase": "section-plan"}, {"phase": "draft"}]
    )
    with pytest.raises(ValueError, match="Missing winning assemblies"):
        pipeline.generate(design, resume_draft=True)


@geometry
def test_no_one_assembly_can_count_for_two_sections(tmp_path):
    def call(phase, inputs, **kwargs):
        if phase == "section-plan":
            return '["left hinge", "right hinge"]', "ok"
        return blocks(HINGE, STACK), "ok"

    section_trials.study(workshop(tmp_path, call))
    code = trial_modules.include(tmp_path, "plate(0,0,0,6,2,0) trial1(0,0,1)")
    draft, report = review.stage(tmp_path, "single", code, size=128)
    assert draft.ready() and not review.eligible(report)
    assert report["required_sections"] == {"trial1": True, "trial2": False}
    assert "trial2" in review.feedback(draft, report)
    _, report = review.stage(tmp_path, "pair", code + " trial2(4,0,1)", size=128)
    assert review.eligible(report)


def test_competition_requires_more_than_recoloring_or_translation():
    def option(x, color, stud):
        return {
            "commands": [
                ["anchorPart", "3938", x, 0, 0, 0],
                ["growPart", "4073", stud, color, "B", 1],
            ]
        }

    original = option(0, 4, 1)
    assert not section_trials.competed([original, option(1, 1, 1)])
    assert section_trials.competed([original, option(1, 1, 2)])
