from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import (
    adaptation,
    car_library,
    features,
    ldraw,
    physical,
    portfolio,
    repair,
    reviewed_build,
    study_edits,
    study_map,
    study_tools,
)
from scripts.register_workshop_study import fingerprint, register


def design(prompt, domain="bird", **studies):
    return SimpleNamespace(
        o=SimpleNamespace(prompt=prompt, workshop=True, strategy="G", photos=[]),
        feature_plan={"domain": domain, "studies": studies},
    )


def test_only_use_relevant_editable_sources():
    assert study_edits.candidate(design("Porsche patrol", "car")) is None
    assert (
        study_edits.candidate(
            design("A nest in a maple", sections=[{"parent": "reviewed-maple-slender"}])
        )
        == "maple-slender"
    )
    assert (
        study_edits.candidate(design("a cabin beside a pine", "architecture")) is None
    )
    assert (
        study_edits.candidate(design("a finch", model={"id": "standard-bird"})) is None
    )
    assert (
        study_edits.candidate(
            design("miner", "figure", model={"id": "reviewed-waters-edge"})
        )
        == "waters-edge"
    )
    for attr, value in [
        ("photos", ["photo"]),
        ("workshop", False),
        ("strategy", "A"),
        ("prompt", "edit existing model peacock"),
    ]:
        d = design("peacock")
        setattr(d.o, attr, value)
        assert study_edits.candidate(d) is None


def test_bad_reference_falls_back(monkeypatch):
    def unavailable(name):
        raise ValueError("Source failed replay")

    monkeypatch.setattr(study_edits, "base", unavailable)
    assert study_edits.select(design("a peacock")) is None


def test_car_search_ignores_unmapped_regions():
    search = SimpleNamespace(
        hits={
            1: {
                "section:study/luggage": {"score": 2, "similarity": 0.9},
                "section:coupe/roof": {"score": 1, "similarity": 0.8},
            }
        }
    )
    assert car_library.region_ids([{"id": 1, "section": "lightbar"}], search) == {
        "roof": [1]
    }


@pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")
def test_new_registration_can_be_edited_and_replayed(tmp_path, monkeypatch):
    path = tmp_path / "example.ldr"
    path.write_text(
        "".join(f"1 4 0 {y} 0 1 0 0 0 1 0 0 0 1 3001.dat\n" for y in (72, 48, 24, 0))
    )
    parts = ldraw.load(path)
    brief = {
        "id": "coastal-gull",
        "domain": "bird",
        "author": "Test",
        "license": "MIT",
        "title": "Gull",
        "shape": "upright",
        "lesson": "Test",
        "keywords": ["gull"],
        "placement_sha256": fingerprint(parts),
        "ordered_sha256": fingerprint(parts, ordered=True),
        "sections": [
            {
                "id": "head",
                "placements": [4],
                "lesson": "Crown",
                "feature": "head",
                "keywords": ["crest"],
            }
        ],
    }
    for module in (portfolio, reviewed_build, study_edits):
        monkeypatch.setattr(module, "REF", tmp_path)
    portfolio.catalog.cache_clear()
    study_edits.base.cache_clear()
    try:
        register(parts, brief, directory=tmp_path / "portfolio")
        register(
            parts,
            dict(brief, mode="visual", id="sketch"),
            directory=tmp_path / "portfolio",
        )
        assert "sketch" not in study_edits.sources()
        key = "reviewed-coastal-gull"
        assert study_edits.select(design("A tern", model={"id": key})) == "coastal-gull"
        assert (
            study_edits.select(design("A tern", sections=[{"parent": key}] * 2))
            == "coastal-gull"
        )
        assert (
            study_edits.select(design("A coastal gull with a crown")) == "coastal-gull"
        )
        original, digest = study_edits.base("coastal-gull")
        assert "head y=0 open" in study_edits.describe(original)
        prefix = f'editStudy("coastal-gull","{digest}")\nstudyColor("head",4,1)\n'
        place = 'studyPart("3001",4,0,-24,0)'
        draft = repair.construct(prefix + place)
        named = repair.construct(prefix + 'section("crest")\n' + place)
        assert named.parts[-1].section == "crest"
        assert draft.ready() and draft.report["assembly"]["replay_verified"]
        assert draft.report["study_adaptation"]["recolored"] == 1
        assert original[-1].color == 4 and draft.parts[3].color == 1
        assert not repair.construct(prefix + place + "\n" + place).ready()
        start = prefix.splitlines()[0] + "\n"
        # Replacing three of four placements keeps just the head as an anchor.
        replaced = repair.construct(
            start
            + 'studyPlan("Main","replace","new lower body")\nstudyPart("3003",4,0,24,0)'
        )
        assert replaced.ready()
        record = replaced.report["study_adaptation"]
        assert (
            record["retained"] == 1 and record["section_plan"]["Main"]["removed"] == 3
        )
        moved = repair.construct(
            start
            + 'studyPlan("head","adapt","raise")\nstudyShift("head",0,-24,0)\nstudyPart("3003",4,0,0,0)'
        )
        assert moved.ready() and original[-1].xyz[1] == 0
        assert moved.report["study_adaptation"]["shifts"] == {"head": [0, -24, 0]}
        fallback = repair.construct(start + 'studyColor("head",4,6,1)\n' + place)
        assert fallback.parts[3].color == 1
        for bad in [
            start + 'studyColor("head",4,6,16)\n' + place,
            start + 'studyPlan("head","preserve","protect")\nstudyRemove(4)\n' + place,
            start
            + 'studyPlan("head","replace","new")\nstudyPlan("Main","replace","new")\n'
            + place,
            start + 'studyShift("wrong",0,24,0)\n' + place,
            prefix,
            prefix.replace(digest, "stale") + place,
            prefix + "studyRemove(0)",
            prefix + 'studyRemove(4)\nstudyPart("3001",1,0,0,0)',
            prefix + 'studyPart("3001",16,0,-24,0)',
            prefix + 'studyPart("3001",4,0,-24,0,45)',
        ]:
            with pytest.raises(ValueError):
                repair.construct(bad)
    finally:
        study_edits.base.cache_clear()
        portfolio.catalog.cache_clear()


