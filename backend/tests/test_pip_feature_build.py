"""Offline control-flow and real-geometry regressions. Scripted approvals never count as benchmark wins."""

import json
import sqlite3
import sys
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from pip_agent.ldraw import default_library_dir
from pip_premium import (
    agent,
    feature_build,
    feature_plan,
    focus_plan,
    interfaces,
    job_cost,
    refinement,
    registration,
    subassemblies,
    systems,
)
from pip_premium.assembly import inspect
from pip_premium.focus_plan import Reference, StopBuild
from pip_premium.geometry import Library, Piece, expand, sections
from pip_premium.tools import Studio
from src.utils.parts_catalog import CatalogPart, PartsCatalog


def answer(value):
    block = SimpleNamespace(type="text", text=value if isinstance(value, str) else json.dumps(value))
    return SimpleNamespace(stop_reason="end_turn", content=[block])


def verdict(complete, weakest=2):
    block = SimpleNamespace(
        type="tool_use",
        name="assess",
        input={
            "choice": "new" if complete else "neither",
            "complete": complete,
            "feedback": "Layer the pedestals.",
            "weakest": weakest,
            "finish": 4,
            "complexity": 3,
            "parts": 5,
        },
    )
    return SimpleNamespace(stop_reason="tool_use", content=[block])


def scripted(tmp_path):
    session = Mock(directory=tmp_path, on_event=None, remaining=Decimal("1.50"))
    session.count.return_value = 1000
    return session


def test_unknown_meter_or_interrupted_provider_fails_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("PIP_FEATURE_LEDGER_DIR", raising=False)
    with pytest.raises(ValueError, match="metered"):
        job_cost.JobCost.configured("a")
    args = (tmp_path / "cost", "job", Decimal(".00001"), Decimal(".01"))
    cost = job_cost.JobCost(*args)
    cost.record("builder", {"request_max_tokens": 1000})
    with pytest.raises(StopBuild, match="unreconciled"):
        cost.check()
    cost.finish(False)
    with pytest.raises(ValueError, match="unreconciled"):
        job_cost.JobCost(*args)


def test_persistent_usage_covers_retries_charge_on_cancellation_and_one_delivery(tmp_path):
    args = (tmp_path / "cost", "job", Decimal(".00002"), Decimal(".01"))
    cost = job_cost.JobCost(*args)
    session = job_cost.MeteredSession(None, tmp_path, Mock(side_effect=RuntimeError("cancelled")), cost)
    usage = {k: 1000 for k in agent.RATES}
    with pytest.raises(RuntimeError, match="cancelled"):
        session.event(usage=usage)
    cost.finish(False)
    retry = job_cost.JobCost(*args)
    assert retry.model == agent.price(usage) and retry.other > 0
    with pytest.raises(ValueError, match="active"):
        job_cost.JobCost(*args)
    retry.finish(True)
    with sqlite3.connect(args[0]) as db:
        state, ai, other = db.execute("SELECT state, ai, other FROM jobs").fetchone()
        assert state == "delivered" and Decimal(ai) == agent.price(usage) and Decimal(other) > Decimal(".01")
    with pytest.raises(ValueError, match="delivered"):
        job_cost.JobCost(*args)


def test_meter_reserves_compute_and_blocks_overpriced_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(job_cost, "monotonic", lambda: 0)
    cost = job_cost.JobCost(tmp_path / "cost", "job", Decimal(".01"), Decimal(".01"))
    session = job_cost.MeteredSession(Mock(), tmp_path, None, cost)
    assert session.remaining == Decimal("1.5")
    monkeypatch.setattr(job_cost, "monotonic", lambda: 180)
    assert session.remaining == Decimal(".03")
    with pytest.raises(StopBuild):
        session.send({"model": agent.MODEL}, 10000, 500)
    session.client.messages.stream.assert_not_called()


