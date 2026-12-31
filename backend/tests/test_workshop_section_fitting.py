"""Exercise the same geometry, replay, guides and private review path as Premium."""

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import (
    assemblies,
    assembly_library,
    audit,
    export,
    joint_repair,
    ldraw,
    opportunities,
    parts,
    physical,
    repair,
    targets,
    travel,
)
from pip_premium_chatgpt.engine import section_fitting as fitting

geometry = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
STAND = """section("anchor")
plate(0,0,0,6,6,0)
for h=1,13,3 do brick(0,0,h,2,1,4) end
"""
LOAD = (
    STAND
    + """section("paddle")
plate(0,0,16,2,1,4)
tile(0,0,17,2,1,4)
"""
)


def feature(name, method):
    return {
        "id": 1,
        "section": name,
        "detail": "test",
        "source": "request",
        "construction": {"method": method, "reason": "changes angle"},
    }


def test_evaluate_every_feature_and_reject_untrusted_method(monkeypatch):
    rows = targets.read_features(
        [
            feature("paddle", "tilt"),
            feature("opening", "unknown"),
            feature("post", "rigid"),
        ],
        [],
        [],
    )
    monkeypatch.setattr(opportunities.stock_choices, "search", lambda *a, **k: [])
    donor = {"section": "unrelated", "key": "review-abc:1", "ids": ["3937", "3938"]}
    plans = list(opportunities.evaluate(rows, [donor]))
    assert [p["method"] for p in plans] == ["tilt", "tilt", "rigid"]
    assert plans[0]["assemblies"] == ["review-abc:1"] and not plans[-1]["assemblies"]
    assert fitting.assessment("fixed: paddle", plans)["method"] == "rigid"


@geometry
@pytest.mark.parametrize("method", ["tilt", "locking", "clip", "ball", "spin", "side"])
def test_whole_section_moves_with_bearing_and_replays(method, tmp_path):
    source = LOAD
    if method == "spin":
        source = LOAD.replace(",2,1,4)", ",2,2,4)")
    core = repair.construct(source)
    args = next(fitting.proposals(core.parts, "paddle", method))
    code = source + "fitSection(" + json.dumps(args)[1:-1] + ")"
    fitted = repair.construct(code)
    assert fitted.ready()
    assert [p.part for p in fitted.parts[-2:]] == [p.part for p in core.parts[-2:]]
    if method == "side":
        assert [p.part for p in fitted.parts[-4:-2]] == ["87087", "87087"]
        assert fitted.parts[-1].matrix[1, 1] == 0
    else:
        (motion,) = fitting.moves(fitted)
        assert motion["verified"] and motion["moving"] == 3
        assert motion["sections"] == ["paddle"] and motion["alternate_replayed"]
        assert motion["sweep_intervals"] >= abs(motion["travel_deg"]) * 2
    export.export(fitted, tmp_path / "guide", size=240)
    assert audit.verify(tmp_path / "guide")["parts"] == len(fitted.parts)


@geometry
def test_summary_chooses_a_checked_donor_without_a_mount_request(tmp_path):
    src = tmp_path / "v1"
    src.mkdir()
    (src / "design.lua").write_text(LOAD)
    donor = next(
        m for m in assemblies.extract("ring-necked-pheasant").values() if m.leaves
    )
    (tmp_path / "assembly-options.json").write_text(json.dumps([donor.describe()]))
    design = SimpleNamespace(path=tmp_path, target=[feature("paddle", "locking")])
    result, draft = fitting.automate(design, "v1", repair.construct(LOAD), {})
    assert result == "mounted"
    assert draft.report["locking_hinges"] == 1
    body = (tmp_path / result / "design.lua").read_text()
    assert donor.key in body
    assert [p.line() for p in draft.parts] == [
        p.line() for p in repair.construct(body).parts
    ]
    with pytest.raises(ValueError):
        repair.construct(body.replace(donor.key, donor.key + "x"))
    assert assembly_library.collect(draft)["items"]


@geometry
def test_preserve_connected_core_if_no_valid_site(tmp_path):
    source = 'section("base") plate(0,0,0,2,2,4) section("paddle") tile(0,0,1,1,1,0)'
    draft = repair.construct(source)
    design = SimpleNamespace(path=tmp_path, target=[feature("paddle", "locking")])
    result, same = fitting.automate(design, "v1", draft, {})
    assert result == "v1" and same is draft
    assert (
        json.loads((tmp_path / "section-fitting.json").read_text())["installed"] == []
    )
    with pytest.raises(ValueError):
        repair.construct(source + " fitSection('paddle','tilt')")


@geometry
def test_repair_outward_socket_on_whole_disconnected_panel():
    d = repair.construct(STAND)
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
    assert fitting.moves(fixed)[0]["moving"] == 3
    assert np.array_equal(
        fixed.parts[-3].xyz - fixed.parts[-4].xyz, model[-1].xyz - model[-2].xyz
    )
    assert model[-3].part == "14418"


@geometry
def test_rigid_bypass_cannot_count_as_moving():
    draft = repair.construct(LOAD)
    candidate = fitting.apply(
        draft, next(fitting.proposals(draft.parts, "paddle", "tilt"))
    )
    graph = physical.analyze(candidate.parts, planning=False)[3]
    pairs = travel.bearings(candidate.parts, candidate.report, graph)
    graph[0][len(graph) - 1] = 1
    graph[-1][0] = 1
    assert not travel.test_motion(candidate.parts, graph, pairs, next(iter(pairs)))


@geometry
@pytest.mark.parametrize(
    "number", ["18977", "15413", "41897", "10928", "10247", "10884"]
)
def test_retains_shaft_or_adapter_between_host_and_load(number):
    m = assemblies.compose(number)
    assert m and len(m.pieces) >= 3 and assemblies.preflight(m)
    assert number in [p.part for p in m.pieces]
    assert assemblies.resolve(m.key).key == m.key


