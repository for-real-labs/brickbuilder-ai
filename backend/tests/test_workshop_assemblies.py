"""Grafts must preserve the core, pass replay and report their actual source."""

import numpy as np
import pytest

from pip_premium_chatgpt.engine import assemblies, ldraw, parts, repair

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
STAND = """plate(-2,-4,0,8,8,0)
for i=0,4 do brick(0,0,1+i*3,4,1,0) end
"""


def test_joint_extraction_keeps_both_bearings_and_only_their_payload():
    graph = [{1, 2}, {0, 3}, {0, 4}, {1, 4}, {2, 3, 5}, {4}]
    report = {"joint_pairs": [(2, 0), (3, 1)]}
    branches = list(assemblies.branches([], report, graph))
    assert branches == [((0, 1, 2, 3, 4), 2, 2), ((0, 1, 2, 3, 4, 5), 2, 2)]
    assert graph[2] == {0, 4}


def test_intent_search_is_independent_of_source_subject():
    unrelated = {"key": "example:1", "section": "arm", "ids": ["3001"]}
    joint = {"key": "other:2", "section": "fan", "ids": ["14417", "14418"]}
    assert next(iter(assemblies.rank("articulated arm", [unrelated, joint]))) == joint
    assert not list(assemblies.rank("smooth pavement", [unrelated, joint]))


def test_reject_arbitrary_recipe_and_no_standalone_mount():
    with pytest.raises(ValueError, match="Unknown"):
        assemblies.resolve("../../arbitrary:123")
    with pytest.raises(ValueError, match="support first"):
        repair.construct('graft("wrong",0,0,0,0,"B")')


@geometry
def test_transferred_payload_moves_and_shortens_as_a_unit():
    library = assemblies.extract("ring-necked-pheasant")
    full = max((m for m in library.values() if m.leaves), key=lambda m: len(m.pieces))
    with pytest.raises(ValueError, match="changed"):
        assemblies.resolve(full.key + "0")
    draft = repair.construct(STAND + f'graft("{full.key}",0,0,16,16,"B")')
    action = draft.report["assembly_transfers"][0]
    assert action["installed"] and draft.ready()
    assert set(action["angles"]) == {22.5, 45}
    assert draft.report["locking_hinges"] == 2
    assert draft.report["assembly"]["replay_verified"]
    assert action["source_indices"] == list(library[action["resolved"]].indices)
    assert all(line in {p.line() for p in draft.parts} for line in action["pieces"])


@geometry
def test_stock_chain_and_failure_do_not_silently_change_geometry():
    module = assemblies.compose("1747")
    assert [p.part for p in module.pieces] == ["15712", "30374", "1747"]
    assert assemblies.preflight(module)
    stand = repair.construct(STAND)
    failed = repair.construct(STAND + f'graft("{module.key}",77,0,16,16,"B")')
    assert not failed.report["assembly_transfers"][0]["installed"]
    assert [p.line() for p in failed.parts] == [p.line() for p in stand.parts]
    with pytest.raises(ValueError, match="certified mirror"):
        assemblies.place(module, np.zeros(3), "B", 16, True)


@geometry
def test_supported_mirror_preserves_handedness_and_local_offsets():
    m = assemblies.Module(
        "test",
        "corner",
        [ldraw.Instance("41769", 0, np.array([20, 0, 0]), np.eye(3))],
        1,
        0,
        (),
    )
    p = assemblies.place(m, np.zeros(3), "B", 16, True)[0]
    assert p.part == "41770" and p.xyz.tolist() == [-20, 0, 0]
    assert np.linalg.det(p.matrix) == pytest.approx(1)


@geometry
def test_compatible_variant_and_swap_are_replayed():
    stock = assemblies.compose("1747")
    changed = assemblies.customize(stock, "swap:1566")
    assert changed.pieces[-1].part == "1566"
    assert assemblies.preflight(changed)
    with pytest.raises(ValueError, match="compatible"):
        assemblies.customize(stock, "swap:50861")
    library = assemblies.extract("ring-necked-pheasant")
    shortest = min(
        (m for m in library.values() if m.leaves), key=lambda m: len(m.indices)
    )
    longer = assemblies.customize(shortest, "longer")
    assert assemblies.customize(longer, "shorter").key == shortest.key
    draft = repair.construct(STAND + f'graft("{shortest.key}",0,0,16,16,"B","longer")')
    assert draft.report["assembly_transfers"][0]["resolved"] == longer.key


@geometry
def test_combine_two_independently_verified_mechanisms():
    a = assemblies.compose("50861")
    b = assemblies.compose("1566")
    d = repair.construct(
        "plate(0,0,0,8,8,0)\n"
        + f'graft("{a.key}",2,2,1,16,"B")\ngraft("{b.key}",6,6,1,16,"F")'
    )
    assert d.ready() and len(d.report["assembly_transfers"]) == 2
    assert all(row["installed"] for row in d.report["assembly_transfers"])