def test_planner_can_use_the_last_preview_but_still_limits_each_builder_to_two():
    module = {"name": "frame", "brief": "frame", "box": (0, 0, 5, 1, 0, 1), "checks": ["flat"]}
    layout = interfaces.Layout(rules="flat", modules=[dict(module, studies=[1, 30])])
    assert layout.modules[0].studies == [1, 30]
    for rejected in ([0], [31], [1, 1], [1, 2, 3]):
        with pytest.raises(ValueError):
            interfaces.Layout(rules="flat", modules=[dict(module, studies=rejected)])


def test_stud_shifts_proper_rotations_handed_pairs_and_unverified_mirror():
    original = Piece("43722.dat", 4, np.array([10, -8, 10]), np.eye(3))
    transform = interfaces.Copy(shift=(2, -1, 3), pivot=(1, 1, 0), yaw=90, mirror=True)
    (reflected,) = transform.place([original])
    assert reflected.name == "43723.dat"
    assert np.linalg.det(reflected.rotation) == pytest.approx(1)
    assert reflected.xyz == pytest.approx([50, -32, -10])
    assert original.xyz.tolist() == [10, -8, 10]
    original.name = "unknown.dat"
    with pytest.raises(ValueError, match="handed mate"):
        transform.place([original])
    with pytest.raises(ValueError):
        interfaces.Copy(shift=(0, 0, float("inf")))


def test_failed_fourth_instance_never_commits_partial_copies(monkeypatch):
    first = interfaces.Design(name="base", brief="flat", box=(0, 0, 5, 1, 0, 1), checks=["flat"])
    module = interfaces.Design(
        name="tile",
        brief="flat",
        box=(0, 0, 1, 1, 1, 2),
        checks=["flat"],
        mount=interfaces.Mount(parent=1, stud=(0, 0, 1), clearance="top"),
        copies=[interfaces.Copy(shift=(x, 0, 0)) for x in range(1, 4)],
    )
    plan = interfaces.Layout(rules="flat", modules=[first, module])
    monkeypatch.setattr(interfaces, "_check_parent", Mock())
    original = Piece("3005.dat", 4, np.zeros(3), np.eye(3))
    previous = ["previous"]
    check = Mock(side_effect=[1, 2, 3, ValueError("fourth collides")])
    monkeypatch.setattr(interfaces.modules, "check", check)
    with pytest.raises(ValueError, match="fourth"):
        interfaces.check_instances(Mock(), plan, 1, previous, [original])
    assert previous == ["previous"] and check.call_count == 4


def test_inventory_balance_per_copy_and_scope_restoration():
    inventory = PartsCatalog(
        [CatalogPart(pid, 4, "plate", "shared stock", None, None, 5) for pid in ("3023", "3023b")]
    )
    refs = {"refs/stock.json": '{"3023":[4]}'}
    titles = {"3023.dat": "plate", "3023b.dat": "plate"}
    studio = SimpleNamespace(ws=SimpleNamespace(references=refs), lib=SimpleNamespace(titles=titles))
    part = Piece("3023.dat", 4, np.zeros(3), np.eye(3))
    with feature_build.remaining_stock(studio, inventory, [part], 4) as stock:
        assert dict(stock) == {"3023": [4], "3023b": [4]}
        assert set(refs["refs/inventory.csv"].splitlines()) == {
            "part_id,color,quantity,pool",
            "3023,4,1,0",
            "3023b,4,1,0",
        }
    with feature_build.remaining_stock(studio, inventory, [part, part], 4) as stock:
        assert not stock
    assert refs == {"refs/stock.json": '{"3023":[4]}'}


def test_no_approval_when_review_truncated_or_wrong_response(tmp_path, monkeypatch):
    monkeypatch.setattr(feature_build, "render", lambda *a, **kw: None)
    monkeypatch.setattr(feature_build, "encode_image", lambda _: {"type": "image"})
    session = scripted(tmp_path)
    plan = SimpleNamespace(modules=[SimpleNamespace(name="Body")])
    session.send.return_value = answer("PASS")
    with pytest.raises(StopBuild, match="verdict"):
        feature_build._verdict(session, Mock(), Reference([], "Body"), plan, [])