@geometry
def test_bridge_an_exposed_pair_to_a_wider_donor():
    donor = max(
        (m for m in assemblies.extract("ring-necked-pheasant").values() if m.leaves),
        key=lambda m: len(m.pieces),
    )
    source = STAND + f'graft("{donor.key}",0,0,16,16,"B")'
    fitted = repair.construct(source)
    (action,) = fitted.report["assembly_transfers"]
    assert action["installed"] and action["resolved"] == donor.key
    assert len(action["adapters"]) == 1 and action["adapters"][0].endswith("3710.dat")
    assert fitted.report["assembly"]["replay_verified"]
    (motion,) = fitting.moves(fitted)
    assert motion["verified"] and motion["bearings"] == 2


@geometry
def test_negative_balance_is_advisory_and_guide_directions_are_checked(tmp_path):
    draft = repair.construct("brick(0,0,0,2,1,0) plate(0,0,3,8,1,0)")
    assert draft.ready() and draft.report["stability_margin_ldu"] < 0
    folder = tmp_path / "guide"
    export.export(draft, folder, size=240)
    path = folder / "model.ldr"
    assert "0 !BRICKBUILDER APPROACH" in path.read_text()
    path.write_text(
        path.read_text().replace(
            "0 !BRICKBUILDER APPROACH", "0 !BRICKBUILDER APPROACH 1", 1
        )
    )
    with pytest.raises(ValueError, match="Viewer steps"):
        audit.verify(folder)


@geometry
def test_panel_motion_needs_permission_and_replays_as_one_load(tmp_path):
    src = tmp_path / "first"
    src.mkdir()
    code = (
        STAND
        + """section("folding panel")
plate(0,0,16,2,2,4)
tile(0,0,17,2,2,4)"""
    )
    original = repair.construct(code)
    args = next(fitting.proposals(original.parts, "folding panel", "side"))
    code += "\nfitSection(" + json.dumps(args)[1:-1] + ")"
    (src / "design.lua").write_text(code)
    rigid = repair.construct(code)
    design = SimpleNamespace(path=tmp_path, target=[feature("folding panel", "rigid")])
    assert fitting.automate(design, "first", rigid, {})[0] == "first"
    design.target = []
    result, fitted = fitting.automate(design, "first", rigid, {})
    assert result == "mounted"
    record = json.loads((tmp_path / "section-fitting.json").read_text())
    assert record["verified"]["pivots"] == 1 and record["installed"][0][1] == "pivot"
    assert fitting.moves(fitted)[0]["moving"] == 3


@geometry
def test_multi_axis_pose_checks_registered_frames_and_attached_equipment():
    source = """adaptFigure("rest")
tintRange(1,2,1)
omitRange(138,139)
fitLocal(128,"3023b",1,0,-8,0)"""
    draft = repair.construct(source)
    rows = fitting.moves(draft)
    assert {"bar", "hinge", "clip"} <= {row["kind"] for row in rows}
    assert all(row["alternate_replayed"] and row["moving"] > 1 for row in rows)
    checks = [{"section": name} for name in {p.section for p in draft.parts}]
    fitting.evidence(draft, checks, motion=rows)
    assert any(row["connections"].get("ball") for row in checks)
    assert any(row["moved_by"] for row in checks)


def test_reject_translation_along_axis():
    host = ldraw.Instance("hinge", 0, np.zeros(3), np.eye(3))
    fixture = {
        "kind": "hinge",
        "part": "hinge",
        "rotation": parts.tilt_rotation(30).ravel(),
        "offset": [1, 0, 0],
    }
    assert not list(travel.registered_axes(host, host, "hinge", [fixture]))


def test_index_alone_cannot_grant_review_access(tmp_path, monkeypatch):
    index = tmp_path / "assembly-library.json"
    index.write_text(
        json.dumps(
            [{"key": "review-unapproved:abc", "ids": ["3937"], "section": "fold"}]
        )
    )
    monkeypatch.setattr(assembly_library, "snapshot", dict)
    monkeypatch.setattr(opportunities, "library", lambda: ())
    monkeypatch.setattr(assemblies, "inventions", lambda _: ())
    monkeypatch.setattr(opportunities.stock_choices, "search", lambda *a, **k: [])
    design = SimpleNamespace(
        path=tmp_path,
        target=[feature("fold", "tilt")],
        o=SimpleNamespace(prompt="fold"),
    )
    assert "review-unapproved" not in opportunities.guidance(design, index)
    assert not json.loads((tmp_path / "assembly-options.json").read_text())


def test_skip_cosmetic_spinners_on_a_fixed_load():
    model = [SimpleNamespace(section="yoke") for _ in range(10)]
    assert not fitting.carries_section(model, {0, 1}, "yoke", 10)
    assert fitting.carries_section(model, set(range(5)), "yoke", 10)
    assert "panel" in fitting.terms("forepanels")


@geometry
def test_quarter_turn_available_when_partial_axle_poses_are_blocked(monkeypatch):
    source = LOAD.replace(",2,1,4)", ",2,2,4)")
    core = repair.construct(source)
    candidate = fitting.apply(
        core, next(fitting.proposals(core.parts, "paddle", "spin"))
    )
    check = travel.motion._check_arc

    def only_quarter(*args, **kwargs):
        if abs(args[4]) != 90:
            raise ValueError("Unsupported endpoint")
        return check(*args, **kwargs)

    monkeypatch.setattr(travel.motion, "_check_arc", only_quarter)
    assert abs(fitting.moves(candidate)[0]["travel_deg"]) == 90
