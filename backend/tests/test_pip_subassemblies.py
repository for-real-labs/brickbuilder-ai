"""Regression coverage for the opt-in Premium workflow, with no paid model calls."""

import json
import sys
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from pip_agent.ldraw import default_library_dir
from pip_premium import agent, focus_plan, grid, kit, refinement, subassemblies, systems
from pip_premium.assembly import modules
from pip_premium.geometry import Library
from pip_premium.tools import Studio, encode_image


def answer(value, reason="end_turn"):
    return SimpleNamespace(stop_reason=reason, content=[SimpleNamespace(type="text", text=value)])


def test_plan_validates_features_allows_half_studs_and_supplies_format_corrections():
    module = {
        "name": "Canopy",
        "brief": "Arch over cockpit",
        "box": [1.5, 0, 3, 2, 1, 4],
        "checks": ["Two panes"],
        "crop": [50, 100, 750, 900],
    }
    invalid = {"rules": "Blue", "modules": [module | {"box": [0, 0, -4, 2, 1, 4]}]}
    plan = {"rules": "Blue", "modules": [module]}
    session = Mock(remaining=Decimal("1.50"))
    session.count.return_value = 1000
    session.send.side_effect = [answer(json.dumps(invalid)), answer(json.dumps(plan))]
    value = focus_plan.design(session, focus_plan.Plan, "plan", [], 5600, Decimal(1))
    assert value.modules[0].box[0] == 1.5
    assert "positive footprint" in str(session.send.call_args)
    image = encode_image(Image.new("RGB", (130, 100)))
    ref = focus_plan.Reference([image], "Blue")
    crop = ref.focus(value.modules[0])
    assert crop[1]["type"] == "image" and crop[1] != image
    assert not ref.focus(value.modules[0].model_copy(update={"crop": (-1, 0, 1000, 500)}))
    with pytest.raises(ValueError, match="stand"):
        focus_plan.Plan.model_validate_json(json.dumps(plan | {"lift": True}))


def test_no_model_calls_when_only_reserve_remains():
    session = Mock(remaining=agent.REVIEW_RESERVE)
    session.count.return_value = 100
    with pytest.raises(focus_plan.StopBuild, match="budget"):
        focus_plan.send(session, {}, 4800, agent.REVIEW_RESERVE, "medium")
    session.send.assert_not_called()
    assert subassemblies.BUDGET == Decimal("1.50")


def test_truncated_script_keeps_indentation_and_uses_medium_effort():
    session = Mock(remaining=Decimal(1))
    session.count.return_value = 1000
    session.send.side_effect = [answer("def build(m):", "max_tokens"), answer("    m.add(3001,4,0,0,0)")]
    code = subassemblies.script(session, [], "", "", Decimal(".65"), "")
    assert code == "def build(m):\n    m.add(3001,4,0,0,0)"
    assert [call.kwargs["effort"] for call in session.send.call_args_list] == ["medium", "medium"]


def test_grid_fills_from_stock_and_places_measured_wheels(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "kit", kit)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "refs").mkdir()
    (tmp_path / "refs/stock.json").write_text('{"3024":[0],"3001":[4],"3069b":[15],"4073":[4]}')
    model = kit.Model()
    plate, brick, tile, special = grid.grid(model)
    plate(0, 0, 2, 1, 0, 0)
    brick(0, 0, 2, 4, 1, 4)
    tile(0, 0, 2, 1, 4)
    special(4073, 0, 0, 5, 4)
    grid.wheel(model, 2, 4, 2, -1)
    assert [line.split()[-1] for line in model.groups["main.ldr"]] == [
        "3024.dat",
        "3024.dat",
        "3001.dat",
        "3069b.dat",
        "4073.dat",
        "2458.dat",
        "66727.dat",
        "18977.dat",
    ]
    with pytest.raises(ValueError, match="No stock"):
        plate(0, 0, 1, 1, 1, 1)
    with pytest.raises(ValueError, match="left"):
        grid.wheel(model, 1, 4, 2, 0)


@pytest.mark.skipif(
    sys.platform != "darwin" or not (default_library_dir() / "parts/2458.dat").exists(),
    reason="macOS isolated guest and installed LDraw parts",
)
def test_section_guest_builds_four_connected_wheels_in_stock():
    studio = Studio(Library(default_library_dir()), {}, {})
    refinement.prepare(studio, {})
    code = """
def build(m):
    p,b,t,q = grid(m)
    p(2,2,4,12,1,0)
    for z in (4,12):
        wheel(m,2,z,2,-1)
        wheel(m,5,z,2,1)
        b(3,z-1,2,2,2,0)
    b(2,5,4,6,2,0)
    p(2,3,4,10,5,0)
"""
    _, parts = systems.run_builder(studio, subassemblies.GRID + code)
    base = modules.check(studio, [], parts)
    assert base.bounds == [0.5, 2, 7.5, 14, 0, 7.5]
    copy = modules.translate(parts, 9)
    assert copy[0].xyz[0] - parts[0].xyz[0] == 180
    with pytest.raises(ValueError, match="disconnected"):
        modules.check(studio, [base], copy)


def test_unproductive_calls_stop_early_without_selecting_the_next_module(tmp_path, monkeypatch):
    module = focus_plan.Module(name="Door", brief="red", box=(0.0, 0.0, 1.0, 1.0, 0.0, 1.0), checks=["window"])
    plan = focus_plan.Plan(rules="red", modules=[module, module])
    ref = focus_plan.Reference([], "Door")
    session = Mock(remaining=Decimal("1.5"), directory=tmp_path)
    session.count.return_value = 5000
    session.send.return_value = answer("", "max_tokens")
    monkeypatch.setattr(subassemblies, "context", lambda *_: [])
    with pytest.raises(focus_plan.StopBuild, match="section_not_verified"):
        subassemblies.build_section(session, None, ref, plan, 0, [], "")
    assert session.send.call_count == 2
    assert "previous attempt ran out" in session.send.call_args.args[0]["system"]
    assert not list(tmp_path.iterdir())


def test_translated_copy_is_checked_after_the_visual_gate(monkeypatch):
    ref = focus_plan.Reference([], "Two identical wings")
    module = focus_plan.Module(
        name="Wing", brief="red", box=(0.0, 0.0, 2.0, 3.0, 0.0, 1.0), checks=["red"], dx=6
    )
    session = Mock(remaining=Decimal("1.50"))
    session.count.return_value = 500
    session.send.side_effect = [answer("Missing wing tip"), answer("PASS")]
    monkeypatch.setattr(subassemblies, "view", lambda *_args, **_kw: {})
    monkeypatch.setattr(systems, "run_builder", lambda *_: ("", ["part"]))
    calls = []

    def check(_studio, accepted, parts):
        calls.append((len(accepted), parts))
        return SimpleNamespace(parts=parts)

    monkeypatch.setattr(modules, "check", check)
    monkeypatch.setattr(modules, "translate", lambda parts, dx: [dx])
    with pytest.raises(ValueError, match="Missing wing tip"):
        subassemblies.propose(session, None, ref, module, [], "wing", Decimal("0.1"))
    assert calls == [(0, ["part"])]
    result = subassemblies.propose(session, None, ref, module, [], "wing", Decimal("0.1"))
    assert calls[-1] == (1, [6])
    assert len(result) == 2