def test_closed_ledger_after_worker_interrupt_or_partial_upload(tmp_path):
    args = (tmp_path / "db", "pilot", Decimal("0.0001"), Decimal("0.12"))
    job_cost.JobCost(*args).finish(False, uploading=True)
    retry = job_cost.JobCost(*args)
    assert retry.other >= Decimal("0.12")
    retry.finish(False, interrupted=True)
    with pytest.raises(ValueError, match="unreconciled"):
        job_cost.JobCost(*args)


def test_copy_rejects_unmodeled_transform_and_unknown_mount():
    with pytest.raises(ValueError, match="Extra"):
        interfaces.Copy(shift=(0, 0, 0), rotation=[0] * 9)
    with pytest.raises(ValueError, match="unit"):
        interfaces.Mount(parent=1, outward=(0, -1, 1), clearance="rear")
    with pytest.raises(ValueError, match="stud"):
        interfaces.Mount(parent=1, clearance="rear")


def test_builder_filters_colors_for_later_study_without_changing_original():
    record = {"rows": [["3005", 4, [0, 0, 0], "I", [], [4]]], "stock_gaps": 0}
    examples = {2: (record, {"type": "image"})}
    note, _ = feature_build.evidence.for_builder(examples, [2], {"3005": [15]})
    assert '"I",[],[15]' in note["text"] and "stock_gaps" not in note["text"]
    assert record["rows"][0][-1] == [4]


@pytest.fixture
def stand_inputs():
    brief = {
        "vision": "small stand",
        "scale": "two",
        "palette": "teal",
        "landmarks": ["cap"],
        "exclusions": [],
        "questions": [{"feature": "support", "subject": "stand", "technique": "round"}],
    }
    layout = {
        "rules": "compact",
        "modules": [{"name": "post", "box": [0, 0, 2, 2, 0, 3], "brief": "upright", "checks": ["cap"]}],
    }
    return brief, layout


@pytest.mark.parametrize("truncated", [True, False])
def test_layout_retry_keeps_customer_and_numbered_evidence(tmp_path, monkeypatch, stand_inputs, truncated):
    session = scripted(tmp_path)
    brief, layout = stand_inputs
    customer, board = [{"type": "image", "source": name} for name in ("photo", "donor")]
    caption = focus_plan.text("Study 1, roof")
    monkeypatch.setattr(feature_plan.evidence, "shortlist", lambda *a, **kw: (None, {}, [caption, board]))
    monkeypatch.setattr(feature_plan.evidence, "select", lambda *a: ({}, ""))
    first = answer({"rules": "wrong draft"})
    if truncated:
        first.stop_reason = "max_tokens"
    session.send.side_effect = [answer(brief), first, answer(layout), answer("PASS")]
    studio = Mock(shelf=None)
    studio.search_parts_semantic.return_value = []
    ref, _, _ = feature_plan.prepare(session, studio, [focus_plan.text("A stand"), customer], "")
    _, initial, retry, check = session.send.call_args_list
    assert initial.args[2] == 6000 and initial.kwargs["effort"] == "low"
    assert board in initial.args[0]["messages"][0]["content"]
    content = retry.args[0]["messages"][0]["content"]
    assert customer in content and caption in content
    assert (board in content) is not truncated
    assert ("wrong draft" in str(content)) is not truncated
    assert customer in ref.content and board not in ref.content
    assert board not in check.args[0]["messages"][0]["content"]


