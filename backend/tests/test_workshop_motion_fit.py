"""Function-led planning and complete, replayable loads."""

import json
from dataclasses import replace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import (
    assemblies,
    connector_fit,
    functional,
    instructions,
    joint_repair,
    ldraw,
    opportunities,
    parts,
    physical,
    repair,
)
from pip_premium_chatgpt.engine import section_motion as sm

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
STAND = """section("tower")
plate(-2,-4,0,8,8,0)
for i=0,4 do brick(0,0,1+i*3,4,1,0) end
section("deck")
plate(0,0,16,2,4,4)
for i=0,2 do plate(0,i,17,2,1,4) end
"""


def test_cross_category_opportunities_are_suggestions():
    donor = {"key": "foreign:123", "section": "gate", "ids": ["3937", "3938", "3024"]}
    rows, shown = opportunities.plan(
        [
            {"section": "canopy", "action": "fold"},
            {"section": "base", "mechanism": "fixed"},
        ],
        [donor],
    )
    assert shown == [donor]
    assert rows[0]["shown"] == [donor["key"]]
    assert rows[1]["candidates"] == []
    assert opportunities.functions(
        {"section": "thin branching strands", "mechanism": "pivot"}
    ) == ["pivot", "branch"]
    with pytest.raises(ValueError, match="changed"):
        assemblies.resolve("review-notapproved:123")


def test_frames_are_proper_rotations():
    for normal in np.concatenate((np.eye(3), -np.eye(3))):
        frames = list(connector_fit.frames(normal))
        assert len({m.tobytes() for m in frames}) == 4
        for m in frames:
            assert np.allclose(-m[:, 1], normal)
            assert np.isclose(np.linalg.det(m), 1)


@geometry
@pytest.mark.parametrize("number", ["3700", "15413", "41897"])
def test_rolling_recipe_rebuilds_the_entire_bearing(number):
    module = connector_fit.rolling(number)
    assert assemblies.preflight(module)
    assert assemblies.resolve(module.key).key == module.key
    with pytest.raises(ValueError, match="changed"):
        assemblies.resolve(module.key + "a")


@geometry
@pytest.mark.parametrize(("role", "leaf"), [("pivot", "3938"), ("swivel", "3679")])
def test_complete_load_round_trip(tmp_path, role, leaf):
    d = repair.construct(STAND)
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/design.lua").write_text(STAND)
    selected, fitted = sm.finish(
        tmp_path, "v1", d, {}, [{"section": "deck", "mechanism": role}]
    )
    assert selected == "motion"
    assert fitted.report["assembly"]["replay_verified"]
    report = json.loads((tmp_path / "section-fits.json").read_text())
    (entry,) = report["installed"]
    assert entry["moving"] == 4 and entry["parts"][-1] == leaf
    assert entry["samples"] > 0
    assert len(fitted.parts) == len(d.parts) + 2
    assert all(
        a.line() == b.line() for a, b in zip(d.parts[:6], fitted.parts[:6], strict=True)
    )


@geometry
def test_rigid_has_no_request_and_collision_preserves_original(monkeypatch):
    d = repair.construct(STAND)
    assert not sm.evaluate(d, [])[1]
    rows, loads, _ = sm.evaluate(d, [{"section": "deck", "mechanism": "pivot"}])
    monkeypatch.setattr(sm, "sampled_path", lambda *args: -1)
    fitted, edits = sm.propose(d, rows, loads)
    assert fitted is d and not edits
    with pytest.raises(ValueError):
        repair.construct(STAND + "seatSection(-1, 0)")


@geometry
def test_detect_shear_and_intermediate_ball_contact():
    d = repair.construct(STAND)
    (load,) = sm.evaluate(d, [{"section": "deck", "mechanism": "pose"}])[1]
    for kind, angles, poses in sm.ball_seats(d.parts, load):
        model, other = [sm.install(d.parts, load, pose) for pose in poses]
        moving = load.ids + [11]
        if sm.checked(model, set(moving), {11: 10}) and sm.checked(
            other, set(moving), {11: 10}
        ):
            assert kind == "14418"
            assert sm.sampled_path(model, moving, {11: 10}, other) < 0
            other[6] = replace(other[6], xyz=other[6].xyz + [1, 0, 0])
            assert sm.rigid_axis(model, moving, {11: 10}, other) is None
            return
    pytest.fail("Expected clear endpoints but an obstructed arc")


