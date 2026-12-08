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