def test_silhouette_replans_only_once_and_then_stops(tmp_path, stand_inputs):
    session = scripted(tmp_path)
    brief, layout = stand_inputs
    session.send.side_effect = list(map(answer, [brief, layout, "Wrong proportions", layout, "Foot missing"]))
    studio = Mock(shelf=None)
    studio.search_parts_semantic.return_value = []
    with pytest.raises(StopBuild, match="silhouette"):
        feature_plan.prepare(session, studio, "A desk stand", "")
    assert session.send.call_count == 5
    assert (tmp_path / "layout-2.png").is_file()


requires_guest = pytest.mark.skipif(
    sys.platform != "darwin" or not (default_library_dir() / "parts/2458.dat").exists(),
    reason="macOS isolated guest and installed LDraw parts",
)


@pytest.fixture(scope="module")
def guest_library():
    if not (default_library_dir() / "parts/3020.dat").is_file():
        pytest.skip("needs installed LDraw geometry")
    return Library(default_library_dir())


@requires_guest
def test_local_revision_rechecks_the_unchanged_lid_and_only_rewrites_repeated_design(tmp_path, guest_library):
    studio = Studio(guest_library, {}, {})
    refinement.prepare(studio, {})
    studio.dual_resolution = True
    session = scripted(tmp_path)
    brief = {
        "vision": "teal box",
        "scale": "6x4",
        "palette": "teal and gold",
        "landmarks": ["crown"],
        "exclusions": [],
        "questions": [{"feature": "side stud", "subject": "box", "technique": "bracket", "span": 3}],
    }
    layout = {
        "rules": "6 by 4",
        "modules": [
            {"name": "Tray", "box": [0, 0, 6, 4, 0, 1], "brief": "6 by 4", "checks": ["flat"]},
            {
                "name": "Columns",
                "box": [1, 0, 1, 1, 1, 4],
                "brief": "Side stud",
                "checks": ["red"],
                "mount": {"parent": 1, "stud": [1, 0, 1], "clearance": "above"},
                "copies": [
                    {"shift": [3, 0, 0]},
                    {"pivot": [3, 2, 0], "shift": [0, 0, 0], "yaw": 180},
                    {"pivot": [3, 2, 0], "shift": [-3, 0, 0], "yaw": 180},
                ],
            },
            {
                "name": "Crown",
                "box": [0, 0, 6, 4, 4, 6],
                "brief": "6x4 lid",
                "checks": ["smooth"],
                "mount": {"parent": 2, "stud": [1, 0, 4], "clearance": "above"},
            },
        ],
    }

    def script(command):
        return answer("def build(m):\n    p,b,t,q=grid(m)\n    " + command)

    session.send.side_effect = [
        answer(brief),
        answer(layout),
        answer("PASS"),
        script("p(0,0,6,4,0,0)"),
        answer("PASS"),
        script("skin(m,facing(m,1,0,1,71),98138,4)"),
        answer("PASS"),
        script("p(0,0,6,4,4,0);t(0,0,6,4,5,3)"),
        answer("PASS"),
        verdict(False),
        script("skin(m,facing(m,1,0,1,71,spacer=14),98138,4)"),
        answer("PASS"),
        verdict(True),
    ]
    feature_build.construct(session, studio, "Teal jewel box with gold accents", None, False)
    assert studio.published
    parts = expand(sections(studio.instructions))
    assert len(parts) == 17
    # Two 4x2 tiles plus one rotated 2x4 still cover the unchanged 6x4 lid.
    assert sorted((p.name, tuple(p.xyz), p.rotation[0, 0]) for p in parts if p.color == 3) == [
        ("87079.dat", (40, -48, 20), 1),
        ("87079.dat", (40, -48, 60), 1),
        ("87079.dat", (100, -48, 40), 0),
    ]
    replays = [c.kwargs["replay"] for c in session.event.call_args_list if "replay" in c.kwargs]
    assert [(r["parts"], r["steps"], r["mounts"]) for r in replays] == [(13, 16, 5), (17, 20, 5)]
    assert "spacer=14" in (tmp_path / "section_2.py").read_text()
    assert [c.kwargs["effort"] for c in session.send.call_args_list] == (
        ["medium", "low", "medium"] + ["low", "medium"] * 3 + ["high", "low", "medium", "high"]
    )
    assert session.send.call_args_list[1].args[2] == 6000
    assert session.send.call_args_list[4].args[2] == 1500