@geometry
def test_clip_moves_the_entire_deck():
    draft = repair.construct(STAND)
    (load,) = sm.evaluate(draft, [{"section": "deck", "mechanism": "pose"}])[1]
    option = next(c for c in sm.options(draft.parts, load) if c[0] == "60470a")
    fitted, _ = sm.trial(draft, load, option)
    assert fitted.report["retrofits"][0]["moving"] == 4


def test_publish_does_not_authorize_generated_or_removed_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(opportunities, "INDEX", tmp_path / "index.json")
    monkeypatch.setattr(
        opportunities.study_edits, "sources", lambda: {"bench": "other"}
    )
    entries = [
        {"key": key, "section": "test", "ids": ["3001"], "sockets": [], "extent": []}
        for key in ["bench:123", "review-unapproved:456", "removed:789"]
    ]
    try:
        opportunities.publish(entries)
        assert opportunities.catalog() == entries[:1]
    finally:
        opportunities.catalog.cache_clear()


@geometry
@pytest.mark.parametrize("fail_export", [False, True])
def test_workshop_summary_publishes_only_replayed_geometry(
    tmp_path, monkeypatch, fail_export
):
    from types import SimpleNamespace

    from pip_premium_chatgpt.engine import audit, pipeline

    d = repair.construct(STAND)
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/design.lua").write_text(STAND)
    design = SimpleNamespace(
        o=pipeline.Options(run="offline", prompt="tower", workshop=True),
        path=tmp_path,
        target=[{"section": "deck", "mechanism": "pivot"}],
    )
    monkeypatch.setattr(pipeline, "calls", lambda run: [])
    monkeypatch.setattr(pipeline, "spend", lambda run: 0)
    original = pipeline.export

    def export(draft, *args, **kwargs):
        if fail_export and draft.report.get("retrofits"):
            raise ValueError("failed export")
        return original(draft, *args, **kwargs)

    monkeypatch.setattr(pipeline, "export", export)
    result = pipeline.summary(design, {"v1": d.report}, "v1", d, 0, [], size=160)
    assert result["selected"] == ("v1" if fail_export else "motion")
    assert audit.verify(tmp_path / "final")["parts"] == (10 if fail_export else 12)
    notes = json.loads((tmp_path / "build-notes.json").read_text())
    assert bool(notes.get("section_fits")) != fail_export


def test_background_does_not_inherit_action_from_shared_noun():
    features = [
        {"section": "clearance above pond", "action": "raise the load"},
        {"section": "pond edge and plants"},
    ]
    assert opportunities.section_roles("scene: pond plants", features) == {"fixed"}
    assert "pivot" in opportunities.section_roles(
        "fore wings", [{"section": "wing", "mechanism": "pivot"}]
    )


@geometry
def test_extracted_ball_mount_on_unrelated_support():
    library = assemblies.extract("display-peacock")
    donor = next(
        m
        for m in library.values()
        if [p.part for p in m.pieces] == ["14417", "14418", "3022", "22385"]
    )
    support = STAND.split('section("deck")')[0]
    fitted = repair.construct(support + f'graft("{donor.key}",0,0,16,16,"B")')
    (transfer,) = fitted.report["assembly_transfers"]
    assert transfer["installed"] and fitted.ready()
    assert transfer["samples"] >= 5 and transfer["source_indices"] == list(
        donor.indices
    )


@geometry
def test_find_bracket_to_turn_a_module_sideways():
    stand = repair.construct(STAND.split('section("deck")')[0])
    host = ldraw.Instance("3680", 0, np.zeros(3), np.eye(3), "deck")
    leaf = replace(host, part="3679", color=sm.parts.match("3679", 0))
    panel = replace(host, part="3022", xyz=np.array([0, -8, 0]))
    module = assemblies.normalize("bench", "panel", [host, leaf, panel], 1, 1)
    group, extra, _ = next(
        connector_fit.alternatives(stand.parts, module, np.array([0, -128, 0]), 16)
    )
    assert extra[0].part == "44728" and group[0].matrix[1, 1] == 0
    assert assemblies.verified(stand.parts + extra + group)