@geometry
def test_payload_instead_of_empty_hinge_moves_at_both_pitches(monkeypatch):
    from dataclasses import replace

    from pip_premium_chatgpt.engine import assembly_payload, study_tools

    stand = repair.construct(STAND)
    hinges = [
        replace(p, section="pivots")
        for p in study_tools.pair("hinge", 0, 10, -152, 0, 30)
    ]
    deck = parts.standard("3020", 0, 2, 1, 0, "B", "deck surface")
    original = stand.parts + hinges + [deck]
    report, order = assemblies.verified(original)
    request = {
        "action": "mount request",
        "part": "3937",
        "section": "pivots",
        "requested_host": "paired leaves carrying the deck",
        "intent": "raise deck",
    }
    draft = replace(
        stand, parts=original, report=report, order=order, changes=[request]
    )
    donor = assemblies.Module("example", "seat", hinges, 1, 1, ())
    monkeypatch.setattr(assemblies, "resolve", lambda _: donor)
    poses = assembly_payload.candidates(
        draft, [{"ids": ["3937", "3938"], "key": donor.key}]
    )
    assert [p.report["payload_transfer"]["degrees"] for p in poses] == [12, 30]
    assert all(p.ready() and p.report["assembly"]["replay_verified"] for p in poses)
    assert not np.allclose(poses[0].parts[-1].xyz, poses[1].parts[-1].xyz)
    assert not assembly_payload.candidates(draft, [{"ids": ["3001"]}])
    with pytest.raises(ValueError, match="No labeled payload"):
        assembly_payload.split(original, {**request, "intent": "some other feature"})


@pytest.mark.parametrize("enabled", [True, False])
def test_figure_prompt_allows_only_enabled_extensions(tmp_path, monkeypatch, enabled):
    from types import SimpleNamespace

    from pip_premium_chatgpt.engine import adaptation, figure_edits

    design = SimpleNamespace(path=tmp_path, o=SimpleNamespace(prompt="test"))
    if enabled:
        design.assembly_guidance = "graft(key,x,z,y,color,turn)"
    monkeypatch.setattr(figure_edits, "instructions", lambda: "allowed commands")
    monkeypatch.setattr(adaptation, "fit", lambda d, items, *args: items)
    items = figure_edits.draft(design, [])
    assert ("graft" in design.sys) == enabled
    assert ("graft" in str(items)) == enabled


@geometry
def test_approved_geometry_only_in_active_snapshot(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import assembly_library as library

    monkeypatch.setattr(library, "RUNS", tmp_path / "runs")
    module = next(
        m
        for m in assemblies.extract("classic-turbo").values()
        if m.leaves and m.pieces[0].part == "3937" and library.record(m)
    )
    row = library.record(module)
    assert row["recipe"]["alternate"]
    library.prepare([{**row, "fingerprint": "0" * 64}])
    assert not library.snapshot()
    library.prepare([row])
    key = next(iter(library.snapshot()))
    restored = assemblies.resolve(key)
    assert [p.line() for p in restored.pieces] == row["recipe"]["drawing"]
    assert assemblies.preflight(restored)
    library.prepare([])
    assert not (tmp_path / "assembly-library.json").exists()
    with pytest.raises(ValueError):
        assemblies.resolve(key)


@geometry
def test_auto_fit_then_reuse_an_approved_deck(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import assembly_library as library, opportunities
    from pip_premium_chatgpt.engine import (
        assembly_payload,
        review,
    )

    monkeypatch.setattr(library, "RUNS", tmp_path / "runs")
    library.prepare([])
    # Use an explicit replay fixture now that cars are absent from the live index.
    hinge = assemblies.resolve("classic-turbo:6b8aa23276d98427")
    monkeypatch.setattr(opportunities, "catalog", lambda: [hinge.describe()])
    try:
        code = (
            STAND
            + """section("pivots")
preferPart("3937",0,0,16,0,"B","rear hinge","3004",0)
flagMount("3937","leaves carrying the deck","raise deck","flat platform")
section("deck surface")
plate(0,2,1,4,2,0)
"""
        )
        draft, info = review.stage(tmp_path, "original", code)
        records = {"original": info}
        chosen, fitted = assembly_payload.automate(tmp_path, "original", draft, records)
        assert chosen == "fitted"
        assert fitted.report["payload_transfer"]["pieces"] == 1
        assert fitted.report["assembly"]["replay_verified"]
        assert len(fitted.parts) == len(draft.parts)
        replay = repair.construct((tmp_path / "fitted/design.lua").read_text())
        assert [p.line() for p in replay.parts] == [p.line() for p in fitted.parts]
        assert not assembly_payload.candidates(
            fitted, assembly_payload.available(fitted)
        )
        entry = next(
            row for row in library.collect(fitted)["items"] if row["recipe"]["leaves"]
        )
        library.prepare([entry])
        poses = assembly_payload.candidates(draft, assembly_payload.available(draft))
        assert len(poses) == 2 and poses[0].report["payload_transfer"][
            "source"
        ].startswith("review-")
    finally:
        library.prepare([])
        library.snapshot.cache_clear()