@requires_guest
def test_measured_clip_angles_cylinders_and_surface_strips(guest_library):
    studio = Studio(guest_library, {}, {})
    refinement.prepare(studio, {})
    studio.measure_joints("3005 3024")
    for command in [
        "seat(m,3005,0,1,0,0);seat(m,3024,0,1,0,3,a=45)",
        *(f"pivot(m,0,0,0,tilt={angle},a=90,c=4)" for angle in (0, -45, 45, 90, -90, 180)),
        "drum(m,40,0,40,[(87081,0),(87081,0)])",
        "p(0,0,4,2,0,0);ribs(p,t,q,0,0,1,[3,4,6,8],[0,70])",
    ]:
        code = "def build(m):\n    p,b,t,q=grid(m)\n    " + command
        _, parts = systems.run_builder(studio, feature_build.HELPERS + "\n" + code)
        result = inspect(studio.profiles, parts, studio.validate_parts, dual=True)
        assert result.instructions, (command, result.report)


@pytest.mark.skipif(not (default_library_dir() / "parts/87081.dat").exists(), reason="installed LDraw parts")
def test_press_clearance_can_reorder_independent_trim_without_moving_a_single_part(guest_library):
    from pip_premium import kit
    from pip_premium.assembly import replay

    studio = Studio(guest_library, {}, {})
    refinement.prepare(studio, {})
    model = kit.Model()
    for part, y, x, z in [
        (87081, 0, 0, 0),
        (18674, -8, 0, 0),
        (4073, -16, 0, 0),
        (98138, -24, 0, 0),
        (98138, -8, 10, 30),
    ]:
        model.add(part, 0, x, y, z)
    guide = "\n0 STEP\n".join([*model.groups["main.ldr"], ""])
    parts = expand(sections(guide))
    stats = replay.verify(studio, parts, guide)
    assert stats["tight_access"] == [5]
    updated, stats = replay.improve_access(studio, parts, guide)
    assert updated != guide and not stats["tight_access"]
    assert replay.verify(studio, parts, updated)["parts"] == 5


def test_final_judge_gets_only_original_target_views_and_labels_and_rejects_malformed_rating(tmp_path, monkeypatch):
    monkeypatch.setattr(feature_build, "render", lambda *args, **kwargs: kwargs["yaw"])
    monkeypatch.setattr(feature_build, "encode_image", lambda yaw: {"type": "image", "yaw": yaw})
    session = scripted(tmp_path)
    plan = SimpleNamespace(modules=[SimpleNamespace(name="Body")])
    original = [{"type": "text", "text": "customer target"}]
    session.send.return_value = verdict(True, 1)
    ref = Reference(original, "internal donor description", "credits")
    assert feature_build._verdict(session, Mock(), ref, plan, [])["complete"]
    request = session.send.call_args.args[0]
    assert "customer target" in json.dumps(request) and "donor description" not in json.dumps(request)
    content = request["messages"][0]["content"]
    assert len([c for c in content if c["type"] == "image"]) == 4
    assert len(original) == 1
    session.send.return_value.content[0].input["finish"] = True
    with pytest.raises(StopBuild, match="no_final_verdict"):
        feature_build._verdict(session, Mock(), ref, plan, [])


def test_legacy_planning_and_builder_continuation_keep_default_effort(tmp_path):
    session = scripted(tmp_path)
    start = answer("def build(m):")
    start.stop_reason = "max_tokens"
    module = {"name": "post", "box": [0, 0, 2, 2, 0, 3], "brief": "upright", "checks": ["cap"]}
    session.send.side_effect = [answer(module), start, answer("    pass")]
    assert focus_plan.design(session, focus_plan.Module, "", [], 2600, Decimal(0)).name == "post"
    assert subassemblies.script(session, [], "", "", Decimal(0), "") == "def build(m):\n    pass"
    assert [c.kwargs["effort"] for c in session.send.call_args_list] == ["high", "medium", "medium"]


