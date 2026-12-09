import pytest

from fable_agent import vehicle_models
from fable_agent.instruction_replay import InstructionError, replay
from fable_agent.kit import BUILD_TOGETHER, Build, Placement, to_ldraw
from fable_agent.sequence import Plan

I = (1, 0, 0, 0, 1, 0, 0, 0, 1)


def test_source_selection_uses_metadata_without_loading_all_models(monkeypatch):
    def unexpected(*args):
        pytest.fail("Retrieval opened geometry")

    monkeypatch.setattr(vehicle_models, "parts", unexpected)
    select = vehicle_models.select_model
    assert select("build a red Ford Mustang convertible", 700, "road") is None
    assert select("Ford Mustang convertible", 600, "road") is None
    assert select("2019 Ford Mustang convertible", 700, "road") is None
    assert select("garage containing a Ford Mustang", 700, "road") is None
    assert select("small boat with a towing deck", 500, "boat", rerank=lambda _: [.93, .1]).id == "harbor-tug-v1"
    assert select("a boat", 500, "boat", rerank=lambda _: [.88, .85]) is None
    assert select("an ocean liner", 500, "boat", rerank=lambda _: []) is None


@pytest.mark.parametrize("model", vehicle_models.MODELS, ids=lambda m: m.id)
def test_versioned_asset_matches_metadata(model):
    rows = vehicle_models.parts(model.id)
    assert len(rows) == model.piece_count
    assert all(p.module in vehicle_models.starting_script(model) for p in rows)


def test_replays_bench_before_mount_and_rejects_unattached_steps():
    pieces = [Placement("3024", 4, (0, y, 0), I) for y in (0, -16, -8)]
    plan = Plan((0, 1, 2), (1, 2, 2), frozenset({1}))
    model = to_ldraw(Build(pieces), plan=plan)
    pairs = {(0, 2), (1, 2)}
    assert replay(model, pieces, plan.order, pairs) == 2
    with pytest.raises(InstructionError, match="earlier attachment"):
        replay(model.replace(BUILD_TOGETHER, ""), pieces, plan.order, pairs)
    with pytest.raises(InstructionError, match="unattached bench"):
        replay(model, pieces, plan.order, {(1, 2)})
    with pytest.raises(InstructionError, match="differs"):
        replay(model.replace("1 4 ", "1 red "), pieces, plan.order, pairs)
    with pytest.raises(InstructionError, match="Empty bench"):
        replay(model + BUILD_TOGETHER, pieces, plan.order, pairs)
    with pytest.raises(InstructionError, match="placement order"):
        replay(model, pieces, (0, 1, 1), pairs)


@pytest.mark.parametrize(("query", "width"), [
    ("Create a 20cm wide off road car", 25), ("Build a rock crawler 25-studs-wide", 25),
    ("A pickup with a width of 200 mm", 25), ("An 8 cm wide truck", None),
    ("A 20cm long truck", None), ("20cm wide boat", None), ("A 20cm wide tracked rover", None),
])
def test_requested_rolling_chassis_width(query, width):
    from fable_agent.set_vehicle import requested_width

    assert requested_width(query) == width


def test_selected_inventory_can_build_two_different_widths_with_replay(tmp_path):
    from fable_agent.app import Workbench
    from fable_agent.ldraw import default_library_dir
    from fable_agent.set_vehicle import set_chassis

    if not (default_library_dir() / "LDConfig.ldr").is_file():
        pytest.skip("requires official LDraw geometry")
    stock = ("part_id,color_id,max_quantity\n32828,70,4\n6014b,71,4\n56890,0,4\n"
             "3036,71,15\n3035,71,16\n3034,15,10\n3023,4,20\n3022,4,20\n")
    settings = dict(inventory_csv=stock, assembly_rules=True, pip_recovery=True, vehicle="road",
                    software_rendering=True, max_parts=200)
    bench = Workbench.open(settings)
    for width in (20, 25):
        frame = set_chassis(bench, width)
        assert frame is not None
        outcome = bench.runner.run(frame.script)
        assert outcome.error is None
        model = outcome.build
        report = bench.checker.check(model)
        assert report.ok
        assert report.bounds[3] - report.bounds[0] == width * 20
        assert sum(p.part == "56890" for p in model.placements) == 4
        used_splice_plates = sum(p.part == "3022" and p.color == 4 for p in model.placements)
        splice_stock = next(row for row in frame.brief.splitlines() if row.startswith("3022 "))
        assert splice_stock.endswith(f"[4:{20 - used_splice_plates}]")
        assert replay(to_ldraw(model, plan=report.plan), model.placements, report.plan.order,
                      bench.checker.measured_joint_pairs(model.placements)) > 1
    assert set_chassis(bench, 25, max_parts=12) is None
    short = Workbench.open({**settings, "inventory_csv": stock.replace("6014b,71,4", "6014b,71,3")})
    assert set_chassis(short, 25) is None

    # The five-copy rim lot is the largest at the first axle, even with four of another color.
    alternate_rims = stock.replace("6014b,71,4", "6014b,71,5\n6014b,0,4")
    bench = Workbench.open({**settings, "inventory_csv": alternate_rims})
    frame = set_chassis(bench, 25)
    assert frame is not None
    outcome = bench.runner.run(frame.script)
    assert outcome.error is None
    assert next(p.color for p in outcome.build.placements if p.part == "6014b") == 71