@geometry
def test_repair_outward_socket_on_whole_disconnected_panel():
    d = repair.construct(
        """section("anchor") plate(0,0,0,6,6,0) for h=1,13,3 do brick(0,0,h,2,1,4) end"""
    )
    h = parts.standard("14417", 0, 0, 16, 0)
    frame = parts.tilt_rotation(90).round() @ parts.rotation("L")
    o = h.xyz + parts.BALLS["14417"] - frame @ parts.SOCKET_CENTER
    model = d.parts + [
        h,
        ldraw.Instance("14418", 71, o, frame, "load"),
        ldraw.Instance("3022", 4, o + frame @ [0, -8, 10], frame, "load"),
        ldraw.Instance("3068b", 4, o + frame @ [0, -16, 10], frame, "load"),
    ]
    report, _, order, _ = physical.analyze(model)
    assert report["components"] == 2
    fixed = joint_repair.reconnect(replace(d, parts=model, report=report, order=order))
    assert fixed.ready() and fixed.report["pivots"] == 1
    assert fixed.changes[-1]["adapter"] == "73825"
    assert (
        sm.measure(fixed, physical.analyze(fixed.parts, planning=False)[3])[0]["proof"]
        == "sampled"
    )
    assert np.array_equal(
        fixed.parts[-3].xyz - fixed.parts[-4].xyz, model[-1].xyz - model[-2].xyz
    )
    assert model[-3].part == "14418"


def test_end_caps_do_not_prove_arm_motion():
    from types import SimpleNamespace

    pieces = [SimpleNamespace(section="upper arm") for _ in range(10)]
    path = (
        {0: 9},
        {i: pieces[i] for i in [0, 1, 2]},
        {"section": "cap", "proof": "sampled"},
    )
    goals = functional.verify(
        SimpleNamespace(parts=pieces),
        [{"section": "upper arm", "goal": "travel"}],
        [path],
    )
    assert goals[0]["status"] == "unverified"
    assert "fragment" in goals[0]["checks"][0]["evidence"]
    assert functional.carries_section(pieces, range(5), "upper arm")
    paired = ({8: 9}, {i: pieces[i] for i in [3, 4, 5, 8]}, path[2])
    assert (
        functional.verify(
            SimpleNamespace(parts=pieces),
            [{"section": "upper arm", "goal": "travel"}],
            [path, paired],
        )[0]["status"]
        == "passed"
    )


def test_viewer_markers_preserve_bench_groups():
    move = {"start": 0, "kind": "join", "action": "Join from above", "pull": [0, -1, 0]}
    assert list(instructions.viewer_steps([move, dict(move, start=1)])) == [
        [
            "0 !BRICKBUILDER BUILD_TOGETHER",
            "0 !BRICKBUILDER APPROACH 0 -1 0",
            "0 !BRICKBUILDER DIRECTION Join from above",
        ]
    ]


@geometry
def test_donor_hinge_replay(tmp_path):
    key = "classic-turbo:389e39e9d7992c44"
    (tmp_path / "assembly-options.json").write_text(
        json.dumps([assemblies.resolve(key).describe()])
    )
    (tmp_path / "orig").mkdir()
    (tmp_path / "orig/design.lua").write_text(STAND)
    selected, d = sm.finish(
        tmp_path,
        "orig",
        repair.construct(STAND),
        {},
        [{"section": "deck", "mechanism": "pivot"}],
    )
    code = (tmp_path / selected / "design.lua").read_text()
    assert key in code
    assert [p.line() for p in repair.construct(code).parts] == [
        p.line() for p in d.parts
    ]
    with pytest.raises(ValueError):
        repair.construct(code.replace(key, key + "x"))


def test_alternative_mechanisms_are_available_without_prompt_tokens():
    from pip_premium_chatgpt.engine import donor_fit

    roles = ["pivot", "swivel", "pose"]
    plans = [{"section": "display", "functions": roles}]
    shortlist = donor_fit.shortlist(plans, opportunities.catalog())
    families = {(r["key"].split(":")[0], r["ids"][0]) for r in shortlist}
    assert {
        ("perched-toucan", "3680"),
        ("ring-necked-pheasant", "60471"),
        ("display-peacock", "14417"),
    } <= families
    assert not {"mustang-2020", "classic-turbo"} & {source for source, _ in families}
    assert (
        donor_fit.shortlist(
            [{"section": "wall", "functions": ["fixed"]}], opportunities.catalog()
        )
        == []
    )


