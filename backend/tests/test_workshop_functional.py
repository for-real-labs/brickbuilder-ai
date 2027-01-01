"""End-state checks and multiple independent mechanisms on one model."""

import json
from dataclasses import replace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import (
    closure,
    functional,
    ldraw,
    opportunities,
    parts,
    physical,
    repair,
    targets,
)
from pip_premium_chatgpt.engine import section_motion as sm

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
PAIR = """section("tower")
plate(-8,-4,0,16,8,0)
for i=0,4 do
 brick(-6,0,1+i*3,4,1,0)
 brick(2,0,1+i*3,4,1,0)
end
section("deck")
plate(-6,0,16,2,4,4)
for i=0,2 do plate(-6,i,17,2,1,4) end
section("arm")
plate(2,0,16,2,4,4)
for i=0,2 do plate(2,i,17,2,1,4) end
"""
FEATURES = [
    {"section": "deck", "mechanism": "pivot"},
    {"section": "arm", "mechanism": "swivel"},
]


def test_goal_selection_precedes_geometry_and_preserves_fixed_choice():
    assert opportunities.goal({"section": "hinged cover"}) == "close"
    assert opportunities.goal({"section": "hub", "mechanism": "roll"}) == "revolve"
    assert opportunities.functions(
        {"section": "arm", "mechanism": "fixed", "goal": "fold"}
    ) == ["fixed"]
    assert targets.hierarchy({"goal": "close"})["goal"] == "close"
    assert "goal" not in targets.hierarchy({"goal": "arbitrary"})


@geometry
def test_two_distinct_mechanisms_replay_and_report(tmp_path):
    d = repair.construct(PAIR)
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/design.lua").write_text(PAIR)
    key, fitted = sm.finish(tmp_path, "v1", d, {}, FEATURES)
    assert key == "motion"
    report = json.loads((tmp_path / "section-fits.json").read_text())
    assert len(report["installed"]) == 2
    assert [r["parts"][-1] for r in report["installed"]] == ["3938", "3679"]
    assert report["combinations"][-1]["mechanisms"] == 2
    assert all(r["status"] == "passed" for r in report["functional_goals"])
    assert fitted.report["assembly"]["replay_verified"]


@geometry
def test_conflict_only_rolls_back_new_load(monkeypatch):
    d = repair.construct(PAIR)
    rows, loads, _ = sm.evaluate(d, FEATURES)
    monkeypatch.setattr(sm, "compatible", lambda model, paths: len(paths) < 2)
    result, edits = sm.propose(d, rows, loads)
    assert len(edits) == 1 and rows["deck"]["decision"] == "installed"
    assert rows["arm"]["conflicts"] > 0
    assert result.ready() and result.parts[-1].part == "3938"


@geometry
def test_rotation_checks_all_quarters_and_fails_late_obstruction(monkeypatch):
    d = repair.construct(PAIR)
    rows, loads, _ = sm.evaluate(d, FEATURES)
    updated, _ = sm.propose(d, rows, loads)
    paths = []
    sm.measure(updated, physical.analyze(updated.parts, planning=False)[3], paths=paths)
    path = next(p for p in paths if p[2]["section"] == "arm")
    assert functional.check("revolve", updated.parts, path)[0] == "passed"
    samples = iter([17, 17, -1])
    monkeypatch.setattr(sm, "sampled_path", lambda *args: next(samples))
    status, reason = functional.check("revolve", updated.parts, path)
    assert status == "failed" and "3" in reason


def test_three_independent_motions_recheck_every_edge(monkeypatch):
    calls = []
    monkeypatch.setattr(sm.assemblies, "verified", lambda pose: True)
    monkeypatch.setattr(
        sm, "sampled_path", lambda a, ids, m, b: calls.append((a, b)) or 1
    )
    paths = [({i: i + 3}, {i: 1}, {}) for i in range(3)]
    assert sm.compatible([0, 0, 0], paths)
    assert len(calls) == 12
    assert not sm.compatible([0, 0, 0], [paths[0], paths[0]])
    monkeypatch.setattr(sm.assemblies, "verified", lambda pose: sum(pose) < 3)
    assert not sm.compatible([0, 0, 0], paths)


@geometry
def test_measuring_rim_rejects_gap_and_scales():
    for width, depth in ((10, 8), (18, 12)):
        frame = (0, width - 1, 0, depth - 1, 3, 14)
        skirt = closure.frame_parts(frame, 12, 70, [])
        assert closure.seams(skirt, range(len(skirt)), frame)
        raised = [replace(p, xyz=p.xyz - [0, 8, 0]) for p in skirt]
        assert not closure.seams(raised, range(len(skirt)), frame)


@geometry
def test_exact_neutral_bearing_only():
    host = ldraw.Instance(
        "3937", parts.match("3937", 0), np.zeros(3), np.eye(3), "hinge"
    )
    leaf = parts.pivot_lid(host, 0)
    assert physical.analyze([host, leaf])[0]["tilt_hinges"] == 1
    assert (
        physical.analyze([host, replace(leaf, xyz=leaf.xyz + [0, 0, 1])])[0][
            "tilt_hinges"
        ]
        == 0
    )


@geometry
def test_rotation_does_not_prove_closure_or_lifting():
    d = repair.construct(PAIR)
    rows, loads, _ = sm.evaluate(d, FEATURES)
    fitted, _ = sm.propose(d, rows, loads)
    paths = []
    sm.measure(fitted, physical.analyze(fitted.parts, planning=False)[3], paths=paths)
    goals = [
        {"section": "deck", "goal": "close"},
        {"section": "arm", "goal": "lift"},
        {"section": "cargo", "goal": "fold"},
    ]
    assert [g["status"] for g in functional.verify(fitted, goals, paths)] == [
        "unverified",
        "failed",
        "unverified",
    ]


@geometry
def test_requested_payload_and_automatic_second_joint_round_trip(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import assemblies, assembly_payload

    reviewed = opportunities.catalog()
    hinge = assemblies.resolve("classic-turbo:6b8aa23276d98427")
    monkeypatch.setattr(opportunities, "catalog", lambda: [hinge.describe(), *reviewed])

    code = (
        PAIR.split('section("deck")')[0]
        + 'section("arm")'
        + PAIR.split('section("arm")')[1]
        + """section("pivots")
preferPart("3937",-6,0,16,0,"B","rear hinge","3004",0)
flagMount("3937","leaves carrying the deck","raise deck","flat platform")
section("deck surface")
plate(-6,2,1,4,2,0)
"""
    )
    d = repair.construct(code)
    (tmp_path / "original").mkdir()
    (tmp_path / "original/design.lua").write_text(code)
    records = {}
    key, with_payload = assembly_payload.automate(tmp_path, "original", d, records)
    assert key == "fitted"
    key, complete = sm.finish(tmp_path, key, with_payload, records, FEATURES)
    assert key == "motion"
    assert complete.report["payload_transfer"]["pieces"] == 1
    assert complete.report["retrofits"][0]["section"] == "arm"
    program = (tmp_path / key / "design.lua").read_text()
    assert program.index("carryPayload(") < program.index("seatSection(")
    assert [p.line() for p in repair.construct(program).parts] == [
        p.line() for p in complete.parts
    ]
