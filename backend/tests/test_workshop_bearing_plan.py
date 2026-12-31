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