def test_truncated_low_effort_continuation_is_never_executed(tmp_path):
    session = scripted(tmp_path)
    reply = answer("def build(m):")
    reply.stop_reason = "max_tokens"
    session.send.return_value = reply
    with pytest.raises(ValueError, match="complete code"):
        subassemblies.script(session, [], "", "", Decimal(0), "", effort="low")
    assert [c.kwargs["effort"] for c in session.send.call_args_list] == ["low", "low"]


def test_repair_lists_remaining_palette_without_recoloring():
    ids = feature_build.Identities(SimpleNamespace(titles={}), {"3005": [4, 0]})
    piece = Piece("3005.dat", 14, np.zeros(3), np.eye(3))
    with pytest.raises(ValueError, match=r"3005 in 14 .*\[0, 4\]"):
        ids.resolve_all([piece, piece])
    assert piece.color == 14
    with pytest.raises(ValueError, match="no remaining stock"):
        ids.resolve_all([Piece("3004.dat", 14, np.zeros(3), np.eye(3))])


def test_detached_detail_trial_is_rigid_bounded_and_atomic():
    pieces = [Piece("3005.dat", 4, np.array([i * 20, 0, 0]), np.eye(3)) for i in range(7)]
    options = [{"shift": [0, 8, 0], "aligned": 1}]
    data = {"groups": [list(range(5)), [5, 6]], "translations": {1: options}, "conflicts": [], "locked": []}
    trial, shifts = registration.register(pieces, data)
    assert shifts == {5: (0, 8, 0), 6: (0, 8, 0)}
    assert [p.xyz[1] for p in trial] == [0] * 5 + [8, 8]
    assert all(p.xyz[1] == 0 for p in pieces)
    for change in [
        {"conflicts": [(0, 3)]},
        {"locked": [1]},
        {"groups": [list(range(5)), [5], [6]]},
        {"groups": [list(range(4)), [4, 5, 6]]},
    ]:
        assert registration.register(pieces, {**data, **change}) is None
    options.append({"shift": [0, -8, 0], "aligned": 1})
    assert registration.register(pieces, data) is None
    options[1]["shift"] = [-20, 0, 0]
    assert registration.register(pieces, data) is None
    options[1]["shift"] = [0, -8, 0]
    options[1]["aligned"] = 2
    assert registration.register(pieces, data)[1][5] == (0, -8, 0)
    for offset in [[0, 16, 0], [20, 0, 0], [10, -8, 0], [20, 0, 20], [np.nan, 0, 0], [0, 0, 0]]:
        options[:] = [{"shift": offset, "aligned": 1}]
        assert registration.register(pieces, data) is None


