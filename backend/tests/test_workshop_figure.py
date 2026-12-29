"""Check limb recipes against real meshes and independently replayed placements."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import figure, ldraw, review, techniques
from pip_premium_chatgpt.engine.repair import construct
from pip_premium_chatgpt.engine.sandbox import interpret

geometry = pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")
FRAME = """
section("torso")
box(-2,-1,0,4,4,33,4)
brick(-4,0,30,2,2,4)
brick(2,0,30,2,2,4)
plate(-4,0,33,8,2,4)
section("arms")
"""


def test_suggestions_respect_subject():
    from pip_premium_chatgpt.engine import features
    from pip_premium_chatgpt.engine.designer import Design, Options

    for domain in ("figure", "bird"):
        design = Design(Options("test", "a model", workshop=True), lookup=False)
        plan = {"domain": domain, "references": [], "features": []}
        features.restore(design, plan)
        features.restore(design, plan)
        assert design.sys.count("jointArm(x,z,y") == int(domain == "figure")
        advice = techniques._prompt({"ball-elbow": [1]}, design, {})
        assert ("selector chose an elbow" in str(advice)) == (domain == "figure")


@pytest.mark.parametrize(
    "side,upper,length,bend",
    [("X", 1, 4, 40), ("R", -1, 4, 40), ("L", 1, 5, 40), ("R", 2, 6, 161), ("L", 3, 8, 120)],
)
def test_bounds(side, upper, length, bend):
    with pytest.raises(ValueError):
        interpret(f'jointArm(0,0,20,"{side}",{upper},{length},{bend},15,19,19)')


@geometry
@pytest.mark.parametrize(
    "upper,length,bend", [(0, 8, 25), (1, 4, -45), (2, 6, 25), (3, 4, 90), (3, 6, 135), (4, 4, 160)]
)
def test_mirrored_elbows(upper, length, bend):
    code = FRAME + "".join(
        f'jointArm({x},0,30,"{side}",{upper},{length},{bend},4,19,19)\n'
        for x, side in [(2, "R"), (-4, "L")]
    )
    methods = []
    draft = construct(code, repair=False, methods=methods)
    assert draft.ready(), draft.report["errors"]
    assert draft.report["assembly"]["replay_verified"]
    assert methods == ["ball-elbow"]
    data = figure.inspect(draft.parts, draft.report, code, True)
    assert data["elbow_pairs"] == [["14417", "14418"]] * 2
    assert data["elbow_status"] == "ball alternative"
    assert data["curved_regions"] == ["arm"]
    assert data["rectangular_only"] == ["body"]


@geometry
def test_incomplete_model_gets_no_credit(tmp_path):
    (tmp_path / "feature-studies.json").write_text(json.dumps({"domain": "figure", "features": []}))
    (tmp_path / "techniques").mkdir()
    (tmp_path / "techniques/draft.json").write_text(
        json.dumps({"shown": {"lesson-waters-edge-bent-arms": [2]}})
    )
    code = FRAME + 'jointArm(15,0,30,"R",2,4,35,4,19,19)'
    draft, info = review.stage(tmp_path, "v1", code, size=160)
    assert not draft.ready()
    assert info["figure"]["bent_arms_selected"]
    assert info["figure"]["score"] == 0
    assert info["figure"]["elbow_status"] == "unverified"
    assert "missing elbow" in review.feedback(draft, info)


@geometry
def test_annotation_is_intent_only():
    code = 'section("arms") brick(0,0,0,2,2,4)'
    draft = construct(code)
    assert draft.ready()

    def verdict(note):
        return figure.inspect(draft.parts, draft.report, note, True)

    assert verdict("-- @technique ball-elbow | curved")["elbow_status"] == "no verified elbow"
    declared = verdict("-- @rigid-arms statue carved from stone")
    assert declared["elbow_status"] == "declared rigid"
    assert not declared["elbow_pairs"]


@geometry
def test_boot_supports_a_custom_ankle():
    methods = []
    draft = construct(
        'section("boots") figureBoot(0,0,0,0,70) brick(0,0,4,2,2,19)', repair=False, methods=methods
    )
    assert draft.ready()
    assert methods == ["curved-boot"]
    assert "15068" in {p.part for p in draft.parts}


@geometry
@pytest.mark.parametrize("angle", [-15, -12, 12, 15])
def test_neck_takes_an_original_head_without_counting_as_elbow(angle):
    code = f"""
    section("neck")
    brick(-1,-1,0,2,4,4)
    tiltedNeck(-1,0,3,{angle},71,19,function()
      brick(-1,-1,3,4,2,19)
      brick(-1,-1,6,4,2,19)
    end)
    """
    methods = []
    draft = construct(code, repair=False, methods=methods)
    assert draft.ready() and draft.report["tilt_hinges"] == 1
    assert methods == ["tilted-neck"]
    assert figure.inspect(draft.parts, draft.report, code, True)["elbow_pairs"] == []


@geometry
def test_recognize_a_different_mounted_hinge():
    code = """section("left elbow") brick(0,0,0,2,4,4)
        panel(0,1,3,"H",71,30,function() brick(0,0,0,2,1,4) end)"""
    draft = construct(code, repair=False)
    assert draft.ready()
    data = figure.inspect(draft.parts, draft.report, code, True)
    assert data["elbow_pairs"] == [["3937", "3938"]]
    assert data["elbow_status"] == "hinge"


@geometry
def test_asymmetric_arms_have_distinct_hands_and_replay():
    code = (
        FRAME
        + """
    jointArm(-4,0,30,"L",3,6,155,15,15,19,"palm")
    jointArm(2,0,30,"R",2,4,110,15,15,4,"glove")
    """
    )
    draft = construct(code, repair=False)
    assert draft.ready() and draft.report["ball_joints"] == 2
    assert {"30367c", "2412b"} <= {p.part for p in draft.parts}


def test_more_of_the_same_part_does_not_improve_the_score():
    report = {"assembly": {"replay_verified": True}, "exportable": True}
    arm = SimpleNamespace(section="arm", part="15068")
    foot = SimpleNamespace(section="boot", part="15068")
    score = figure.inspect([arm], report, "", False)["score"]
    assert figure.inspect([arm] * 25, report, "", False)["score"] == score
    assert figure.inspect([arm, foot], report, "", False)["score"] > score


@pytest.mark.parametrize("plain_mean,winner", [(7, "shaped"), (7.5, "plain")])
def test_craft_only_swings_a_close_visual_vote(tmp_path, monkeypatch, plain_mean, winner):
    options = SimpleNamespace(
        critique_model="opus",
        selection_model="opus",
        run="trial",
        prompt="a person",
        photos=[],
        cap=2,
    )
    design = SimpleNamespace(o=options, target=[], path=tmp_path, outlines=[], examples=[])
    monkeypatch.setattr(review, "view_hashes", lambda folder, names: [folder.name])
    monkeypatch.setattr(
        review,
        "assess",
        lambda *args, **kwargs: [
            {"scores": [7] * 6, "mean": 7},
            {"scores": [plain_mean] * 6, "mean": plain_mean},
        ],
    )
    info = {
        "shaped": {"valid": True, "exportable": True, "figure": {"score": 1}},
        "plain": {"valid": True, "exportable": True, "figure": {"score": 0}},
        "failed": {"valid": False, "exportable": False, "figure": {"score": 1}},
    }
    assert review.choose(design, list(info), info) == winner
    scores = json.loads((tmp_path / "ranking.json").read_text())["scores"]
    assert scores["shaped"]["construction_bonus"] == 0.25
    assert "failed" not in scores


def test_token_curve_on_rectangular_fill_only_earns_partial_credit():
    report = {"assembly": {"replay_verified": True}, "exportable": True}
    arm = SimpleNamespace(section="arm", part="15068")
    brick = SimpleNamespace(section="arm", part="3004")
    thin = figure.inspect([arm] + [brick] * 99, report, "", True)
    fitted = figure.inspect([arm, brick], report, "", True)
    assert thin["rectangular_percent"] == 99
    assert 0 < thin["score"] < fitted["score"]


@pytest.mark.parametrize("whole", [True, False])
def test_study_scale_excludes_scenery_and_starts_with_mounts(whole):
    from pip_premium_chatgpt.engine import stock_choices, study_plan

    parent = "reviewed-waters-edge"
    studies = {"sections": [{"id": parent + suffix} for suffix in ("-head", "-feet")]}
    if whole:
        studies["model"] = {"id": parent}
    plan = study_plan.plan(studies, "figure")
    assert plan["scale"] == {
        "id": parent + "-seated-figure",
        "count": 148,
        "studs": [11.6, 18.2, 7.9],
    }
    assert plan["mix"] == {"rectangular": 30, "curves": 35, "designs": 62}
    assert "30 are plain" in study_plan.describe(plan)
    assert [s["count"] for s in plan["sections"]] == [24, 14]
    assert plan["sections"][0]["parts"][0]["mount"] == "ball via 22484 then 15712"
    assert "bar_socket via 30374 then 15712" in study_plan.describe(plan)
    assert stock_choices.priority("3004") == 0
    assert stock_choices.priority("14704") > stock_choices.priority("15068") > 0


def test_mixed_pose_keeps_both_joint_evidence_and_fixed_arm_explanation():
    parts = [SimpleNamespace(section="left elbow", part=i) for i in ("14417", "14418")]
    status, pairs, reason = figure.elbow_evidence(
        parts, {"joint_pairs": [(0, 1)]}, "-- @rigid-arms fixed right palm for wave", True
    )
    assert status == "ball alternative"
    assert len(pairs) == 1
    assert reason == "fixed right palm for wave"


def test_unrelated_studies_cannot_inherit_angler_scale():
    from pip_premium_chatgpt.engine import study_plan

    assert study_plan.plan({}, "figure") == {}
    assert study_plan.plan({"model": {"id": "missing"}}, "figure") == {}


@geometry
def test_disconnected_detail_does_not_blame_the_ball_or_skip_final_replay():
    source = FRAME + 'jointArm(2,0,30,"R",2,6,115,4,19,19) brick(22,0,0,1,1,4)'
    initial = construct(source, repair=False)
    assert not initial.ready()
    assert {e[0] for e in initial.report["errors"]} == {"disconnected"}
    repaired = construct(source)
    assert repaired.ready()
    assert repaired.report["ball_joints"] == 1
    assert repaired.report["assembly"]["replay_verified"]


def test_truncated_photo_keeps_complete_features_only():
    from pip_premium_chatgpt.engine.targets import completed_fields

    raw = {"subject": "standing man", "features": [{"section": "elbow", "detail": "angled"}]}
    text = json.dumps(raw)[:-1] + ', "surfaces": [{"section": "leg'
    assert completed_fields(text) == raw
    with pytest.raises(ValueError, match="Incomplete photo feature"):
        completed_fields('{"subject": "standing man", "features": [{"section": "el')


def test_early_study_plan_precedes_fill_and_survives_revision(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import stock_choices, targets
    from pip_premium_chatgpt.engine.designer import Design, Options

    design = Design(Options("scale", "a man", workshop=True), lookup=False)
    design.path = tmp_path
    design.target = [{"section": "face", "id": 1, "detail": "nose", "source": "request"}]
    design.feature_plan = {
        "domain": "figure",
        "studies": {"sections": [{"id": "reviewed-waters-edge-head"}]},
    }
    monkeypatch.setattr(stock_choices, "guidance", lambda *a: "GENERAL STOCK")
    monkeypatch.setattr(targets.body_study, "evidence", lambda *a: [])
    draft = str(targets.checklist(design))
    assert draft.index("148 pieces") < draft.index("GENERAL STOCK")
    assert "ball via 22484 then 15712" in draft
    assert (tmp_path / "construction-plan.json").is_file()
    assert str(targets.checklist(design, focus={1})) == draft
