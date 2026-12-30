"""Premium structural studs and miniature feedback."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import ldraw, section_trials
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


@geometry
def test_refinement_receives_failures_but_draft_only_gets_successes(tmp_path):
    calls = []

    def call(phase, inputs, **kwargs):
        calls.append(inputs)
        code = HINGE if len(calls) == 2 else 'growPart("bad",1,0)'
        return f"```lua\n{code}\n```", "ok"

    d = SimpleNamespace(
        path=tmp_path,
        sys="",
        target=[],
        call=call,
        examples=[],
        o=SimpleNamespace(photos=[], prompt="a wing", cap=2),
    )
    items = section_trials.study(d)
    assert "Rejected" in str(calls[1])
    assert "bad" not in " ".join(i.get("text", "") for i in items)
    assert any(i["type"] == "image" for i in items)
    results = json.loads((tmp_path / "miniatures.json").read_text())
    assert results[0]["failure"] and len(results[1]["parts"]) == 3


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
    assert section_trials.study(design) == []
    assert "BudgetError" in (tmp_path / "miniatures.json").read_text()
