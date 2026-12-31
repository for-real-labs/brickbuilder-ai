"""Exercise the same Lua compiler and measured library used in live sessions."""

import json
from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import (
    bearing_plan,
    ldraw,
    notes,
    repair,
    targets,
)

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)


@pytest.mark.parametrize("source", ["request", "inference"])
def test_natural_machinery_goal_survives_target_pass(source):
    f = targets.read_features(
        [
            {
                "section": "sail",
                "detail": "can turn",
                "source": source,
                "mechanism": "swivel",
                "goal": "revolve",
                "primary_motion": True,
            }
        ],
        [],
        [],
    )[0]
    assert f["primary_motion"] and f["goal"] == "revolve"
    if source == "inference":
        assert f["priority"] == "optional"
        assert "family" not in f


def test_keep_matching_figure_or_explicit_source(monkeypatch):
    monkeypatch.setattr(bearing_plan, "prepare", lambda *args: "plan")
    d = SimpleNamespace(
        o=SimpleNamespace(workshop=True, strategy="G", prompt="a machine"),
        target=[{"section": "arm", "mechanism": "pose", "goal": "travel"}],
    )
    assert not bearing_plan.reserve(d, None, True)
    d.target[0]["primary_motion"] = True
    assert bearing_plan.reserve(d, None, True) == "plan"
    assert bearing_plan.reserve(d, "unrelated-building", False) == "plan"
    d.o.prompt = "adapt the unrelated building"
    assert not bearing_plan.reserve(d, "unrelated-building", False)


@geometry
@pytest.mark.parametrize(
    ("key", "direction", "bearing"),
    [
        ("perched-toucan:a7a4a2d8bcf8b938", "D", "44567b"),
        ("classic-turbo:6b8aa23276d98427", "H", "3938"),
        ("mustang-2020:14d0864860661b69", "U", "3679"),
        ("perched-toucan:a9eabde7b6ee7e22", "F", "3679"),
    ],
)
def test_loaded_donor_is_verified_before_drafting(key, direction, bearing):
    check = bearing_plan.bench(key, direction)
    assert check["moving"] == 1 and check["parts"][1] == bearing
    assert check["angles"][0] != check["angles"][1]


@geometry
def test_fitting_requires_resolved_compatible_bearings_and_a_real_load(tmp_path):
    key = "perched-toucan:a9eabde7b6ee7e22"
    script = f'''section("tower")
plate(0,0,0,6,6,0)
brick(2,2,1,2,2,4)
section("vane")
bearing("{key}",2,2,4,"U",0,180,function() plate(0,0,0,2,2,4) end)'''
    draft = repair.construct(script)
    assert draft.ready()
    assert draft.changes[-1]["key"] == key
    (tmp_path / "bearing-plan.json").write_text(
        json.dumps(
            {
                "trials": [
                    {
                        "key": key,
                        "section": "wing",
                        "parts": ["3680", "3679"],
                        "proof": {"moving": 1},
                    }
                ]
            }
        )
    )
    assert notes.mechanism_decisions(tmp_path, {})[0]["status"] != "installed"
    assert (
        notes.mechanism_decisions(tmp_path, {"changes": draft.changes})[0]["status"]
        == "installed"
    )
    for faulty in [
        script.replace(key, key + "x"),
        script.replace(key, "classic-turbo:6b8aa23276d98427"),
        script.replace("plate(0,0,0,2,2,4)", ""),
    ]:
        with pytest.raises(ValueError):
            repair.construct(faulty)


def test_skip_failed_preflight(monkeypatch, tmp_path):
    from pip_premium_chatgpt.engine import opportunities

    donors = [
        {"key": k, "ids": ["3680", "3679", "3010"], "section": "rotor"}
        for k in ("a:bad", "b:good")
    ]
    monkeypatch.setattr(opportunities, "catalog", lambda: donors)
    monkeypatch.setattr(
        bearing_plan, "bench", lambda k, d: {"moving": 1} if k == "b:good" else None
    )
    msg = bearing_plan.prepare(
        SimpleNamespace(path=tmp_path),
        [{"section": "motor", "mechanism": "swivel", "goal": "revolve"}],
    )
    assert "b:good" in msg and "a:bad" not in msg
    report = json.loads((tmp_path / "bearing-plan.json").read_text())
    assert not report["trials"][0]["proof"]


@geometry
def test_bearing_transports_entire_rigid_side_panel():
    from pip_premium_chatgpt.engine import physical, section_motion

    program = """section("tower")
plate(-3,-3,0,8,8,0)
for i=0,2 do brick(0,0,1+i*3,2,2,4) end
section("sensor")
bearing("perched-toucan:a9eabde7b6ee7e22",0,0,10,"U",71,180,function()
    plate(-1,-1,0,4,4,14)
    box(-1,-1,1,4,4,5,14)
    plate(-1,-1,6,4,4,14)
    face(0,-1,1,"B",14,"port",0,0,0)
    panel(0,2,1,"F",14,0,function()
       piece("disk",0,0,0,0,"F")
       piece("coin",0,0,1,47,"F")
    end)
end)"""
    draft = repair.construct(program)
    assert draft.ready()
    paths = []
    section_motion.measure(
        draft, physical.analyze(draft.parts, planning=False)[3], paths=paths
    )
    [(_mounts, updates, row)] = paths
    assert row["angles"] == [0, -90]
    assert row["moving"] == len(draft.parts) - 6
    assert any(p.color == 47 for p in updates.values())
    with pytest.raises(ValueError, match="Only fixed side panels"):
        repair.construct(program.replace('"F",14,0,function', '"F",14,90,function'))
    with pytest.raises(ValueError, match="Only fixed side panels"):
        repair.construct(
            program.replace(
                'piece("disk",0,0,0,0,"F")', 'panel(0,0,0,"F",0,0,function() end)'
            )
        )