@requires_guest
@pytest.mark.parametrize("revise", [False, True])
def test_loose_tile_is_reseated_before_copies_approval_and_instruction_replay(tmp_path, guest_library, revise):
    studio = Studio(guest_library, {}, {})
    refinement.prepare(studio, {})
    studio.dual_resolution = True
    session = scripted(tmp_path)
    brief = {
        "vision": "two pads",
        "scale": "four",
        "palette": "black",
        "landmarks": ["cap"],
        "exclusions": [],
        "questions": [{"feature": "support", "subject": "stand", "technique": "round"}],
    }
    layout = {
        "rules": "compact",
        "modules": [
            {"name": "base", "box": [0, 0, 4, 2, 0, 1], "brief": "slab", "checks": ["flat"]},
            {
                "name": "pad",
                "box": [0, 0, 2, 2, 1, 4],
                "brief": "raised",
                "checks": ["cap"],
                "mount": {"parent": 1, "stud": [0, 0, 1], "clearance": "above"},
                "copies": [{"shift": [2, 0, 0]}],
            },
        ],
    }
    build = "def build(m):\n    p,b,t,q=grid(m)\n    "
    pad = "p(0,0,2,2,1,0);p(0,0,2,2,2,0);t(0,0,2,2,4,0)"
    corrected = pad.replace("2,2,4,0", "2,2,3,0")
    extra = [verdict(False), answer(build + corrected), answer("PASS")] if revise else []
    session.send.side_effect = [
        answer(brief),
        answer(layout),
        answer("PASS"),
        answer(build + "p(0,0,4,2,0,0)"),
        answer("PASS"),
        answer(build + pad),
        answer("PASS"),
        *extra,
        verdict(True),
    ]
    feature_build.construct(session, studio, "Two raised pads", None, False)
    assert studio.published and session.send.call_count == 8 + len(extra)
    parts = expand(sections(studio.instructions))
    assert len(parts) == 7
    assert sorted(tuple(p.xyz) for p in parts if p.name == "3068b.dat") == [(20, -32, 20), (60, -32, 20)]
    record = tmp_path / "section_2.registration.json"
    if revise:
        assert (tmp_path / "section_2.py").read_text() == build + corrected
        assert "Previously fitted" in str(session.send.call_args_list[8].args[0]["messages"])
        assert not record.exists()
    else:
        assert (tmp_path / "section_2.py").read_text() == build + pad
        assert json.loads(record.read_text()) == {"2": [0.0, 8.0, 0.0]}
    session.event.assert_any_call(registration_trial={2: (0, 8, 0)})
    assert any(c.kwargs.get("replay", {}).get("parts") == 7 for c in session.event.call_args_list)


def test_section_reviewer_sees_shared_motifs_and_future_sections_without_donor_material(tmp_path, monkeypatch):
    monkeypatch.setattr(subassemblies, "view", lambda *a, **kw: {"type": "image"})
    session = scripted(tmp_path)
    original = [{"type": "text", "text": "customer target"}]
    ref = Reference(original, "archive imagery", "credits")
    base = interfaces.Design(
        name="floor", box=(0, 0, 6, 3, 0, 2), brief="diagonal band", checks=["seams"], studies=[2]
    )
    roof = base.model_copy(update={"name": "roof", "brief": "separate work"})
    plan = SimpleNamespace(rules="Accent follows the left edge across all sections", modules=[base, roof])
    units = [SimpleNamespace(parts=[])]
    session.send.return_value = answer("PASS")
    feature_build._approve(session, Mock(), ref, plan, 0, units, Decimal(0))
    data = json.dumps(session.send.call_args.args[0]["messages"])
    assert all(t in data for t in ("customer target", "diagonal band", "roof", plan.rules))
    assert all(t not in data for t in ("archive imagery", "credits", "studies", "separate work"))
    assert len(original) == 1
    session.send.return_value = answer("Repair the seam")
    with pytest.raises(ValueError, match="Repair the seam"):
        feature_build._approve(session, Mock(), ref, plan, 0, units, Decimal(0))


def test_mount_alias_and_pivot_only_turn_keep_the_same_physical_contract():
    mount = interfaces.Mount.model_validate_json('{"parent":1,"withdraw":[1,0,0],"clearance":"outward"}')
    assert mount.outward == (1, 0, 0) and "withdraw" not in mount.model_dump()
    with pytest.raises(ValueError, match="Extra"):
        interfaces.Mount.model_validate({**mount.model_dump(), "withdraw": (0, -1, 0)})
    with pytest.raises(ValueError, match="unit"):
        interfaces.Mount.model_validate({"parent": 1, "withdraw": (1, 1, 0), "clearance": "out"})
    turn = interfaces.Copy(pivot=(4, 0, 0), yaw=180)
    assert turn.point(np.array([10, -8, 10])) == pytest.approx([150, -8, -10])
    data = {"name": "wing", "box": (0, 0, 2, 4, 1, 2), "brief": "layer", "checks": ["angle"]}
    assert interfaces.Design(**data, copies=[turn]).count == 2
    for copies in [[{}], [{"roll": 360}], [turn, {"yaw": -180, "shift": (8, 0, 0)}]]:
        with pytest.raises(ValueError, match="distinct placement"):
            interfaces.Design(**data, copies=copies)