def test_primary_tree_keeps_its_domain():
    assert features.subject("a maple tree with a bird nest") == "woodland"
    assert features.subject("a bird in a tree with a nest") == "bird"
    assert features.subject("a cabin beside a tree with a chimney") == "architecture"


def test_fit_retries_with_mount_failure_and_records_source(tmp_path, monkeypatch):
    import json

    phases = []

    def call(phase, items, **kwargs):
        phases.append(phase)
        if len(phases) == 2:
            assert "bad mount" in str(items)
            assert kwargs["context"][1]["content"] == "first"
            return "repaired", "ok"
        return "first", "ok"

    def build(code):
        if code == "first":
            raise ValueError("bad mount")
        return SimpleNamespace(
            report={"study_adaptation": {"source": "test"}, "errors": []},
            parts=[1],
            ready=lambda: True,
        )

    monkeypatch.setattr(repair, "construct", build)
    d = SimpleNamespace(
        o=SimpleNamespace(max_tokens=5000, cap=2), path=tmp_path, call=call
    )
    assert adaptation.fit(d, [], "test", "study", False) == ("repaired", "ok")
    details = json.loads((tmp_path / "study-edits.json").read_text())
    assert details["source"] == "test"
    assert phases == ["draft", "draft-fit-1"]
    assert [a["verified"] for a in details["attempts"]] == [False, True]


geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)


@geometry
@pytest.mark.parametrize("size,tire", [(0, "18977"), (48, "15413"), (56, "41897")])
@pytest.mark.parametrize("side", ["L", "R"])
def test_bearing_stacks_replay_on_a_deck(size, tire, side):
    import numpy as np

    from pip_premium_chatgpt.engine import parts

    deck = ldraw.Instance("3035", 0, np.zeros(3), np.eye(3))
    stack = study_tools.wheel(-10 if side == "R" else 10, 0, 0, side, size, 71)
    assert tire in [part.part for part in stack]
    report = physical.analyze([deck, *stack])[0]
    assert report["exportable"] and report["assembly"]["replay_verified"]
    assert report["wheel_sets"] == 1
    assert all(p.color in parts.colors(p.part) for p in stack)


@geometry
def test_hinges_and_accessories_use_measured_mounts():
    import numpy as np

    from pip_premium_chatgpt.engine import parts

    for kind, key in [("hinge", "tilt_hinges"), ("clip", "clip_hinges")]:
        deck = ldraw.Instance("3035", 0, np.zeros(3), np.eye(3))
        joint = study_tools.pair(kind, 0, 0, -24 if kind == "hinge" else -8, 30, 45)
        report = physical.analyze([deck, *joint])[0]
        assert report["exportable"] and report[key] == 1
    blocked = study_tools.pair("clip", 0, 0, -8, 10, 45)
    assert not physical.analyze([deck, *blocked])[0]["exportable"]
    accessory = study_tools.mount("11089", min(parts.colors("11089")), 0, 0, 0, 0, 0)
    report = physical.analyze(accessory)[0]
    assert report["exportable"] and report["mechanical_connections"] == {"bar_stem": 1}
    with pytest.raises(ValueError):
        study_tools.mount("99999", 1, 1, 0, 0, 0, 0)
    stock = study_tools.choices("curved wing")
    assert stock.index("43712 ") < stock.index("3001 ")
    wheel = study_tools.choices("car with a spare wheel")
    assert "via tire" in wheel.splitlines()[0]
    assert "via bar_socket" in study_tools.choices("a bar with a handle")