@geometry
@pytest.mark.parametrize("start, end", [(12, 35), (35, 12)])
def test_lift_measures_a_useful_swing_in_both_directions(start, end):
    from pip_premium_chatgpt.engine import functional, physical, section_motion

    script = f"""section("support")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,2,1,0) end
section("loading ramp")
bearing("classic-turbo:6b8aa23276d98427",0,0,18,"H",0,{start},function()
  plate(0,0,0,2,8,4)
end)"""
    features = [{"section": "loading ramp", "goal": "lift", "mechanism": "pivot"}]
    draft = repair.construct(script)
    assert draft.ready()
    paths = []
    rows = section_motion.measure(
        draft,
        physical.analyze(draft.parts, planning=False)[3],
        paths=paths,
        features=features,
    )
    assert rows[0]["angles"] == [start, end]
    assert functional.verify(draft, features, paths)[0]["status"] == "passed"


@geometry
def test_right_folding_clearance_over_deck():
    proof = bearing_plan.bench("mustang-2020:14d0864860661b69", "R")
    assert proof["angles"] == [15, -90]
    assert proof["samples"] == 20
    assert proof["moving"] > 1


def test_secondary_rotor_cannot_stand_in_for_a_fixed_primary_rotor():
    from pip_premium_chatgpt.engine import functional

    labels = [
        "sail rotor",
        "sail rotor / Main",
        "fantail rotor",
        "fantail rotor / Main",
    ]
    pieces = [SimpleNamespace(section=s) for s in labels]
    path = (
        {2: 0},
        {2: pieces[2], 3: pieces[3]},
        {"section": labels[2], "proof": "sampled"},
    )
    goals = [
        {"section": label, "goal": "travel"}
        for label in ("sail rotor", "fantail rotor")
    ]
    result = functional.verify(SimpleNamespace(parts=pieces), goals, [path])
    assert [item["status"] for item in result] == ["unverified", "passed"]


@geometry
@pytest.mark.parametrize(
    ("load", "action"),
    [
        (
            'plate(0,0,0,2,8,4) box(0,2,1,2,6,5,4) face(0,7,1,"F",4,"square",4,4,4)',
            "remove unsupported angled square trim",
        ),
        ("brick(0,0,0,2,4,4) brick(0,4,0,2,4,4)", "bond moving load before rotation"),
    ],
)
def test_repair_preserves_tilt_hardware_and_replays_load(load, action):
    from pip_premium_chatgpt.engine import physical, section_motion

    script = f"""section("support")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,2,1,0) end
section("scoop")
bearing("classic-turbo:6b8aa23276d98427",0,0,18,"H",0,12,function()
{load}
end)"""
    if "face" in load:
        with pytest.raises(ValueError, match="Invalid rotation"):
            repair.construct(script, repair=False)
    else:
        assert not repair.construct(script, repair=False).ready()
    draft = repair.construct(script)
    assert draft.ready() and draft.report["assembly"]["replay_verified"]
    assert any(c["action"] == action for c in draft.changes)
    assert draft.changes[-1]["parts"] == ["3937", "3938"]
    rows = section_motion.measure(
        draft, physical.analyze(draft.parts, planning=False)[3]
    )
    assert rows[0]["angles"] and rows[0]["moving"] > 1


def test_tilted_load_rejects_unverifiable_side_panel_before_expansion():
    script = """section("folding panel")
bearing("not-resolved",0,0,7,"R",0,15,function()
  panel(0,0,0,"L",0,0,function() box(0,0,0,2,2,2,4) end)
end)"""
    with pytest.raises(ValueError, match="directly in the bearing grid"):
        repair.construct(script)


@geometry
def test_obstructed_lift_stop_uses_adjacent_clear_pose(monkeypatch):
    import numpy as np

    from pip_premium_chatgpt.engine import functional, parts, physical, section_motion

    script = """section("support")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,2,1,0) end
section("ramp")
bearing("classic-turbo:6b8aa23276d98427",0,0,18,"H",0,35,function()
plate(0,0,0,2,10,4)
end)"""
    d = repair.construct(script)
    check = section_motion.checked

    def obstructed(model, moving, pairs):
        if np.allclose(model[next(iter(pairs))].matrix, parts.TILT_ROTATIONS[12]):
            return False
        return check(model, moving, pairs)

    monkeypatch.setattr(section_motion, "checked", obstructed)
    paths = []
    features = [{"section": "ramp", "goal": "lift"}]
    rows = section_motion.measure(
        d, physical.analyze(d.parts, planning=False)[3], paths=paths, features=features
    )
    assert rows[0]["angles"] == [35, 15]
    assert functional.verify(d, features, paths)[0]["status"] == "passed"