@geometry
def test_toucan_donor_turntable_replays_and_records_decision(tmp_path):
    from pip_premium_chatgpt.engine import notes

    code = STAND.replace("4,1,0)", "2,2,0)")
    key = "perched-toucan:a9eabde7b6ee7e22"
    (tmp_path / "bearing-options.json").write_text(
        json.dumps([assemblies.resolve(key).describe()])
    )
    (tmp_path / "orig").mkdir()
    (tmp_path / "orig/design.lua").write_text(code)
    chosen, draft = sm.finish(
        tmp_path,
        "orig",
        repair.construct(code),
        {},
        [{"section": "deck", "mechanism": "swivel", "goal": "revolve"}],
    )
    assert chosen == "motion"
    source = (tmp_path / chosen / "design.lua").read_text()
    assert key in source
    assert [p.line() for p in repair.construct(source).parts] == [
        p.line() for p in draft.parts
    ]
    fits = json.loads((tmp_path / "section-fits.json").read_text())
    assert fits["functional_goals"][0]["status"] == "passed"
    assert fits["attempts"][-1]["reason"] == "installed"
    assert notes.mechanism_decisions(tmp_path, {})[0]["status"] == "installed"


def test_build_notes_keep_unselected_and_failed_mechanisms_distinct(tmp_path):
    from pip_premium_chatgpt.engine import notes

    options = [
        {"key": name, "ids": ["3937", "3938"], "section": "hood"}
        for name in ("one", "two", "three")
    ]
    (tmp_path / "assembly-options.json").write_text(json.dumps(options))
    (tmp_path / "section-fits.json").write_text(
        json.dumps(
            {
                "attempts": [
                    {
                        "key": "one",
                        "parts": ["3937", "3938"],
                        "reason": "functional goal missed",
                    },
                    {"key": "two", "reason": "no compatible seat or independent load"},
                ]
            }
        )
    )
    rows = notes.mechanism_decisions(tmp_path, {})
    assert [r["status"] for r in rows] == [
        "tested and declined",
        "not selected",
        "no recorded fitting attempt",
    ]
    assert rows[0]["reasons"] == ["functional goal missed"]
    assert all(r["shown_to_designer"] for r in rows)


@geometry
@pytest.mark.parametrize(
    ("goal", "role", "code"),
    [
        (
            "fold",
            "swivel",
            """section("column")
plate(-7,-3,0,16,12,0)
for i=0,3 do brick(0,0,1+i*3,2,2,0) end
section("rest")
for i=0,3 do brick(-6,0,1+i*3,6,2,71) end
for i=0,5 do tile(-6+i,0,13,1,2,71) end
section("folding arm")
plate(0,0,13,2,8,4)
for i=0,7 do tile(0,i,14,2,1,4) end""",
        ),
        (
            "lift",
            "pivot",
            """section("column")
box(-7,-8,0,16,16,3,0)
for i=0,3 do brick(0,0,3+i*3,2,1,0) end
section("lifting arm")
plate(0,0,15,2,8,4)
for i=0,7 do tile(0,i,16,2,1,4) end""",
        ),
    ],
)
def test_functional_arm_travels_with_real_bearing(tmp_path, goal, role, code):
    (tmp_path / "orig").mkdir()
    (tmp_path / "orig/design.lua").write_text(code)
    chosen, draft = sm.finish(
        tmp_path,
        "orig",
        repair.construct(code),
        {},
        [{"section": "arm", "mechanism": role, "goal": goal}],
    )
    assert chosen == "motion" and draft.report["assembly"]["replay_verified"]
    fits = json.loads((tmp_path / "section-fits.json").read_text())
    assert fits["installed"][0]["moving"] == 9
    assert fits["functional_goals"][0]["status"] == "passed"