def test_review_compares_source_and_target_only_for_edits(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import review

    folder = tmp_path / "v1"
    assert not review.source_comparison(folder)
    source = tmp_path / "study-source.png"
    source.touch()
    monkeypatch.setattr(review, "image_block", lambda p, size: p)
    instruction, image = review.source_comparison(folder)
    assert image == source
    assert "Allow stylized proportions" in instruction["text"]
    assert "compatible retained shapes full credit" in instruction["text"]
    assert "sections to rebuild" not in instruction["text"]


@geometry
@pytest.mark.parametrize("tire", ["50861", "87414", "59895"])
def test_flat_wheels_need_a_measured_hub(tire):
    import numpy as np

    deck = ldraw.Instance("3035", 0, np.zeros(3), np.eye(3))
    stack = study_tools.mount(tire, 0, 0, -10, -8, -10, 0)
    assert len(stack) == 3
    report = physical.analyze([deck, *stack])[0]
    assert report["exportable"] and report["assembly"]["replay_verified"]
    assert report["mechanical_connections"]["tire"] == 1
    assert not physical.analyze([deck, stack[0], stack[2]])[0]["exportable"]


def test_repair_sites_keep_source_ids_after_large_cut():
    import numpy as np

    d = SimpleNamespace(
        parts=[ldraw.Instance("3001", 0, np.zeros(3), np.eye(3))] * 2,
        report={
            "study_adaptation": {"original": 10, "removed": list(range(1, 10))},
            "weak_links": [[0, 1, 7]],
        },
    )
    d.report["study_adaptation"]["local_sites"] = {"0": [10, 20, 0, -40]}
    message = adaptation.problem_sites(d, [])
    assert "frame 10 at [20, 0, -40]" in message
    assert "source 10" in message and "1=3001 addition" in message
    assert "second stud" in message


@geometry
def test_shorter_beams_are_verified_before_being_offered():
    model, _ = study_edits.base("perched-toucan")
    graph = physical.analyze(model)[3]
    options = list(study_tools.compact_roots(model, graph))
    assert any("bill:" in line and "3020" in line for line in options)
    assert not list(study_tools.compact_roots(model, [{} for _ in model]))


@geometry
def test_rotate_attached_wings_without_rebuilding():
    name = "medieval-dragon-31161"
    model, digest = study_edits.base(name)
    before = [p.line() for p in model]
    menu = study_edits.instructions(name)
    calls = [
        line.split()[0]
        for line in menu.splitlines()
        if line.startswith("studyRotate(") and " wings," in line
    ]
    assert len(calls) == 2
    start = f'editStudy("{name}","{digest}")\n'
    draft = repair.construct(start + "\n".join(calls))
    assert draft.ready() and draft.report["assembly"]["replay_verified"]
    assert draft.report["mechanical_connections"]["pin"] == 32
    assert draft.report["mechanical_connections"]["snap"] == 2
    assert draft.report["study_adaptation"]["added"] == []
    assert [p.line() for p in model] == before
    changed = [
        (a, b) for a, b in zip(model, draft.parts, strict=True) if a.line() != b.line()
    ]
    assert len(changed) == 186
    assert all(a.section == "wings" and a.part == b.part for a, b in changed)
    assert any(a.xyz[1] + 50 < b.xyz[1] for a, b in changed)
    for invalid in [
        'studyRotate("unknown")',
        calls[0],
        'studyShift("wings",0,8,0)',
        'studyPlan("wings","replace","new wings")',
    ]:
        with pytest.raises(ValueError, match="rotation|rotated"):
            repair.construct(start + calls[0] + "\n" + invalid)


@geometry
def test_animal_keeps_original_leg_frames_and_mounts():
    name = "medieval-dragon-31161"
    model, digest = study_edits.base(name)
    menu = study_edits.instructions(name, "a quadruped")
    assert "Optional fitted extension" in menu
    assert "studyPrune(" in menu
    assert "Old load center in this frame" in menu
    src = f'editStudy("{name}","{digest}")\n'
    pads = []
    for i, p in enumerate(model, 1):
        if p.section == "legs" and p.part in ("53451", "23443", "15712"):
            src += f"studyRemove({i})\n"
            if p.part == "15712":
                pads.append(p)
                src += f'studyLocal({i},"3070b",19,0,0,0)\n'
    draft = repair.construct(src)
    assert draft.ready() and draft.report["assembly"]["replay_verified"]
    meta = draft.report["study_adaptation"]
    assert meta["retained_by_section"]["torso"] == 115
    assert meta["retained_by_section"]["legs"] == 185
    assert len(pads) == 12
    for old, new in zip(pads, draft.parts[-12:], strict=True):
        assert new.part == "3070b" and new.color == 19
        assert (old.matrix == new.matrix).all() and (old.xyz == new.xyz).all()
    for index in [0, len(model) + 1]:
        with pytest.raises(ValueError, match="frame index"):
            repair.construct(src + f'studyLocal({index},"3070b",19,0,0,0)')


def test_branch_map_keeps_parent_and_rejects_cycles():
    graph = [{1, 2}, {0, 2}, {0, 1, 3}, {2, 4}, {3}]
    assert study_map.branch(graph, 3, 4) == {4, 5}
    assert study_map.ranges([2, 4, 7, 3, 9]) == "2..4,7,9"
    for args in ((1, 3), (4, 3), (2, 5), (0, 1)):
        with pytest.raises(ValueError):
            study_map.branch(graph, *args)


def test_selected_model_beats_photo_rig_and_subject_heuristics():
    d = design("peacock", model={"id": "reviewed-perched-toucan"})
    d.o.photos = ("reference.png",)
    assert study_edits.candidate(d) == "perched-toucan"
    d.o.prompt = "existing construction script"
    assert study_edits.candidate(d) is None


def test_selected_draft_uses_editor_even_with_a_motion_request(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import designer

    d = designer.Design(designer.Options("branch", "a bird", workshop=True))
    d.path = tmp_path
    d.prepared = True
    d.feature_plan = {"studies": {"model": {"id": "reviewed-perched-toucan"}}}
    d.target = [{"primary_motion": True, "mechanism": "pivot", "section": "bill"}]
    monkeypatch.setattr(d, "input", list)
    monkeypatch.setattr(study_edits, "base", lambda name: ([], "test"))
    monkeypatch.setattr(
        study_edits, "draft", lambda d, items, name, retry: (name, "ok")
    )
    assert d.draft() == ("perched-toucan", "ok")


def test_selected_source_is_required_through_revision(tmp_path):
    from pip_premium_chatgpt.engine.paths import write_json

    chosen = {"source": "assembly", "ordered_sha256": "original"}
    write_json(tmp_path / "study-base.json", chosen)
    valid = dict(chosen, retained_connections=2)
    study_edits.check_source(tmp_path, {"study_adaptation": valid})
    for meta in (
        {},
        dict(valid, source="other"),
        dict(valid, ordered_sha256="stale"),
        chosen,
    ):
        with pytest.raises(ValueError):
            study_edits.check_source(tmp_path, {"study_adaptation": meta})


def test_paired_mounts_discover_parallel_connections(monkeypatch):
    from pip_premium_chatgpt.engine import articulated

    model = [
        SimpleNamespace(section=label)
        for label in ("base", "base", "base", "end", "end")
    ]
    graph = [{1, 3}, {0, 2, 4}, {1}, {0, 4}, {1, 3}]
    edges = [((0, 3), {"kind": "ball"}), ((1, 4), {"kind": "ball"})]
    monkeypatch.setattr(articulated, "matches", lambda source: edges)
    options = study_map.paired_mounts(model, graph)
    assert len(options["end"]) == 1
    assert "remove 4..5" in options["end"][0]
    assert "base" not in options
    graph[2].add(3)
    graph[3].add(2)
    assert not study_map.paired_mounts(model, graph)


def test_edit_brief_distinguishes_automatic_images_from_user_constraints():
    from pip_premium_chatgpt.engine import targets

    d = SimpleNamespace(
        target=[
            {"source": "request", "detail": "purple roof"},
            {"source": "photo", "detail": "round window"},
            {"source": "subject", "detail": "snowy yard"},
        ]
    )
    brief = str(targets.edit_goals(d))
    assert "purple roof" in brief and "round window" in brief
    assert "snowy yard" not in brief


def test_assembly_review_does_not_require_a_search_pose():
    from pip_premium_chatgpt.engine import refinement, targets

    rows = [
        {"id": 1, "source": "subject", "detail": "folded", "priority": "essential"},
        {"id": 2, "source": "photo", "detail": "extended", "priority": "essential"},
    ]
    plan = targets.edit_targets(rows)
    assert targets.edit_targets(plan) == plan
    assert [row["id"] for row in plan] == [1, 2, 3, 4]
    assert plan[0]["detail"] == "extended" and "folded" not in str(plan)
    assert all(refinement.observed(row) for row in plan)
    assert rows[1]["id"] == 2
