"""Check limb recipes against real meshes and independently replayed placements."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import figure, ldraw, review, techniques
from pip_premium_chatgpt.engine.repair import construct
from pip_premium_chatgpt.engine.sandbox import interpret

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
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
    [
        ("X", 1, 4, 40),
        ("R", -1, 4, 40),
        ("L", 1, 5, 40),
        ("R", 2, 6, 161),
        ("L", 3, 8, 120),
    ],
)
def test_bounds(side, upper, length, bend):
    with pytest.raises(ValueError):
        interpret(f'jointArm(0,0,20,"{side}",{upper},{length},{bend},15,19,19)')


@geometry
@pytest.mark.parametrize(
    "upper,length,bend",
    [(0, 8, 25), (1, 4, -45), (2, 6, 25), (3, 4, 90), (3, 6, 135), (4, 4, 160)],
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
    (tmp_path / "feature-studies.json").write_text(
        json.dumps({"domain": "figure", "features": []})
    )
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

    assert (
        verdict("-- @technique ball-elbow | curved")["elbow_status"]
        == "no verified elbow"
    )
    declared = verdict("-- @rigid-arms statue carved from stone")
    assert declared["elbow_status"] == "declared rigid"
    assert not declared["elbow_pairs"]


@geometry
def test_boot_supports_a_custom_ankle():
    methods = []
    draft = construct(
        'section("boots") figureBoot(0,0,0,0,70) brick(0,0,4,2,2,19)',
        repair=False,
        methods=methods,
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
def test_craft_only_swings_a_close_visual_vote(
    tmp_path, monkeypatch, plain_mean, winner
):
    options = SimpleNamespace(
        critique_model="opus",
        selection_model="opus",
        run="trial",
        prompt="a person",
        photos=[],
        cap=2,
    )
    design = SimpleNamespace(
        o=options, target=[], path=tmp_path, outlines=[], examples=[]
    )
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
        parts,
        {"joint_pairs": [(0, 1)]},
        "-- @rigid-arms fixed right palm for wave",
        True,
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

    raw = {
        "subject": "standing man",
        "features": [{"section": "elbow", "detail": "angled"}],
    }
    text = json.dumps(raw)[:-1] + ', "surfaces": [{"section": "leg'
    assert completed_fields(text) == raw
    with pytest.raises(ValueError, match="Incomplete photo feature"):
        completed_fields('{"subject": "standing man", "features": [{"section": "el')


def test_early_study_plan_precedes_fill_and_survives_revision(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import stock_choices, targets
    from pip_premium_chatgpt.engine.designer import Design, Options

    design = Design(Options("scale", "a man", workshop=True), lookup=False)
    design.path = tmp_path
    design.target = [
        {"section": "face", "id": 1, "detail": "nose", "source": "request"}
    ]
    design.feature_plan = {
        "domain": "figure",
        "studies": {"sections": [{"id": "reviewed-waters-edge-head"}]},
    }
    monkeypatch.setattr(targets.part_advisor, "guidance", lambda *a: "")
    monkeypatch.setattr(stock_choices, "guidance", lambda *a: "GENERAL STOCK")
    monkeypatch.setattr(targets.body_study, "evidence", lambda *a: [])
    draft = str(targets.checklist(design))
    assert draft.index("148 pieces") < draft.index("GENERAL STOCK")
    assert "ball via 22484 then 15712" in draft
    assert (tmp_path / "construction-plan.json").is_file()
    assert str(targets.checklist(design, focus={1})) == draft


@geometry
@pytest.mark.parametrize(
    "width,height", [(2, 5), (4, 5), (2, 10), (4, 10), (2, 15), (4, 15)]
)
@pytest.mark.parametrize("lateral", [False, True])
def test_opposed_contour_panels(width, height, lateral):
    faces = [(0, 0, "L"), (1, 0, "R")] if lateral else [(0, 0, "B"), (0, 1, "F")]
    src = f"""
    section("thigh")
    plate(0,0,0,2,2,4)
    box(0,0,1,2,2,{height},4)
    plate(0,0,{height + 1},2,2,4)
    """
    src += "".join(
        f'contourPanel({x},{z},1,"{direction}",{width},{height},4,15)\n'
        for x, z, direction in faces
    )
    methods = []
    draft = construct(src, repair=False, methods=methods)
    assert draft.ready(), draft.report["errors"]
    assert draft.report["assembly"]["replay_verified"]
    assert methods == ["contour-panel"]
    assert sum(p.part == "87087" for p in draft.parts) == 4
    shell = [p for p in draft.parts if p.part == "15068"]
    assert len(shell) == width * (height // 5)
    assert sum(p.color == 15 for p in shell) == width


@geometry
@pytest.mark.parametrize("length,bend", [(4, -45), (4, 125), (6, 0), (6, 90), (6, 125)])
@pytest.mark.parametrize("style", ["cuff", "mitt"])
def test_wrapped_wrist_has_verified_pivots_and_no_overloaded_studs(style, length, bend):
    src = FRAME + "".join(
        f'jointArm({x},0,30,"{side}",2,{length},{bend},19,19,4,"{style}")\n'
        for x, side in [(2, "R"), (-4, "L")]
    )
    methods = []
    draft = construct(src, repair=False, methods=methods)
    assert draft.ready(), draft.report["errors"]
    assert draft.report["assembly"]["replay_verified"]
    assert not draft.report["weak_links"]
    assert draft.report["ball_joints"] == 2
    assert methods == ["ball-elbow", "wrapped-wrist"]
    assert sum(p.part == "32803" for p in draft.parts) == (2 if style == "cuff" else 0)


@pytest.mark.parametrize(
    "code",
    [
        'contourPanel(0,0,0,"U",2,10,4)',
        'contourPanel(0,0,0,"L",3,10,4)',
        'contourPanel(0,0,0,"L",2,3,4)',
        'jointArm(2,0,30,"R",2,8,0,19,19,4,"mitt")',
        'jointArm(2,0,30,"R",2,4,130,19,19,4,"cuff")',
    ],
)
def test_unsupported_shell_geometry_rejected(code):
    with pytest.raises(ValueError):
        interpret(code)


@geometry
@pytest.mark.parametrize(
    "w,d,expected", [(1, 2, "22886"), (2, 2, "30145"), (4, 1, "49311")]
)
def test_supports_keep_attachment_planes(w, d, expected):
    src = f"""
    section("torso")
    plate(0,0,0,4,2,0)
    for y=1,7,3 do brick(0,0,y,{w},{d},15) end
    plate(0,0,10,{w},{d},4)
    """
    draft = construct(src + 'fitStock("continuous")')
    assert draft.ready(), draft.report["errors"]
    assert draft.report["assembly"]["replay_verified"]
    assert len(draft.parts) == 3
    support = next(p for p in draft.parts if p.color == 15)
    assert support.part == expected
    assert support.part in figure.BASIC
    assert support.xyz[1] == -80
    assert draft.changes[-1]["saved"] == 2


@geometry
def test_packing_preserves_sections_colors_gaps_and_mounted_curves():
    from pip_premium_chatgpt.engine.continuous import compact
    from pip_premium_chatgpt.engine.parts import standard

    parts = [
        standard("3005", x, 0, 0, c, "B", label)
        for x, c, label in [
            (0, 4, "arm"),
            (1, 15, "arm"),
            (2, 15, "glove"),
            (4, 15, "glove"),
        ]
    ]
    assert compact(parts) == parts
    src = """
    section("leg")
    plate(0,0,0,2,2,4)
    box(0,0,1,2,2,10,4)
    plate(0,0,11,2,2,4)
    contourPanel(0,1,1,"F",4,10,4,15)
    contourPanel(0,0,1,"B",4,10,4,15)
    """
    before = construct(src)
    after = construct(src + 'fitStock("continuous")')
    assert before.ready() and after.ready()
    assert len(after.parts) < len(before.parts)
    assert sorted(
        p.line() for p in before.parts if p.part not in figure.BASIC
    ) == sorted(p.line() for p in after.parts if p.part not in figure.BASIC)
    with pytest.raises(ValueError, match="eligible"):
        construct(src + 'brick(20,20,0,1,1,4) fitStock("continuous")', repair=False)


@geometry
def test_figure_stock_candidate_replays_original_program(tmp_path):
    from pip_premium_chatgpt.engine import materials

    (tmp_path / "feature-studies.json").write_text('{"domain":"figure"}')
    design = SimpleNamespace(
        path=tmp_path,
        o=SimpleNamespace(workshop=True, strategy="G", prompt="human"),
        target=[{"id": 1}],
        surfaces=[],
    )
    src = 'section("torso") plate(0,0,0,2,2,4) for y=1,7,3 do brick(0,0,y,2,2,15) end'
    draft, info = review.stage(tmp_path, "v1", src)
    records, drafts = {"v1": info}, {"v1": draft}
    materials.trial(design, records, drafts)
    assert drafts["v1"] is draft and len(draft.parts) == 4
    assert review.eligible(records["stock"])
    assert len(drafts["stock"].parts) == 2
    assert records["stock"]["figure"]["rectangular_percent"] == 100
    packed = construct((tmp_path / "stock/design.lua").read_text())
    assert [p.line() for p in packed.parts] == [p.line() for p in drafts["stock"].parts]


@geometry
@pytest.mark.parametrize("side", ["R", "L"])
def test_broad_boot_and_padded_hand(side):
    src = f"""
    section("shoe")
    broadBoot(0,0,0,0,15)
    section("arm")
    brick(1,0,5,2,2,19)
    paddedHand(1,0,8,"{side}",15,4)
    """
    methods = []
    draft = construct(src, repair=False, methods=methods)
    assert draft.ready(), draft.report["errors"]
    assert draft.report["assembly"]["replay_verified"]
    assert not draft.report["weak_links"]
    assert methods == ["broad-boot", "contour-panel", "padded-hand"]
    assert sum(p.part == "24309" for p in draft.parts) == 2
    assert sum(p.part == "15068" for p in draft.parts) == 7


def test_equal_visual_vote_only_rewards_fewer_supports_on_unchanged_base():
    from pip_premium_chatgpt.engine.refinement import equivalent_supports

    trial = {"kind": "continuous", "base": "v1"}
    original = {"scores": [7, 6], "checks": [{"id": 1, "status": "match"}]}
    records = {"v1": {"parts": 45}, "stock": {"parts": 40}}

    def accepted(**changes):
        grades = {"v1": original, "stock": {**original, **changes}}
        return equivalent_supports(trial, "v1", grades, records)

    assert accepted()
    assert not accepted(scores=[7, 5])
    assert not accepted(scores=[])
    assert not accepted(checks=[{"id": 1, "status": "partial"}])
    assert not accepted(checks=[{"id": 1, "status": "hidden"}])
    records["stock"]["parts"] = 45
    assert not accepted()
    records["stock"]["parts"] = 40
    trial["base"] = "v2"
    assert not accepted()
    trial.update(base="v1", kind="plate")
    assert not accepted()


def test_figure_style_uses_subject_evidence_and_combines_options():
    from pip_premium_chatgpt.engine.figure_draft import interpret

    rows = [{"detail": "astronaut with backpack", "source": "set"}]
    assert interpret("person", rows) is None
    style = interpret(
        "person waving in a blue jacket with yellow pants and backpack", rows
    )
    assert (style.pose, style.vest, style.shorts, style.pack) == ("wave", 1, 14, True)
    assert not style.helmet
    assert interpret("astronaut without a backpack", []) is None
    assert interpret("boxer with blue boxing gloves", []).gloves == 1


@geometry
@pytest.mark.parametrize(
    "prompt,photo,count,plain,curved",
    [
        ("Man in photo", "Orange padded vest, olive-brown shorts", 148, 30, 35),
        (
            "Dark brown skin boxer in green shorts and red boxing gloves",
            "",
            153,
            36,
            36,
        ),
        (
            "Astronaut waving with visor, white space suit and red stripes, backpack",
            "",
            160,
            44,
            44,
        ),
    ],
)
def test_automatic_measured_draft(tmp_path, prompt, photo, count, plain, curved):
    from pip_premium_chatgpt.engine import figure_draft

    design = SimpleNamespace(
        o=SimpleNamespace(workshop=True, strategy="G", prompt=prompt),
        path=tmp_path,
        target=[{"source": "photo", "detail": photo}],
        feature_plan={
            "domain": "figure",
            "studies": {"model": {"id": "reviewed-waters-edge"}},
        },
    )
    text, image = figure_draft.evidence(design)
    folder = tmp_path / "reference-draft"
    assert "seatedFigure(" in text["text"]
    assert image.path == folder / "verified/angle.png"
    model = ldraw.load(folder / "verified/model.ldr")
    report = json.loads((folder / "study.json").read_text())
    assert len(model) == report["parts"] == count + 4
    assert (report["rectangular"], report["curves"]) == (plain + 4, curved)
    assert {"2429", "2430", "60897", "60478", "14704", "22484"} <= {
        p.part for p in model
    }
    assert report["assembly_verified"]
    from pip_premium_chatgpt.engine import articulated, audit

    stats = audit.verify(folder / "verified")
    assert stats["assembly"]["verified_connections"] == count + 3
    assert stats["guide_steps"] == report["guide_steps"]
    assert stats["components"] == 1 and not stats["weak_links"]
    assert stats["stability_margin_ldu"] > 0
    assert list(articulated.matches(model))
    code = (folder / "verified/design.lua").read_text()
    draft = construct(code)
    assert draft.ready()
    assert [draft.parts[i].line() for i in draft.order] == [
        part.line() for part in model
    ]
    assert (
        figure.inspect(draft.parts, draft.report, code, True)["elbow_status"] == "hinge"
    )
    assert not (tmp_path / "final").exists()


def test_no_rig_for_other_studies_or_changed_order(tmp_path):
    from pip_premium_chatgpt.engine import figure_draft, seated_figure

    design = SimpleNamespace(
        o=SimpleNamespace(workshop=True, strategy="G", prompt="astronaut"),
        feature_plan={"domain": "figure", "studies": {"model": {"id": "unknown"}}},
        path=tmp_path,
    )
    assert figure_draft.evidence(design) == []
    assert not list(tmp_path.iterdir())
    with pytest.raises(ValueError, match="order"):
        seated_figure.assemble([], figure_draft.Style("rest"))


@geometry
def test_workshop_sends_compatible_study_on_first_draft(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import body_study, designer, targets

    monkeypatch.setattr(targets, "prepare", lambda d: None)
    monkeypatch.setattr(body_study, "prepare", lambda d: None)
    design = SimpleNamespace(
        o=SimpleNamespace(
            workshop=True,
            strategy="G",
            max_tokens=24000,
            photos=(),
            cap=1,
            revisions=0,
            prompt="Person waving in a blue jacket and yellow pants with backpack",
        ),
        feature_plan={
            "domain": "figure",
            "studies": {"model": {"id": "reviewed-waters-edge"}},
        },
        target=[],
        path=tmp_path,
        input=list,
        call=lambda phase, items, **kwargs: (
            'adaptFigure("wave") wear("pack",15,4)',
            "ok",
        ),
    )
    code, status = designer.Design.draft(design)
    assert status == "ok" and 'wear("pack"' in code
    study = json.loads((tmp_path / "figure-edits.json").read_text())
    assert study["attempts"][-1]["verified"]
    assert study["source"] == "reviewed-waters-edge-seated-figure"


@geometry
def test_colliding_equipment_skips_optional_study(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import figure_draft, seated_figure

    def overlap(model, shell, stripe):
        model.append(model[0])

    monkeypatch.setattr(seated_figure, "backpack", overlap)
    design = SimpleNamespace(
        o=SimpleNamespace(workshop=True, strategy="G", prompt="Hiker with a backpack"),
        feature_plan={
            "domain": "figure",
            "studies": {"model": {"id": "reviewed-waters-edge"}},
        },
        target=[],
        path=tmp_path,
    )
    assert figure_draft.evidence(design) == []
    assert not (tmp_path / "reference-draft/verified/model.ldr").exists()


@pytest.mark.parametrize(
    "args",
    [
        '"invented",25,28,-1,0,-1,-1,0,0,4,0',
        '"rest",25,28,-1,0,-1,-1,2,0,4,0',
        '"rest",16,28,-1,0,-1,-1,0,0,4,0',
        '"guard",1',
        '"wave",25,28,-1,0,-1,-1,0,0,4,0) brick(1,2,3,2,2,2',
    ],
)
def test_seated_figure_rejects_invalid_or_mixed_commands(args):
    with pytest.raises(ValueError):
        construct(f"seatedFigure({args})")