@pytest.fixture
def mounted_trim(guest_library):
    from pip_premium.assembly import modules

    studio = Studio(guest_library, {}, {})
    refinement.prepare(studio, {})
    studio.dual_resolution = True
    foundation = interfaces.Design(name="deck", brief="bonded", checks=["flat"], box=(0, 0, 4, 2, 0, 1))
    trim = interfaces.Design(
        name="caps",
        brief="two separate caps",
        checks=["equal"],
        box=(0, 0, 2, 1, 1, 3),
        mount=interfaces.Mount(parent=1, stud=(0, 0, 1), clearance="top"),
        copies=[interfaces.Copy(shift=(2, 0, 0))],
    )
    plan = interfaces.Layout(rules="upright", modules=[foundation, trim])
    accepted = [modules.check(studio, [], [Piece("3020.dat", 0, np.array([40, -8, 20]), np.eye(3))])]
    details = [
        Piece(name, 0, np.array([x, y, 10]), np.eye(3))
        for x in (10, 30)
        for name, y in [("3024.dat", -16), ("3070b.dat", -24)]
    ]
    return studio, plan, accepted, details


def test_separate_details_and_repeated_copies_replay_as_independent_mounts(mounted_trim):
    from pip_premium.assembly import modules, replay

    studio, plan, accepted, details = mounted_trim
    units = interfaces.check_instances(studio, plan, 1, accepted, details)
    assert len(units) == 3 and len(accepted) == 1
    assert [len(section.parts) for section in modules.physical(units)] == [1, 2, 2, 2, 2]
    assert units[1].bounds[0] == pytest.approx(0, abs=0.02)
    model = modules.model(units)
    studio.ws.write("model.mpd", model)
    assert len(sections(model)) == 6
    stats = replay.verify(studio, expand(sections(model)), modules.guide(studio, units))
    assert stats["parts"] == 9 and stats["mounts"] == 4 and not stats["tight_access"]
    plan.modules[1].mount.stud = (0, 1, 1)
    with pytest.raises(ValueError):
        interfaces.check_instances(studio, plan, 1, accepted, details)


def test_separation_never_waives_floating_copy_axis_or_detachability_checks(mounted_trim, monkeypatch):
    from pip_premium.assembly import modules

    studio, plan, accepted, details = mounted_trim
    plan.lift = True
    with pytest.raises(modules.LooseSection):
        interfaces.check_instances(studio, plan, 1, accepted, details)
    plan.lift = False
    plan.modules[1].mount.outward = (1, 0, 0)
    with pytest.raises(ValueError, match="slide"):
        interfaces.check_instances(studio, plan, 1, accepted, details)
    plan.modules[1].mount.outward = None
    with monkeypatch.context() as m:
        m.setattr(interfaces, "MAX_UNITS", 4)
        with pytest.raises(modules.LooseSection):
            interfaces.check_instances(studio, plan, 1, accepted, details)
    plan.modules[1].copies = [interfaces.Copy(shift=(3, 0, 0))]
    with pytest.raises(ValueError, match="parent"):
        interfaces.check_instances(studio, plan, 1, accepted, details)
    plan.modules[1].copies = []
    for piece in details[-2:]:
        piece.xyz[0] += 80
    with pytest.raises(modules.LooseSection):
        interfaces.check_instances(studio, plan, 1, accepted, details)
    assert len(accepted) == 1