@geometry
@pytest.mark.parametrize(
    ("key", "width", "depth", "leaf"),
    [
        ("perched-toucan:a7a4a2d8bcf8b938", 4, 1, "44567b"),
        ("ring-necked-pheasant:45e3e2677eb5fb5c", 4, 1, "44567b"),
        ("display-peacock:9cd453b8a8370a95", 2, 2, "14418"),
        ("display-peacock:b83b944228588edf", 2, 2, "14418"),
    ],
)
def test_donor_group_on_signal_pedestal(key, width, depth, leaf):
    code = f'''section("signal pedestal")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,{width},{depth},0) end
graft("{key}",0,0,18,16,"B")'''
    draft = repair.construct(code)
    assert draft.ready()
    assert draft.report["assembly_transfers"][0]["resolved"] == key
    graph = physical.analyze(draft.parts, planning=False)[3]
    motion = sm.measure(draft, graph)[0]
    assert motion["parts"][-1] == leaf
    assert motion["moving"] > 0 and motion["proof"] in ("sweep", "sampled")


@geometry
def test_mirrored_fold_checks_the_other_clear_direction(tmp_path):
    code = """section("column")
plate(-7,-3,0,16,12,0)
for i=0,3 do brick(0,0,1+i*3,2,2,0) end
section("rest")
for i=0,3 do brick(2,0,1+i*3,6,2,71) end
for i=0,5 do tile(2+i,0,13,1,2,71) end
section("folding arm")
plate(0,0,13,2,8,4)
for i=0,7 do tile(0,i,14,2,1,4) end
seatSection(14,0)"""
    draft = repair.construct(code)
    features = [{"section": "folding arm", "goal": "fold"}]
    graph = physical.analyze(draft.parts, planning=False)[3]
    paths = []
    sm.measure(draft, graph, paths=paths, features=features)
    assert paths[0][2]["angles"] == [0, 90]
    assert functional.verify(draft, features, paths)[0]["status"] == "passed"


def test_payload_lookup_accepts_registered_non_vehicle_sources(monkeypatch):
    from types import SimpleNamespace

    from pip_premium_chatgpt.engine import assembly_library, assembly_payload

    donor = SimpleNamespace(
        leaves=1,
        roots=1,
        pieces=[None, SimpleNamespace(matrix=np.eye(3))],
        describe=lambda: {"key": "bird:demo"},
    )
    monkeypatch.setattr(assembly_library, "snapshot", dict)
    monkeypatch.setattr(
        opportunities,
        "catalog",
        lambda: [{"key": "bird:demo", "ids": ["3937", "3938"]}],
    )
    monkeypatch.setattr(assemblies, "resolve", lambda key: donor)
    monkeypatch.setattr(assemblies, "preflight", lambda m: True)
    draft = SimpleNamespace(
        changes=[{"action": "mount request", "part": "3937", "section": "wing"}]
    )
    assert list(assembly_payload.available(draft)) == [{"key": "bird:demo"}]


def test_rejected_payload_is_retained_in_notes(tmp_path):
    from pip_premium_chatgpt.engine import notes

    trace = {
        "attempts": [
            {
                "key": "bird:demo",
                "section": "wing",
                "parts": ["3937", "3938"],
                "reason": "No pair of verified payload poses",
            }
        ]
    }
    (tmp_path / "payload-fit.json").write_text(json.dumps(trace))
    decision = notes.mechanism_decisions(tmp_path, {})[0]
    assert decision["status"] == "tested and declined"
    assert decision["reasons"] == ["No pair of verified payload poses"]


def test_matching_native_interface_is_not_a_donor_install(tmp_path):
    from pip_premium_chatgpt.engine import notes

    module = {
        "key": "toucan:example",
        "section": "wing",
        "ids": ["3680", "3679", "3020"],
    }
    (tmp_path / "bearing-options.json").write_text(json.dumps([module]))
    (tmp_path / "section-fits.json").write_text(
        json.dumps(
            {
                "sections": {
                    "sensor": {
                        "functions": ["swivel"],
                        "decision": "preserve existing connection",
                    }
                },
                "connections": [{"section": "sensor", "parts": ["3680", "3679"]}],
            }
        )
    )
    row = notes.mechanism_decisions(tmp_path, {})[0]
    assert row["status"] == "no recorded fitting attempt"
    assert row["matching_interfaces_in_build"] == ["sensor"]
    assert row["reasons"] == ["preserve existing connection"]
