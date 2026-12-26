"""Cost, layout, connector and real-library regressions for the opt-in engine."""

import json
import sys
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import pytest
from pip_agent.ldraw import default_library_dir
from pip_premium import agent, generation, kit, refinement, research, systems
from pip_premium.assembly.wheels import WheelFits, axle_fit
from pip_premium.candidate import assembly, build, interfaces, pipeline, plan
from pip_premium.candidate.ledger import CAPS, Ledger, Meter
from pip_premium.focus_plan import StopBuild, request, text
from pip_premium.geometry import expand, placement, poses, sections
from pip_premium.tools import Studio


def test_restarts_do_not_reset_reservations_or_charges(tmp_path):
    first = Meter(None, tmp_path)
    second = Meter(None, tmp_path)
    first.allocate("repair", "repair_0")
    usage = {
        "input_tokens": 101,
        "output_tokens": 200,
        "cache_creation_input_tokens": 210,
        "cache_read_input_tokens": 7,
    }
    first._invoke = lambda *_a, **_k: SimpleNamespace(
        model=agent.MODEL, stop_reason="max_tokens", usage=SimpleNamespace(model_dump=lambda **kw: usage)
    )
    query = request("system", [text("user"), {"type": "image"}])
    first.send(query, 1000, 1000)
    restart = Meter(None, tmp_path)
    assert restart.spent == agent.price(usage)
    assert restart.ledger.summary()[0]["images"] == 1
    assert restart.ledger.summary()[0]["status"] == "max_tokens"
    second.allocate("build", "design")
    second._invoke = lambda *_a, **_k: (_ for _ in ()).throw(TimeoutError())
    with pytest.raises(StopBuild, match="unsettled"):
        second.send(query, 1000, 1000)
    assert second.spent > restart.spent
    with pytest.raises(StopBuild, match="unsettled"):
        restart.send(query, 1000, 1000)


def test_cost_reservations_are_atomic_and_protect_unfinished_work(tmp_path):
    path = tmp_path / "charges.sqlite3"
    a, b = Ledger(path), Ledger(path)
    assert sum(CAPS.values()) == Decimal("1.50")
    with pytest.raises(StopBuild, match="budget"):
        a.reserve("first", "build", 6000, 4, 4000, Decimal("0.65"))
    call = a.reserve("first", "build", 1000, 1, 1000, 0)
    with pytest.raises(StopBuild, match="unsettled"):
        b.reserve("second", "repair", 1000, 1, 1000, 0)
    with pytest.raises(StopBuild, match="authorization"):
        a.settle(call, "end_turn", {"input_tokens": 10000, "output_tokens": 1000})
    with pytest.raises(StopBuild, match="unsettled"):
        b.reserve("second", "build", 100, 1, 1000, 0)


def test_study_prefers_two_different_techniques_over_incidental_subjects():
    shelf = SimpleNamespace(
        descriptions={"a": "container ship", "b": "eagle", "c": "flying bird"},
        assemblies={
            "a#hold.ldr": "container ship heavy cargo",
            "b#wing.ldr": "wing wedge",
            "b#wing2.ldr": "wing wedge",
            "c#wing.ldr": "layered feather wing",
        },
    )
    query = {"set": "clockwork owl", "feature": "wing", "parts": "layered wedge"}
    found = list(research.select(shelf, [query], per_feature=3, require_technique=True))
    assert {p for _, p, _ in found} == {"b", "c"} and len(found) == 2


def test_layout_rejects_backward_module_reservations():
    task = {
        "name": "core",
        "brief": "open",
        "checks": ["flat"],
        "box": (0.0, 0.0, 2.0, 2.0, 0.0, 1.0),
        "reserve": [(0, 0.0, 0.0, 1.0)],
    }
    with pytest.raises(ValueError, match="later task"):
        plan.Plan(rules="base", modules=[task])


@pytest.mark.parametrize("gear", [3648, 3649, 6041, 41530])
def test_keyed_gear_checks_axial_engagement_key_and_concentricity(gear):
    def pair(rot, x=0, y=0):
        m = kit.Model()
        m.add(3707, 0, 0, 0, 0)
        m.add(gear, 71, x, y, 0, rot)
        return tuple(map(placement, m.groups["main.ldr"]))

    shaft, gear_part = pair(kit.ry(90))
    assert not axle_fit(shaft, gear_part)
    assert axle_fit(shaft, gear_part, gears=True)
    for invalid in [
        pair(kit.I),
        pair(kit.mul(kit.rx(45), kit.ry(90))),
        pair(kit.ry(90), 90),
        pair(kit.ry(90), 0, 1),
    ]:
        assert not axle_fit(*invalid, gears=True)


@pytest.fixture(scope="module")
def real_studio():
    if sys.platform != "darwin" or not (default_library_dir() / "LDConfig.ldr").exists():
        pytest.skip("Requires local LDraw and the macOS guest sandbox")
    s = Studio(generation._library(), {}, {}, validate_parts=generation._editable)
    s.profiles.wheels = WheelFits(s.lib, gears=True)
    s.dual_resolution = True
    s.profiles.pair_tests = {}
    refinement.prepare(s, {})
    interfaces.setup(s)
    return s


@pytest.mark.parametrize("name,count", [("car", 153), ("leg", 92), ("wing", 14), ("axle", 13)])
def test_physical_fixtures(real_studio, name, count):
    code = (Path(__file__).parent / "fixtures/pip-premium" / f"{name}.py").read_text()
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\nOPTION=0\n" + code))
    task = assembly.check_task(real_studio, [], groups, name)
    source, guide = assembly.final(real_studio, [task])
    assert len(task.parts) == count
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    if name == "leg":
        assert guide.count("COPY 4 4") == 3
    if name == "car":
        assert guide.count("COPY 4 4") == 2


def test_future_access_side_ports_and_supplier_aliases(real_studio):
    s = real_studio
    assert pipeline.supplier_aliases(s, None)
    assert not pipeline.supplier_aliases(s, object())
    layout = plan.Plan.model_validate_json(
        json.dumps(
            {
                "rules": "flat",
                "modules": [
                    {
                        "name": "base",
                        "brief": "wall",
                        "checks": ["flat"],
                        "box": [0, 0, 2, 1, 0, 3],
                        "reserve": [[1, 0, 0, 3]],
                    },
                    {"name": "cap", "brief": "top", "checks": ["flat"], "box": [0, 0, 2, 1, 3, 4]},
                ],
            }
        )
    )

    def task(prev, line):
        code = build.SOURCE + "\ndef build(m):\n    p,b,t,q=grid(m)\n    " + line
        return assembly.check_task(s, prev, sections(systems.run_guest(s, code)), "test")

    first = task([], "q(30414,0,0,0,0)")
    assert any(k == "stud" and a[2] == -1 for _, k, _, _, a in interfaces.open_ports(s, first.parts))
    interfaces.reservations(s, [first], layout)
    second = task([first], "p(0,0,2,1,3,0)")
    interfaces.reservations(s, [first, second], layout)
    with pytest.raises(ValueError, match="engage"):
        interfaces.reservations(s, [first, task([first], "p(2,0,2,1,3,0)")], layout)
    with pytest.raises(ValueError, match="free"):
        interfaces.reservations(s, [task([], "q(30414,0,0,0,0);t(0,0,1,1,3,0)")], layout)


def test_local_panel_selection_retests_both_finishes_and_seat_spacers(real_studio):
    layout = plan.Plan.model_validate_json(
        json.dumps(
            {
                "rules": "core",
                "modules": [
                    {
                        "name": "panel",
                        "brief": "trim",
                        "checks": ["two rows"],
                        "box": [0, 0, 4, 1, 0, 7],
                        "reserve": [[1, 0, 0, 7]],
                    },
                    {"name": "cap", "brief": "cap", "checks": ["plate"], "box": [0, 0, 1, 1, 7, 8]},
                ],
            }
        )
    )
    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,4,1,0,0)
    for x,rows in [(0,1),(2,2)]:
        anchors=panel_mount(m,x,0,1,0,rows)
        panel(m,anchors,71,rows)
"""
    choices = build.proposals(real_studio, [], layout, code)
    assert len(choices) == 2
    assert {p.name for t in choices for p in t.parts} >= {"3069b.dat", "2412b.dat", "3024.dat"}
    for task in choices:
        assert len(task.parts) == 13
        interfaces.reservations(real_studio, [task], layout)
        more = build.proposals(real_studio, [task], layout, "def build(m):\n    grid(m)[0](0,0,1,1,7,0)")
        assert len(more) == 1


def test_truncated_calls_are_simplified_then_stopped(monkeypatch, tmp_path):
    monkeypatch.setattr(build, "context", lambda *args: ([text("customer")], [text("optional study")]))
    requests = []

    def truncate(session, req, *args):
        requests.append(req["messages"][0]["content"])
        return SimpleNamespace(content=[], stop_reason="max_tokens")

    monkeypatch.setattr(build, "send", truncate)
    session = Meter(None, tmp_path)
    with pytest.raises(build.TaskFailure):
        build.design(session, None, None, None, SimpleNamespace(modules=[None]), [], "", set())
    assert len(requests) == 2
    assert requests[1][0] == text("customer")
    assert text("optional study") not in requests[1]
    assert "Simplify" in requests[1][-1]["text"]


def test_release_gate_counts_attempts_ties_and_unpriced_work():
    from pip_premium.candidate.benchmark import ARMS, TRIALS
    from pip_premium.candidate.evaluation import AXES, COMPETITORS, gate

    priced = {"compute_usd": "0.23", "delivery_usd": "0.08"}
    costs = dict.fromkeys(TRIALS, priced)
    proof = dict.fromkeys(["car", "leg", "wing", "axle"], True)
    jobs = {
        (key, arm): {
            "arm": arm,
            "settled": True,
            "model_usd": "1.20",
            "approved": True,
            "replay": True,
            "verification": {"steps": 40, "components": 1, "collisions": 0},
        }
        for key in TRIALS
        for arm in ARMS
    }
    ratings = {(key, arm): (True, dict.fromkeys(AXES, 1)) for key in TRIALS for arm in COMPETITORS}
    assert gate(jobs, ratings, costs, proof)["qualified"]
    for key in TRIALS[:13]:
        jobs[key, "baseline"]["approved"] = False
    unopposed = gate(jobs, ratings, costs, proof)
    assert unopposed["unopposed_completions"] == 13
    assert unopposed["comparisons"]["baseline"]["wins"] == 23
    assert not unopposed["qualified"]
    for key in TRIALS[:13]:
        jobs[key, "baseline"]["approved"] = True
    for key in TRIALS[:3]:
        jobs[key, "candidate"]["approved"] = False
    result = gate(jobs, ratings, costs, proof)
    assert result["verified"] == 33 and result["qualified"]
    assert Decimal(result["effective_usd"]) == Decimal("1.51") * 36 / 33
    assert result["comparisons"]["archive"]["wins"] == 33
    for key in TRIALS[-10:]:
        ratings[key, "archive"] = (False, dict.fromkeys(AXES, 0))
    assert not gate(jobs, ratings, costs, proof)["qualified"]
    assert not gate(jobs, ratings, {}, proof)["effective_usd"]
    jobs[TRIALS[-1], "candidate"]["verification"]["collisions"] = 1
    assert any("unsafe" in i for i in gate(jobs, ratings, costs, proof)["issues"])
    costs[TRIALS[-1]] = {"compute_usd": "0.72", "delivery_usd": "0.08"}
    assert any("over budget" in i for i in gate(jobs, ratings, costs, proof)["issues"])


def test_blind_vote_requires_three_scores_and_majority(tmp_path):
    from pip_premium.candidate.evaluation import COLUMNS, votes

    (tmp_path / "key.json").write_text(json.dumps({"x": ["Q01-1", "baseline", "right"]}))
    for i, winner in enumerate(("right", "tie", "right"), 1):
        (tmp_path / f"judge-{i}.csv").write_text(",".join(COLUMNS) + f"\nx,{winner},2,2,2,2,2,4,4,4,4,4\n")
    choice, delta = votes(tmp_path)["Q01-1", "baseline"]
    assert choice and delta["aesthetics"] == 2
    (tmp_path / "judge-1.csv").write_text(",".join(COLUMNS) + "\nx,tie,2,2,2,2,2,4,4,4,4,4\n")
    assert not votes(tmp_path)["Q01-1", "baseline"][0]
    (tmp_path / "judge-2.csv").write_text(",".join(COLUMNS) + "\nx,tie,2,2,2,2,2,4,4,4,4,6\n")
    assert not votes(tmp_path)


def test_job_record_keeps_original_prompt_and_hierarchy_statistics(tmp_path, monkeypatch):
    import csv

    from PIL import Image
    from pip_premium.candidate import benchmark, jobs

    path = tmp_path / "briefs.csv"
    with path.open("w") as f:
        w = csv.writer(f)
        w.writerow(["id", "prompt", "attachment", "compare_to"])
        for q in benchmark.SUBJECTS:
            w.writerow([q, "original " + q, "photo" if q == "Q11" else "", "private comparison"])
    image = tmp_path / "photo.png"
    Image.new("RGB", (8, 10)).save(image)
    root = tmp_path / "trial"
    benchmark.prepare(root, path, image)
    manifest = json.loads((root / "manifest.json").read_text())
    assert "private comparison" not in str(manifest)
    assert len(manifest["jobs"]) == 72 and len(manifest["holdout"]) >= 6
    with pytest.raises(FileExistsError):
        jobs.run_job(None, root, "baseline", "test")
    m = kit.Model()
    body = m.child("paired")
    body.add("plate", 4, 0, 0, 0)
    m.put(body)
    m.put(body, 2)
    m.save(tmp_path / "test.mpd")
    stats = jobs.metrics((tmp_path / "test.mpd").read_text(), SimpleNamespace(parts={("plate", 4): 1}))
    assert stats["reused_instances"] == stats["repeated_pieces"] == stats["depth"] == 1
    assert stats["pieces"] == stats["supplier_matches"] == 2


def test_reservation_adjustments_are_explicit_and_locked_after_approval(real_studio):
    layout = plan.Plan.model_validate_json(
        json.dumps(
            {
                "rules": "core",
                "modules": [
                    {
                        "name": "core",
                        "brief": "trim",
                        "checks": ["plate"],
                        "box": [0, 0, 3, 1, 0, 1],
                        "reserve": [[1, 2, 0, 1]],
                    },
                    {"name": "cap", "brief": "cap", "checks": ["plate"], "box": [0, 0, 3, 1, 1, 2]},
                ],
            }
        )
    )
    code = "def build(m):\n    grid(m)[0](0,0,2,1,0,0)"
    with pytest.raises(ValueError, match="free"):
        build.proposals(real_studio, [], layout, code)
    layout.modules[0].flexible_seats = True
    adjusted = build.proposals(real_studio, [], layout, code)[0]
    assert adjusted.adjusted_seats == ((1, 1, 0, 1),)
    assert layout.modules[0].reserve == [(1, 2, 0, 1)]
    with pytest.raises(ValueError, match="free"):
        build.proposals(real_studio, [], layout, code, locked=True)


def test_alternative_selection_excludes_invalid_geometry(real_studio):
    layout = plan.Plan(
        rules="core",
        modules=[
            {"name": "core", "brief": "plate", "checks": ["flat"], "box": (0.0, 0.0, 2.0, 1.0, 0.0, 2.0)}
        ],
    )
    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,2,1,0,0)
    t(0,0,2,1,0 if OPTION==1 else 1,0 if OPTION==2 else 71)
"""
    choices = build.proposals(real_studio, [], layout, code)
    assert [c.option for c in choices] == [0, 2]
    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,2,1,0,0)
    t(0,0,2,1,2,71)
"""
    detail = build.proposals(real_studio, [], layout, code)[0]
    assert detail.parts[-1].xyz[1] == -16


@pytest.mark.parametrize("shaft_id", [3704, 32062])
@pytest.mark.parametrize("part_id,reach", [(32123, 15), ("32123a", 15), (3648, 10), (3649, 10)])
def test_short_axles_must_fully_engage_the_new_seat(shaft_id, part_id, reach):
    m = kit.Model()
    m.add(shaft_id, 4, 0, 0, 0)
    m.add(part_id, 71, reach, 0, 0, kit.ry(90))
    shaft, seat = map(placement, m.groups["main.ldr"])
    assert axle_fit(shaft, seat, gears=True)
    assert not axle_fit(shaft, seat)
    seat.xyz[0] += 1
    assert not axle_fit(shaft, seat, gears=True)


def test_small_gear_train_replays_with_its_bushes(real_studio):
    code = """def build(m):
    shaft=m.add(32062,4,0,0,0)
    on_axle(m,shaft,3648,71)
    for x in (-15,15):
        on_axle(m,shaft,32123,71,x)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    task = assembly.check_task(real_studio, [], groups, "Axle")
    source, guide = assembly.final(real_studio, [task])
    assert guide.count("0 STEP") == 4 and poses(expand(sections(source))) == poses(expand(sections(guide)))
    # A different, unverified cross bore must still fail the solid check.
    groups["main.ldr"][1].name = "94925.dat"
    with pytest.raises(ValueError):
        assembly.check_task(real_studio, [], groups, "Axle")


def test_guest_error_is_stable_across_ephemeral_directory_names():
    def trace(path):
        return ValueError(
            f'Python exited 1: Traceback (most recent call last):\n  File "{path}/prototype.py", line 3\nKeyError: 3001'
        )

    assert build._problem(trace("/tmp/run-a")) == build._problem(trace("/tmp/run-b"))


def test_unlabelled_subassemblies_are_recovered_without_pose_changes(real_studio):
    from pip_premium.candidate import repeats

    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,4,2,0,0)
    for x in (0,3):
        b(x,0,1,1,1,0)
        p(x,0,1,1,4,71)
        t(x,0,1,1,5,4)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    original = assembly.check_task(real_studio, [], groups, "test")
    factored = repeats.factor(real_studio, [], original, "test")
    assert len(factored.units) == 3 and len(factored.groups) == 2
    assert poses(original.parts) == poses(factored.parts)
    _, guide = assembly.final(real_studio, [factored])
    assert guide.count("COPY 2 2") == 1
    # Same geometry with different colors is not an identical repeat.
    groups["main.ldr"][-1].color = 1
    original = assembly.check_task(real_studio, [], groups, "test")
    assert repeats.factor(real_studio, [], original, "test") is original


def test_official_gear_and_bush_installations():
    """Run in the real-parts CI job without needing a model client or running guest code."""
    if not (default_library_dir() / "LDConfig.ldr").is_file():
        pytest.skip("Requires the official library")
    from pip_premium.candidate import stock

    studio = Studio(generation._library(), {}, {})
    studio.dual_resolution = True
    studio.profiles.wheels = WheelFits(studio.lib, gears=True)
    refinement.prepare(studio, {})
    assert stock.footprint(studio, "16091.dat") == (3, 3, 1, 1.5, 1.5)
    # A socket aligned with the grid can still be obstructed by plastic.
    assert stock.footprint(studio, "41669.dat") is None
    assert stock.footprint(studio, "6002.dat") is None
    m = kit.Model()
    m.add(32062, 4, 0, 0, 0)
    m.add(3648, 71, 0, 0, 0, kit.ry(90))
    for x in (-15, 15):
        m.add(32123, 71, x, 0, 0, kit.ry(90))
    groups = {"main.ldr": list(map(placement, m.groups["main.ldr"]))}
    task = assembly.check_task(studio, [], groups, "Keyed fit")
    source, guide = assembly.final(studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    groups["main.ldr"][-1].xyz[0] += 1
    with pytest.raises(ValueError):
        assembly.check_task(studio, [], groups, "Partial engagement")


def test_local_seam_repair_adds_only_stocked_plates_and_preserves_every_existing_pose(real_studio):
    layout = plan.Plan(
        rules="base",
        modules=[
            {
                "name": "Truss",
                "brief": "two adjacent columns",
                "checks": ["connected"],
                "box": (0.0, 0.0, 3.0, 1.0, 0.0, 4.0),
            }
        ],
    )
    code = """def build(m):
    p,b,t,q=grid(m)
    b(0,0,1,1,0,0)
    b(1,0,1,1,0,71)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    original = poses(expand(groups))
    (level,) = interfaces.tie_seams(real_studio, groups)
    # The other level strap would drop below the two feet.
    assert level["main.ldr"][-1].xyz.tolist() == [20, -32, 10]
    trial = build.proposals(real_studio, [], layout, code)[0]
    assert len(trial.parts) == 3 and original <= poses(trial.parts)
    assert trial.parts[-1].name == "3023b.dat"
    with pytest.raises(ValueError, match="disconnected"):
        build.proposals(real_studio, [], layout, code.replace("b(1,", "b(2,"))


def _loose_core(*pieces):
    model = kit.Model()
    for piece in pieces:
        model.add(*piece)
    return {"main.ldr": list(map(placement, model.groups["main.ldr"]))}


@pytest.mark.parametrize("height,added", [(1, ["3024"]), (2, ["3024", "3024"]), (3, ["3005"])])
def test_short_columns_preserve_both_seats_and_replay(real_studio, height, added):
    groups = _loose_core((3003, 1, 20, -24, 20), (98138, 4, 10, -32 - 8 * height, 10))
    (repaired,) = interfaces.tie_seams(real_studio, groups)
    original = poses(expand(groups))
    assert original <= poses(expand(repaired))
    assert [(p.name, p.color) for p in repaired["main.ldr"][2:]] == [(pid + ".dat", 1) for pid in added]
    task = assembly.check_task(real_studio, [], repaired, "Elevated detail")
    _, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(guide))) == poses(expand(repaired))


@pytest.mark.parametrize("axis", ["x", "z"])
@pytest.mark.parametrize("difference", [-2, -1, 1, 2])
def test_stepped_top_strap_levels_only_the_lower_seat(real_studio, axis, difference):
    x, z = (30, 10) if axis == "x" else (10, 30)
    groups = _loose_core((3005, 1, 10, -24, 10), (3005, 4, x, -24 - 8 * difference, z))
    (repaired,) = interfaces.tie_seams(real_studio, groups)
    added = repaired["main.ldr"][2:]
    assert len(added) == 1 + abs(difference)
    assert added[0].name == "3023b.dat"
    assert all(p.name == "3024.dat" and p.color == (1 if difference > 0 else 4) for p in added[1:])
    task = assembly.check_task(real_studio, [], repaired, "Raised joint")
    assert poses(expand(groups)) <= poses(task.parts)


def test_offset_underside_socket_accepts_a_cross_tie_and_needs_the_original_stock(real_studio, monkeypatch):
    groups = _loose_core(
        (3003, 0, 20, -24, 20),
        ("3023b", 0, 40, -32, 10),
        ("3070b", 4, 70, -48, 10),
    )
    (repaired,) = interfaces.tie_seams(real_studio, groups)
    added = repaired["main.ldr"][3:]
    assert [p.name for p in added] == ["3023b.dat", "3024.dat", "3024.dat"]
    assert added[0].xyz.tolist() == [60, -24, 10]
    assert all(p.xyz[0] == 70 and p.color == 4 for p in added[1:])
    task = assembly.check_task(real_studio, [], repaired, "Hanging detail")
    assert poses(expand(groups)) <= poses(task.parts)
    refs = real_studio.ws.references
    stock = json.loads(refs["refs/stock.json"])
    stock["3024"].remove(4)
    monkeypatch.setitem(refs, "refs/stock.json", json.dumps(stock))
    assert not list(interfaces.tie_seams(real_studio, groups))


def test_mixed_repair_connects_independent_sites_and_retains_the_design(real_studio):
    groups = _loose_core(
        (3003, 0, 20, -24, 20),
        (98138, 4, 10, -48, 10),
        (3005, 1, 50, -24, 10),
    )
    (repaired,) = interfaces.tie_seams(real_studio, groups)
    task = assembly.check_task(real_studio, [], repaired, "Mixed elevations")
    source, guide = assembly.final(real_studio, [task])
    assert len(task.parts) == 6
    assert poses(expand(groups)) <= poses(expand(sections(source))) == poses(expand(sections(guide)))


def test_span_uses_each_seat_once_and_returns_no_partial_repair():
    # A support rejected for interference must leave its two sites available.
    owners = {0: 0, 1: 1, 2: 2, 3: 1}
    joins = [
        (0, 1, "a", "b", ["blocked"]),
        (0, 1, "a", "b", ["spacer"]),
        (1, 2, "b", "c", ["occupied"]),
        (3, 0, "d", "e", ["redundant"]),
    ]
    assert interfaces._span(owners, joins) == []
    joins.append((3, 2, "d", "c", ["strap"]))
    assert interfaces._span(owners, joins, clear=lambda pieces, installed: "blocked" not in pieces) == [
        "spacer",
        "strap",
    ]


def test_gap_repair_rejects_a_collision_or_exhausted_inventory(real_studio, monkeypatch):
    # A tile overhang obstructs the vertical column. Its underside is already part of the core.
    blocked = _loose_core(
        (3004, 0, 20, -24, 10),
        (3024, 0, 10, -32, 10),
        ("3069b", 0, 20, -40, 10),
        (98138, 4, 30, -56, 10),
    )
    with pytest.raises(ValueError, match="disconnected"):
        build._fit(real_studio, [], blocked, "Blocked", "", 0)

    clear = _loose_core((3004, 0, 20, -24, 10), (98138, 4, 30, -56, 10))
    assert len(build._fit(real_studio, [], clear, "Clear", "", 0).parts) == 3
    original = real_studio.validate_parts

    def restricted(parts):
        original(parts)
        if any(p.name == "3005.dat" for p in parts):
            raise ValueError("No remaining bricks.")

    monkeypatch.setattr(real_studio, "validate_parts", restricted)
    with pytest.raises(ValueError, match="disconnected"):
        build._fit(real_studio, [], clear, "Restricted", "", 0)
    distant = _loose_core((3004, 0, 20, -24, 10), (98138, 4, 30, -64, 10))
    assert not list(interfaces.tie_seams(real_studio, distant))


def test_contour_preserves_tapered_edges_and_open_notches(real_studio):
    code = """def build(m):
    contour(m,0,0,0,[(2,1,4),(2,0,6),(2,2,4),(3,0,6),(5,1,4)],0,71)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    task = assembly.check_task(real_studio, [], groups, "Bent profile")
    assembly.final(real_studio, [task])
    # A longitudinal top plate must never cross the open notch on the left.
    for piece in task.parts:
        lo, hi = real_studio.lib.bounds(piece.name)
        extent = abs(piece.rotation) @ (hi - lo) / 2
        if piece.xyz[0] < 40:
            assert piece.xyz[2] + extent[2] <= 80.01 or piece.xyz[2] - extent[2] >= 119.99


@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
def test_dynamic_grid_uses_only_measured_socket_planes(real_studio, yaw):
    from pip_premium.candidate import stock

    assert stock.footprint(real_studio, "3828.dat") is None
    assert "3828.dat" not in stock.suggestions(real_studio, "Car Steering Wheel", 8)
    assert stock.footprint(real_studio, "16091.dat") == (3, 3, 1, 1.5, 1.5)
    layout = plan.Plan(
        rules="mount",
        modules=[
            {"name": "column", "brief": "steering wheel", "checks": ["tilted"], "box": (0, 0, 3, 3, 0, 8)}
        ],
    )
    code = f"""def build(m):
    p,b,t,q=grid(m)
    b(1,1,1,1,0,0)
    q(16091,0,0,3,0,{yaw})
"""
    trial = build.proposals(real_studio, [], layout, code)[0]
    assert trial.parts[-1].name == "16091.dat"
    assert trial.parts[-1].xyz.tolist() == [30, -32, 30]
    with pytest.raises(ValueError):
        build.proposals(real_studio, [], layout, code.replace("16091", "3828"))


def test_sculpt_continuation_shortens_only_host_context_and_rejoins_the_full_prefix(tmp_path, monkeypatch):
    session = Meter(None, tmp_path)
    session.sculpt = True
    history = []
    prefix = "def design(f):\n    B=f.box\n" + "".join(f"    B({i},2,0,1,1,1,4)\n" for i in range(450))
    tail = "    B(450,2,0,1,1,1,4)"

    def send(session, req, tokens, reserve, effort):
        history.append((session.bucket, req["messages"][0]["content"]))
        status, body = ("max_tokens", prefix + "    B(45") if len(history) == 1 else ("end_turn", tail)
        return SimpleNamespace(stop_reason=status, content=[SimpleNamespace(type="text", text=body)])

    monkeypatch.setattr(build, "send", send)
    photo = {"type": "image", "source": {}}
    user = [photo, text("Use my 500 parts only")]
    position = "Mount f.porthole on the two jambs at h16."
    tools = text(
        f"Target X width 12, Z depth 9, H 22 plates.\n{position}\nMeasured construction tools\n"
        "f.porthole measured dish\nRestricted inventory A\n" + "unused palette\n" * 900
    )
    original = [*user, tools]
    context = (original, [text("illustrated reference")])
    assert build.script(session, context, "", 0) == prefix + tail
    assert [b for b, _ in history] == ["build", "repair"]
    packet = history[1][1]
    assert packet[:2] == user
    snippet = packet[-1]["text"]
    assert "B=f.box" in snippet and "B(180," not in snippet
    assert "B(449," in snippet and snippet.endswith("Partial line\n    B(45")
    assert len(snippet) < 5000
    assert "Restricted inventory A" in packet[2]["text"] and position in packet[2]["text"]
    assert "Target X width 12" in packet[2]["text"] and "unused palette" not in str(packet)
    assert "illustrated reference" not in str(packet)
    assert original == [*user, tools]


@pytest.mark.parametrize(
    "reason,tail", [("max_tokens", "    f.box(1,1,0,1,1,1,4)"), ("end_turn", "def design(f): pass")]
)
def test_incomplete_or_restarted_continuation_is_a_truncation(tmp_path, monkeypatch, reason, tail):
    session = Meter(None, tmp_path)
    session.sculpt = True
    answers = iter([("max_tokens", "def design(f):\n" + "    B=f.box\n" * 50 + "    B(4"), (reason, tail)])

    def send(*args):
        status, body = next(answers)
        return SimpleNamespace(stop_reason=status, content=[SimpleNamespace(type="text", text=body)])

    monkeypatch.setattr(build, "send", send)
    with pytest.raises(ValueError, match="Truncated continuation") as exc:
        build.script(session, ([text("user"), text("plan\nMeasured construction tools\nf.box")], []), "", 0)
    assert build._failure_key(str(exc.value)) == "Truncated"


def test_measured_window_positions_survive_redraw_and_review_even_with_competing_terms():
    from pip_premium.candidate import sculpt

    position = "Mount f.porthole at x2 h16."
    user = text("round windows")
    tools = text(
        f"{position}\nMeasured construction tools\nf.porthole side studs\nf.rotors other\n"
        "Restricted inventory A"
    )
    retry = sculpt.drawing_context([user, tools], [], retry=True)
    assert position in retry[-1]["text"] and "f.porthole side studs" in retry[-1]["text"]
    for issue in ("round windows", "circular glazing", "portholes"):
        note = f"Visual repair: {issue}, improve surface ridge seam, clock dial lamp, wing feather fringe."
        packet = sculpt.repair_context([user, tools], "", note)
        assert "f.porthole side studs" in packet[-1]["text"] and "f.rotors" not in packet[-1]["text"]
    assert "porthole" not in sculpt._repair_methods("smooth the cockpit windscreen")


def test_truncated_script_can_resume_in_the_middle_of_a_part_id(tmp_path, monkeypatch):
    session = Meter(None, tmp_path)
    prefix = "def build(m):\n    p,b,t,q=grid(m)\n" + "    # placement\n" * 35
    observed = []

    def send_reply(session, req, *args):
        observed.append((session.bucket, req["messages"][0]["content"]))
        if len(observed) == 1:
            return SimpleNamespace(
                stop_reason="max_tokens", content=[SimpleNamespace(type="text", text=prefix + "    q(160")]
            )
        return SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text="    q(16091,0,0,0,0)")]
        )

    monkeypatch.setattr(build, "send", send_reply)
    context = ([text("customer"), text("current task")], [text("reference")])
    assert build.script(session, context, "", 0) == prefix + "    q(16091,0,0,0,0)"
    assert observed[0][0] == "build" and observed[1][0] == "repair"
    assert observed[1][1][0] == text("current task")
    assert text("reference") not in observed[1][1]


def test_lamination_uses_stocked_alternative_fills_and_hard_quantities():
    from pip_premium.candidate.laminate import Courses

    cells = {(x, 0, 0): 4 for x in range(4)}
    stock = {"3710": [4], "3023b": [4], "3024": [4]}
    limits = {("3710", 4): 0, ("3023b", 4): 2}
    packed = Courses(cells, set(), stock, limits.copy(), False)
    packed.pack(0, {})
    assert [row[0] for row in packed.output] == ["3023b", "3023b"]
    assert packed.limits["3023b", 4] == 0
    limits["3023b", 4] = 1
    with pytest.raises(ValueError, match="stocked fill"):
        Courses(cells, set(), stock, limits, False).pack(0, {})


def test_volume_boolean_operations_keep_negative_space():
    from pip_premium.candidate.solid import Solid

    body = Solid(kit.Model())
    body.runs(1, 0, 0, [(2, 1, 2, 0, 2), (4, 0, 4, 0, 2)], 0)
    body.box(2, 3, 1, 1, 1, 1, 4)
    body.box(3, 3, 0, 1, 2, 2, None)
    assert len(body.cells) == 36 and body.cells[2, 3, 1] == 4
    assert (3, 4, 0) not in body.cells
    body.oval(0, 0, 2, 5, 5, 1, 71)
    assert (0, 0, 2) not in body.cells and body.cells[2, 2, 2] == 71
    with pytest.raises(ValueError):
        body.box(0, 0, 0, 1000, 1000, 1, 1)


def test_sculpted_notch_and_sideways_detail_replay(real_studio):
    code = """def design(f):
    f.box(1,2,0,7,5,4,0)
    f.box(4,4,0,1,3,4,None)
    f.oval(1,2,4,7,5,1,71)
    f.face(2,2,1,0,4)
    f.part(15068,3,2,5,1)
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="test", brief="relief", checks=["light"], box=(0, 0, 9, 9, 0, 8))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    lamp = next(p for p in task.parts if p.name == "98138.dat")
    assert lamp.xyz[2] < 40 and lamp.color == 4


@pytest.mark.parametrize("large,tire", [(False, "18977.dat"), (True, "92402.dat")])
def test_sculpted_wheel_pairs_touch_ground_and_reject_hanging_trim(real_studio, large, tire):
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.box(2,0,1,4,12,3,0)
    for z in (3,9):
        f.axle(0,z,8,large=LARGE)
""".replace("LARGE", str(large))
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="test", brief="chassis", checks=["ground"], box=(0, 0, 8, 12, 0, 9))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == tire for p in task.parts) == 4
    sculpt.ground(real_studio, task.parts)
    hanging = placement("1 0 10 0 30 1 0 0 0 1 0 0 0 1 3024.dat")
    with pytest.raises(ValueError, match="ground"):
        sculpt.ground(real_studio, [*task.parts, hanging])


@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
def test_sculpt_gear_is_retained_on_a_fully_engaged_axle(real_studio, yaw):
    code = f"""def design(f):
    f.box(0,0,0,8,8,10,0)
    f.gear(3,3,3,{yaw})
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="mechanism", brief="gear", checks=["bearing"], box=(0, 0, 8, 8, 0, 10))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert {"3700.dat", "3648.dat", "4519.dat", "3713.dat"} <= {p.name for p in task.parts}
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    gear = next(p for p in task.groups["main.ldr"] if p.name == "3648.dat")
    gear.xyz[1] += 1
    with pytest.raises(ValueError):
        assembly.check_task(real_studio, [], task.groups, "gear")


def test_numbered_edits_keep_original_line_offsets_and_reject_ambiguous_changes():
    from pip_premium.candidate import sculpt

    code = "def design(f):\n    a=1\n    b=2\n    c=3"
    assert sculpt.numbered(code).splitlines()[-1] == "4|    c=3"
    result = sculpt.patch(code, [[2, 2, "    a=2\n    d=4"], [4, 4, "    c=8"]])
    assert result.splitlines()[2:] == ["    d=4", "    b=2", "    c=8"]
    for bad in ([[2, 3, ""], [3, 4, ""]], [[1, 2, ""]], [[1, 5, ""]], [[True, 3, ""]], [[2, 2, 3]], [], [{}]):
        with pytest.raises(ValueError):
            sculpt.patch(code, bad)


def test_finish_is_a_separate_design_pass_and_repairs_see_the_checked_image(tmp_path, monkeypatch):
    session = Meter(None, tmp_path)
    session.sculpt = True
    captured = []

    def reply(session, query, *args):
        captured.append((session.bucket, query["messages"][0]["content"]))
        return SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text='[[2,2,"    a=3"]]')]
        )

    monkeypatch.setattr(build, "send", reply)
    program = "def design(f):\n    a=1"
    image = {"type": "image", "source": "checked"}
    for commission in ("finish the surfaces", None):
        assert build.script(
            session,
            ([text("user")], [text("reference")]),
            "",
            0,
            program,
            "gap",
            image=image,
            commission=commission,
        ).endswith("    a=3")
    assert [bucket for bucket, _ in captured] == ["build", "repair"]
    assert all(image in body and text("reference") not in body for _, body in captured)


def test_curved_tail_requires_the_documented_diagonal_joint_and_pin_seat():
    import numpy as np
    from pip_premium.assembly.wheels import WheelFits
    from pip_premium.geometry import Piece

    library = SimpleNamespace(titles={})
    baseline = WheelFits(library)
    fits = WheelFits(library, gears=True)
    block = Piece("3700.dat", 72, np.zeros(3), np.eye(3))
    shaft = Piece("40378.dat", 15, np.array([0.0, 10.0, -10.0]), np.reshape(kit.ry(180), (3, 3)))
    tip = Piece(
        "40379.dat", 15, np.array([0.0, -26.0, -130.0]), shaft.rotation @ np.reshape(kit.rx(45), (3, 3))
    )
    assert baseline.match(shaft, tip) is None
    assert np.allclose(fits.match(block, shaft).outward, [0, 0, -1])
    assert not fits.match(block, shaft).interference_fit
    assert not fits.match(shaft, tip).interference_fit
    assert np.allclose(fits.match(shaft, tip).outward, -fits.match(tip, shaft).outward)
    tip.xyz[0] += 0.1
    assert fits.match(shaft, tip) is None
    tip.xyz[0] -= 0.1
    tip.rotation[:] = np.eye(3)
    assert fits.match(shaft, tip) is None
    shaft.xyz[2] -= 1
    assert fits.match(block, shaft) is None


@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
def test_curved_pin_assembly_checks_real_clearance_and_replays(real_studio, yaw):
    code = f"""def design(f):
    f.box(-2,-2,0,6,6,4,0)
    f.horn(0,0,4,{yaw})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="curve", brief="horn", checks=["balance"], box=(-2, -2, 6, 6, 0, 24))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    assert "0.707" in guide
    if yaw == 0:
        with pytest.raises(ValueError, match="standing pose"):
            build.proposals(real_studio, [], layout, code.replace("-2,-2,0,6,6", "0,0,0,2,2"))
        with pytest.raises(ValueError, match="plastic"):
            build.proposals(real_studio, [], layout, code + "    f.box(0,-2,4,2,1,5,0)\n")


@pytest.mark.parametrize(
    "style,pid",
    [
        ("vent", "2412b"),
        ("pipe", "3062b"),
        ("dial", "3960"),
        ("rivet", "4073"),
        ("lens", "4740"),
        ("shell", "15068"),
        ("fin", "50950"),
    ],
)
def test_side_detail_in_four_poses(real_studio, style, pid):
    code = f"""def design(f):
    f.box(0,0,0,8,8,13,0)
    for x,z,a in ((3,0,0),(0,3,90),(3,7,180),(7,3,270)):
        f.trim(x,z,5,a,'{style}',297,4,72)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="trim", brief="wall", checks=["anchors"], box=(0, 0, 8, 8, 0, 14))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == pid + ".dat" for p in task.parts) >= 4
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))


def test_clear_parts_show_nearer_and_deeper_surfaces_in_either_order(real_studio):
    import numpy as np
    from pip_premium.render import render

    clear = placement("1 47 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat")
    rear = placement("1 1 0 0 40 1 0 0 0 1 0 0 0 1 3001.dat")

    def center(order, glazing):
        a = np.array(render(real_studio.lib, order, pitch=0, width=80, glazing=glazing))
        return a[a.shape[0] // 2, a.shape[1] // 2].astype(int)

    alpha = center([clear, rear], True)
    opaque = center([clear, rear], False)
    assert (alpha == center([rear, clear], True)).all()
    assert opaque[0] > alpha[0] > center([rear], True)[0] and alpha[2] > alpha[0]
    rear.xyz[2] = -40
    assert (center([clear, rear], True) == center([rear], True)).all()


def test_multi_stud_leg_pairs_are_identified_and_mounted_intact(real_studio):
    from pip_premium.candidate import repeats

    code = """def build(m):
    p,b,t,q=grid(m)
    for x in (0,4):
        b(x,0,2,1,0,0)
        for side in (0,1):
            b(x+side,0,1,1,3,4)
            b(x+side,0,1,1,6,71)
        p(x,0,2,1,9,72)
    p(0,0,6,1,10,0)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + code))
    task = assembly.check_task(real_studio, [], groups, "test")
    result = repeats.factor(real_studio, [], task, "test")
    assert len(result.groups) == 2 and len(result.units) == 3
    assert len(result.units[-1].parts) == 6
    assert poses(task.parts) == poses(result.parts)
    source, guide = assembly.final(real_studio, [result])
    assert "COPY 2 2" in guide
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))


def test_curved_alternative_respects_clearance_and_keeps_the_shoulder(real_studio):
    code = """def design(f):
    f.box(0,0,0,6,8,5,4)
    f.box(0,1,5,6,6,1,4)
    f.box(0,2,6,6,4,1,4)
    f.part(98138,2,3,7,71)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="curve", brief="shell", checks=["balance"], box=(0, 0, 6, 8, 0, 8))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert any(p.name in ("24309.dat", "15068.dat", "50950.dat") for p in task.parts)
    assert any(p.name == "98138.dat" and p.xyz.tolist() == [50, -64, 70] for p in task.parts)
    flat = build.proposals(real_studio, [], layout, code + "    f.bevel=False\n")[0]
    assert poses(task.parts) != poses(flat.parts)


@pytest.mark.parametrize("angle", [None, 0, 90, 180, 270])
def test_stepped_round_sections_replay(real_studio, angle):
    code = f"""def design(f):
    f.box(0,0,0,8,8,14,0)
    x,z,h={{0:(3,0,6),90:(0,3,6),180:(3,7,6),270:(7,3,6),None:(2,2,14)}}[{angle}]
    f.drum(x,z,h,[(2,1,72),(4,3,70),(4,3,297),(4,6,70),(2,1,72)],{angle},72)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="column", brief="drum", checks=["clear"], box=(0, 0, 8, 8, 0, 30))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "87081.dat" for p in task.parts) == 4
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))


@pytest.mark.parametrize("angle,x,z", [(0, 3, 0), (90, 0, 3), (180, 3, 7), (270, 7, 3)])
def test_drum_faces_replay_on_the_same_seats_and_preserve_visible_colors(real_studio, angle, x, z):
    from pip_premium.candidate import replay, sculpt

    code = f"""def design(f):
    f.box(0,0,0,8,8,16,0)
    f.drum({x},{z},4,[(4,3,72)],a={angle},base=0)
    f.drum({x},{z},12,[(2,1,4),(2,1,71)],a={angle},base=0)
"""
    alternative = dict(sculpt.profiles(code))["flanged cylinders"]
    assert dict(sculpt.finish_variants(code, "Finish the studded hubs"))["drum faces"] == alternative
    assert "drum faces" not in dict(sculpt.finish_variants(code, "Lower the roof"))

    def checked(program):
        return sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(program, 3)))

    original = expand(checked(code))
    task = assembly.check_task(real_studio, [], checked(alternative), "Round relief")
    anchors = poses(p for p in original if p.name == "87087.dat")
    assert sum(anchors.values()) == 4 and anchors == poses(p for p in task.parts if p.name == "87087.dat")
    assert any(p.name == "87081.dat" for p in original)
    assert not any(p.name == "87081.dat" for p in task.parts)
    assert all(any(p.name == pid and p.color == 72 for p in task.parts) for pid in ("68325.dat", "98138.dat"))
    assert any(p.name == "4032a.dat" and p.color == 4 for p in task.parts)
    assert any(p.name == "14769.dat" and p.color == 71 for p in task.parts)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_drum_face_rejected_when_second_rim_exceeds_quantity(real_studio, monkeypatch):
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.box(0,0,0,12,3,10,72)
    for x in (2,7):
        f.drum(x,0,3,[(4,3,0)],a=0)
"""
    original = real_studio.validate_parts

    def restricted(parts):
        original(parts)
        if sum(p.name == "68325.dat" and p.color == 0 for p in parts) > 1:
            raise ValueError("Only one rim left.")

    def check(program):
        groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(program, 3)))
        return assembly.check_task(real_studio, [], groups, "Two discs")

    monkeypatch.setattr(real_studio, "validate_parts", restricted)
    with pytest.raises(ValueError, match="Only one rim"):
        check(dict(sculpt.profiles(code))["flanged cylinders"])
    assert sum(p.name == "87081.dat" for p in check(code).parts) == 2


def test_drum_face_candidate_cannot_cover_a_needed_stud(real_studio):
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.profile = 'flanged cylinders'
    f.box(0,0,0,6,6,3,0)
    f.drum(1,1,3,[(4,3,0)])
    f.drum(2,2,6,[(2,1,4)])
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "Vertical mount")
    assert any(p.name == "87081.dat" for p in task.parts)
    assert not any(p.name in {"68325.dat", "14769.dat"} for p in task.parts)


def test_overhang_braces_preserve_explicit_voids_and_connect_two_plates():
    from pip_premium.candidate.laminate import Courses

    cells = {(0, 0, 0): 0, (1, 0, 0): 4}
    stock = {"3024": [0, 4], "3023b": [0, 4]}

    def brace(protected):
        packed = Courses(cells, set(), stock, None, True)
        packed.pack(0, {})
        assert len(packed.output) == 2
        return packed.braces(protected)

    assert brace({(1, 0, 1)}) == (cells, {})
    revised, bonds = brace(set())
    assert bonds[(0, 0, 1)] == (1, 0, 1) and len(revised) == 4
    packed = Courses(revised, set(), stock, None, True)
    packed.pack(0, bonds)
    assert len(packed.output) == 3 and len({packed.root(i) for i in range(3)}) == 1


def test_ellipsoid_has_recessed_upper_and_lower_edges():
    from pip_premium.candidate.solid import Solid

    f = Solid(kit.Model())
    f.oval(0, 0, 0, 9, 9, 9, 71, "ball")
    assert (4, 4, 0) in f.cells and (4, 4, 8) in f.cells
    assert (0, 4, 4) in f.cells and (0, 4, 0) not in f.cells
    assert (4, 0, 4) in f.cells and (4, 0, 8) not in f.cells
    assert (0, 0, 4) not in f.cells


def test_weak_cut_accounts_for_all_parts_and_only_true_bridges():
    import numpy as np
    from pip_premium.candidate.strength import weak_joints

    parts = [SimpleNamespace(name="3024.dat", xyz=np.zeros(3)) for _ in range(42)]
    links = [{j for j in [i - 1, i + 1] if 0 <= j < len(parts)} for i in range(len(parts))]
    sites = {(20, 21): {(30, -16, 70)}}
    (joint,) = weak_joints(parts, links, sites)
    assert joint.size == 21
    assert "x=1,z=3,h=2" in joint.describe(parts)
    sites[(20, 21)].add((50, -16, 70))
    assert not weak_joints(parts, links, sites)
    sites[(20, 21)].remove((50, -16, 70))
    links[19].add(22)
    links[22].add(19)
    assert not weak_joints(parts, links, sites)


def test_weak_cut_detects_long_levers_without_a_recursion_limit():
    import numpy as np
    from pip_premium.candidate.strength import weak_joints

    parts = [SimpleNamespace(xyz=np.array([x * 20, 0, 0])) for x in range(1800)]
    links = [{j for j in [i - 1, i + 1] if 0 <= j < len(parts)} for i in range(len(parts))]
    sites = {(8, 9): {(170, 0, 0)}, (1791, 1792): {(1791 * 20, 0, 0)}}
    weak = weak_joints(parts, links, sites)
    assert {j.size for j in weak} == {8, 9}
    links[-2].remove(1799)
    with pytest.raises(ValueError, match="disconnected"):
        weak_joints(parts, links, sites)


def test_blueprint_picks_measured_scale_and_records_targets():
    study = plan.Study(
        vision="A tall tower",
        features=[plan.Feature(set="tower", feature="bell", parts="round")],
        scales=[(6, 8, 24), (8, 10, 34)],
    )
    layout = plan.Plan(
        rules="draft",
        modules=[plan.Task(name="Tower", brief=study.vision, box=(0, 0, 6, 8, 0, 24), checks=["bell"])],
    )
    choice = plan.Blueprint(
        envelope=1,
        proportions="Taper at plate 12",
        construction="Cross the first two layers",
        landmarks=["gold bell", "open belfry", "red roof"],
    )
    choice.apply(study, layout)
    assert layout.modules[0].box == (0, 0, 8, 10, 0, 34)
    assert "open belfry" in layout.rules
    with pytest.raises(StopBuild, match="invalid_scale"):
        choice.model_copy(update={"envelope": 2}).apply(study, layout)


def test_visual_edit_truncation_preserves_feedback_and_checked_image(tmp_path, monkeypatch):
    from pip_premium.candidate import review, sculpt

    session = Meter(None, tmp_path)
    session.sculpt = True
    image = {"type": "image", "source": "selected"}
    content = ([text("requested shape"), text("draft\nCore colors by ID: 1 blue")], [])
    monkeypatch.setattr(sculpt, "context", lambda *_: content)
    base = SimpleNamespace(code="def design(f):\n    a=1", parts=[])
    monkeypatch.setattr(build, "_finish", lambda *_, compact: [])
    monkeypatch.setattr(build, "_retain", lambda *_: None)
    monkeypatch.setattr(build, "proposals", lambda *args, **kwargs: [base])

    def reject(*args):
        raise review.Revision("close gap above doors", base, image)

    monkeypatch.setattr(review, "select", reject)
    seen = []

    def scripted(session, request, *args):
        seen.append(request["messages"][0]["content"])
        if len(seen) == 1:
            return SimpleNamespace(
                stop_reason="end_turn", content=[SimpleNamespace(type="text", text=base.code)]
            )
        return SimpleNamespace(stop_reason="max_tokens", content=[])

    monkeypatch.setattr(build, "send", scripted)
    with pytest.raises(build.TaskFailure):
        build.design(session, None, None, None, SimpleNamespace(modules=[None]), [], "", set())
    assert len(seen) == 3
    assert image in seen[-1] and "close gap above doors" in seen[-1][-1]["text"]
    assert text("requested shape") in seen[-1] and text("Core colors by ID: 1 blue") in seen[-1]


@pytest.mark.parametrize("width,gap", [(4, 2), (4, 5), (6, 4)])
def test_glazed_canopies_have_corner_seats_and_supported_curved_roofs(real_studio, width, gap):
    from pip_premium.assembly.fit import contacts

    code = f"""def design(f):
    f.box(0,0,0,{width},{width + gap},2,1)
    f.canopy(0,0,2,{width},{width + gap},1)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[
            plan.Task(name="canopy", brief="covered", checks=["glass"], box=(0, 0, width, width + gap, 0, 11))
        ],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    sites = {}
    links = contacts(parts, real_studio.profiles, sites)
    glass = "92583.dat" if width == 6 else "3823.dat"
    assert sum(p.name == glass for p in parts) == 2
    for i, p in enumerate(parts):
        if p.name == "15068.dat":
            heights = {xyz[1] for j in links[i] for xyz in sites.get(tuple(sorted((i, j))), ())}
            assert heights == {-72, -80}
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    with pytest.raises(ValueError, match="Canopy needs"):
        build.proposals(
            real_studio, [], layout, code.replace("f.canopy(0,0,2," + str(width), "f.canopy(0,0,2,5")
        )


@pytest.mark.parametrize("width", [1, 2])
def test_raised_arch_spans_opening_without_hidden_filler(real_studio, width):
    code = f"""def design(f):
    f.box(0,0,0,4,6,2,1)
    for j in (0,5):
        f.box(0,j,2,4,1,3,1)
    f.arch(0,0,5,1,{width})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="arch", brief="opening", checks=["open"], box=(0, 0, 4, 6, 0, 11))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "92950.dat" for p in task.parts) == width
    assert sum(p.name in ("24309.dat", "50950.dat") and p.xyz[1] == -88 for p in task.parts) == 2
    with pytest.raises(ValueError):
        build.proposals(real_studio, [], layout, code.replace("f.box(0,j,2", "f.box(0,j,1"))


def test_fallback_floor_never_adds_a_brick_below_the_first_two_courses():
    from pip_premium.candidate.laminate import Courses

    cells = {(0, 0, h): 1 for h in range(3)}
    courses = Courses(cells, set(), {"3005": [1], "3024": [1]}, None, False)
    courses.pack(4, {})
    assert [item[0] for item in courses.output] == ["3024"] * 3


def test_weak_floor_packing_can_bridge_a_notched_edge_and_retain_a_tiled_top():
    from pip_premium import grid
    from pip_premium.candidate.laminate import Courses

    stock = {str(pid): [0, 1] for table in (grid.P, grid.T) for pid in table.values()}
    cells = {(x, z, 0): 0 for x in range(5) for z in range(6)}
    cells.update({(x, z, 1): 1 for x in range(5) for z in range(4)})
    cells[4, 4, 1] = 1

    def pack(phase):
        deck = Courses(cells, set(), stock, None, True)
        deck.pack(phase, {})
        return deck, {deck.root(i) for i in range(len(deck.output))}

    _, original = pack(0)
    revised, repaired = pack(4)
    assert len(original) == 2 and len(repaired) == 1
    assert revised.owners.keys() == cells.keys()
    tiles = {str(pid) for pid in grid.T.values()}
    assert all(revised.output[owner][0] in tiles for pos, owner in revised.owners.items() if pos[2] == 1)


def test_underside_cross_tie_cannot_become_a_new_lower_foot(real_studio):
    # Two fully tiled tops leave only bottom sockets. An underside plate
    # would lift the rest of the slab off the intended support plane.
    groups = _loose_core(("3068b", 4, 20, -8, 20), ("3068b", 4, 60, -8, 20))
    assert not list(interfaces.tie_seams(real_studio, groups))


def test_frozen_cohort_refuses_mixed_generation_strategies(tmp_path):
    from pip_premium.candidate.benchmark import check_workflows, workflow

    manifest = {"strategy": "sculpt"}
    assert workflow(manifest, "candidate") == "sculpt"
    assert workflow(manifest, "baseline") == "baseline"
    assert workflow({}, "candidate") == "candidate"
    with pytest.raises(ValueError, match="Unknown"):
        workflow({"strategy": "baseline"}, "candidate")
    job = tmp_path / "Q12-3" / "candidate"
    job.mkdir(parents=True)
    with pytest.raises(ValueError, match="incomplete"):
        check_workflows(tmp_path, manifest)
    (job / "result.json").write_text(json.dumps({"arm": "sculpt"}))
    check_workflows(tmp_path, manifest)
    with pytest.raises(ValueError, match="another workflow"):
        check_workflows(tmp_path, {"strategy": "candidate"})


@pytest.mark.parametrize("large", [False, True])
def test_elevated_axles_require_actual_contact_at_every_tire(real_studio, large):
    from pip_premium.candidate import sculpt

    code = f"""def design(f):
    f.track(0,0,8,16)
    f.box(2,1,5,4,14,3,0)
    for z in (3,8,13):
        f.axle(0,z,8,4,4,{large})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="rail", brief="support", checks=["bearing"], box=(0, 0, 8, 16, 0, 16))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    sculpt.ground(real_studio, task.parts)

    def bearing(part):
        return part.name == "87079.dat" and part.xyz.tolist() == [20, -32, 160]

    without = [p for p in task.parts if not bearing(p)]
    assert len(without) == len(task.parts) - 1
    with pytest.raises(ValueError, match="ground"):
        sculpt.ground(real_studio, without)
    with pytest.raises(ValueError, match="ground"):
        sculpt.ground(real_studio, [*without, placement("1 71 20 -24 160 0 0 1 0 1 0 -1 0 0 87079.dat")])


@pytest.mark.parametrize("pitch", [4, 6, 8])
def test_rotor_links_join_successive_discs_and_replay(real_studio, pitch):
    from pip_premium.assembly.fit import contacts

    code = f"""def design(f):
    f.track(0,0,8,{6 + 2 * pitch})
    f.box(2,0,5,4,{6 + 2 * pitch},7,0)
    for a,x in ((90,2),(270,5)):
        f.rotors(x,2,6,a,3,{pitch},4)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="rotor", brief="link", checks=["link"], box=(0, 0, 8, 22, 0, 16))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    rods = [
        i
        for i, p in enumerate(parts)
        if p.name == {4: "2431.dat", 6: "6636.dat", 8: "4162.dat"}[pitch] and p.color == 71
    ]
    assert len(rods) == 4
    assert all(sum(parts[j].name == "87081.dat" for j in links[i]) == 2 for i in rods)
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    with pytest.raises(ValueError, match="rotors"):
        build.proposals(real_studio, [], layout, code.replace(f"a,3,{pitch},4", "a,3,3,4"))


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_sideways_tile_band_replays_with_exact_colors(real_studio, angle):
    code = f"""def design(f):
    f.box(0,0,0,8,8,6,0)
    x,z={{0:(1,0),90:(0,1),180:(1,7),270:(7,1)}}[{angle}]
    f.band(x,z,2,{angle},[1,4,1,15,4,1])
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="band", brief="markings", checks=["markings"], box=(0, 0, 8, 8, 0, 6))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    _, guide = assembly.final(real_studio, [task])
    tiles = [p for p in expand(sections(guide)) if p.name == "3070b.dat" and p.color]
    tiles.sort(key=lambda p: p.xyz[2 if angle % 180 else 0])
    assert [p.color for p in tiles] == [1, 4, 1, 15, 4, 1]
    assert all(abs(t.rotation[1, 1]) < 1e-5 for t in tiles)


def test_truncated_blueprint_does_not_repeat_or_replace_the_study(tmp_path, monkeypatch):
    calls = []

    def truncated(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stop_reason="max_tokens", content=[])

    session = Meter(None, tmp_path)
    monkeypatch.setattr(plan, "send", truncated)
    draft = SimpleNamespace(rules="chosen by first study")
    plan.direct(session, None, draft, [text("task")], "")
    assert len(calls) == 1 and draft.rules == "chosen by first study"
    assert not (tmp_path / "blueprint.json").exists()

    def uncertain(*args, **kwargs):
        raise StopBuild("unsettled_request")

    monkeypatch.setattr(plan, "send", uncertain)
    with pytest.raises(StopBuild, match="unsettled"):
        plan.direct(session, None, draft, [text("task")], "")


def test_incomplete_edit_stream_keeps_only_closed_triples(tmp_path, monkeypatch):
    from pip_premium.candidate import sculpt

    answer = '[[2,2,"    a=3"], [3,3,"    b=1'

    def truncated(*args, **kwargs):
        return SimpleNamespace(stop_reason="max_tokens", content=[SimpleNamespace(type="text", text=answer)])

    monkeypatch.setattr(build, "send", truncated)
    session = Meter(None, tmp_path)
    session.sculpt = True
    code = "def design(f):\n    a=0\n    b=0"
    assert build.script(session, ([text("test"), text("parts")], []), "", 0, code, "gap") == code.replace(
        "a=0", "a=3"
    )
    assert sculpt.completed_edits('[[2,2,"cut off') == []


def test_local_edit_isolation_preserves_locks_and_rechecks_every_option(tmp_path, monkeypatch):
    from pip_premium.candidate import sculpt

    source = "def design(f):\n    a=1\n    b=2"
    changes = [[2, 2, "    a=3"], [3, 3, "    b=4"]]
    checked = []

    def check(studio, tasks, layout, code, *, aliases, locked):
        assert locked and aliases == {1}
        checked.append(code)
        if "a=3" in code:
            raise ValueError("plastic conflicts")
        return [code]

    monkeypatch.setattr(build, "proposals", check)
    got = build._checked_options(
        Meter(None, tmp_path),
        None,
        [],
        None,
        sculpt.patch(source, changes),
        list(sculpt.alternatives(source, changes)),
        {1},
        locked=True,
    )
    assert got == [source.replace("b=2", "b=4")]
    assert len(checked) == 3


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_handed_vanes_factor_as_two_different_repeated_panels(real_studio, angle):
    code = f"""def design(f):
    f.box(0,0,0,10,10,3,0)
    f.box(1,1,3,8,8,20,0)
    for i in range(4):
        x,z={{0:(1+2*i,1),90:(1,1+2*i),180:(1+2*i,8),270:(8,1+2*i)}}[{angle}]
        f.vane(x,z,18,{angle},6,-1 if i<2 else 1,70,19)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="fringe", brief="blades", checks=["taper"], box=(0, 0, 10, 10, 0, 23))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert {p.name for p in task.parts} >= {"78443.dat", "78444.dat", "61678.dat"}
    source, guide = assembly.final(real_studio, [task])
    assert source.count("0 FILE t1-tapered-panel-") == 2
    assert guide.count("COPY 2 2") == 2
    assert poses(expand(sections(guide))) == poses(expand(sections(source)))


def test_polished_packing_finishes_the_top_without_changing_height():
    from pip_premium.candidate.laminate import Courses

    stock = {"3005": [1], "3024": [1], "3070b": [1]}
    cells = {(0, 0, h): 1 for h in range(6)}
    cheap = Courses(cells, set(), stock, None, True)
    cheap.pack(0, {})
    assert cheap.output[0][0] == "3005"
    smooth = Courses(cells, set(), stock, None, True)
    smooth.pack(3, {})
    assert [p[0] for p in smooth.output] == ["3005", "3024", "3024", "3070b"]
    assert cheap.output[-1][3] == smooth.output[-1][3] == -48


def test_stacked_side_anchors_keep_the_real_top_stud_at_the_requested_column(real_studio):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,4,2,1,0)
    f.box(0,1,1,4,1,3,0)
    f.face(1,0,1,0,4)
    f.face(1,0,4,0,1)
    f.part(4073,1,0,7,0)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "Stacked lights")
    a, b = [i for i, p in enumerate(task.parts) if p.name == "87087.dat"]
    assert [task.parts[i].xyz.tolist() for i in (a, b)] == [[30, -32, 10], [30, -56, 10]]
    assert b in contacts(task.parts, real_studio.profiles)[a]
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


def test_round_top_bears_on_central_sockets_and_keeps_explicit_openings(real_studio, monkeypatch):
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,4,4,2,0)
    f.part('3941',1,1,2,0)
    f.part('4032a',1,1,5,297)
    f.oval(0,0,6,4,4,1,0)
"""

    def cap(extra=""):
        return sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code + extra, 3)))

    task = assembly.check_task(real_studio, [], cap(), "Round end")
    (disc,) = [p for p in task.parts if p.name == "32627.dat"]
    assert disc.color == 0 and disc.xyz.tolist() == [40, -56, 40]
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")
    for detail in (
        "f.box(0,0,6,1,1,1,None)",
        "f.box(2,1,6,1,1,1,4)",
        "f.box(1,1,7,1,1,1,0)",
        "f.box(4,1,6,1,1,1,0)",
    ):
        assert not any(p.name == "32627.dat" for p in expand(cap("    " + detail)))
    refs = real_studio.ws.references
    stock = json.loads(refs["refs/stock.json"])
    stock["32627"].remove(0)
    monkeypatch.setitem(refs, "refs/stock.json", json.dumps(stock))
    assert not any(p.name == "32627.dat" for p in expand(cap()))


def test_alt_orientation_turns_an_inward_decoration_only_at_a_clear_face(real_studio):
    code = """def design(f):
    f.box(0,0,0,8,8,10,0)
    f.face(7,3,3,90,4)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="wall", brief="relief", checks=["visible"], box=(0, 0, 8, 8, 0, 12))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    lamp = next(p for p in task.parts if p.name == "98138.dat")
    assert lamp.xyz[0] > 160
    with pytest.raises(ValueError):
        build.proposals(real_studio, [], layout, code.replace("f.face(7", "f.face(4"))


def test_spoked_wheels_require_full_key_and_allow_only_exact_pin_seats():
    import numpy as np
    from pip_premium.assembly.wheels import crank_pin_fit
    from pip_premium.geometry import Piece

    wheel = Piece("85489a.dat", 4, np.zeros(3), np.eye(3))
    pin = Piece("3673.dat", 0, np.array([0, -20, -10]), np.reshape(kit.ry(90), (3, 3)))
    fit = crank_pin_fit(wheel, pin, 1)
    assert fit.outward.tolist() == [0, 0, -1] and not fit.interference_fit and not fit.reversible
    for offset in ([0, 0, -10], [0, -20, -9], [1, -20, -10]):
        assert crank_pin_fit(wheel, Piece(pin.name, 0, np.array(offset), pin.rotation), 1) is None
    assert crank_pin_fit(wheel, Piece(pin.name, 0, pin.xyz, np.eye(3)), 1) is None
    for pid in ("85489a.dat", "85489b.dat"):
        receiver = Piece(pid, 4, np.zeros(3), np.eye(3))
        for dz, angle, ok in ((70, 0, True), (71, 0, False), (70, 45, False)):
            axle = Piece(
                "3707.dat", 0, np.array([0, 0, dz]), np.reshape(kit.mul(kit.ry(90), kit.rx(angle)), (3, 3))
            )
            assert axle_fit(axle, receiver) is None
            assert bool(axle_fit(axle, receiver, gears=True)) == ok


@pytest.mark.parametrize("pitch", [5, 6, 7])
def test_linked_spoked_axles_validate_on_rails_and_reject_unverified_pin_fit(real_studio, pitch):
    from dataclasses import replace

    from pip_premium.assembly.fit import DualResolutionBodies, contacts

    code = f"""def design(f):
    f.track(0,0,8,{8 + 2 * pitch})
    f.box(1,1,5,6,{6 + 2 * pitch},3,0)
    f.box(1,1,11,6,{6 + 2 * pitch},3,0)
    f.drivers(0,4,4,3,{pitch})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="wheels", brief="crank", checks=["spokes"], box=(0, 0, 8, 24, 0, 18))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    wheels = [i for i, p in enumerate(parts) if p.name == "85489a.dat"]
    assert len(wheels) == 6
    for i in wheels:
        assert {parts[j].name for j in links[i]} == {"3707.dat", "3673.dat"}
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    i = wheels[0]
    pin = next(j for j in links[i] if parts[j].name == "3673.dat")
    wrong = [replace(parts[i], name="85489b.dat"), parts[pin]]
    assert list(DualResolutionBodies(wrong, real_studio.profiles).collisions())


def test_explicit_rectangular_stocked_grid_parts_replay(real_studio):
    code = """def design(f):
    f.part(3034,0,0,0,1)
    f.part(3004,0,0,1,1)
    f.part("3069b",0,0,4,1)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="plain", brief="parts", checks=["top"], box=(0, 0, 8, 2, 0, 5))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert {p.name for p in task.parts} == {"3034.dat", "3004.dat", "3069b.dat"}


def test_cross_bond_requires_adjacent_same_color_cells_on_different_sides(monkeypatch):
    from pip_premium.candidate import strength

    parts = [
        placement(f"1 4 {x} {-8 * h} 10 1 0 0 0 1 0 0 0 1 3024.dat")
        for x, h in ((10, 1), (10, 2), (30, 1), (30, 2))
    ]
    links = [{1}, {0, 3}, {3}, {1, 2}]
    monkeypatch.setattr(strength, "contacts", lambda *args: links)
    studio = SimpleNamespace(profiles=None)
    weak = [strength.WeakJoint((1, 3), 24, (20, -16, 10))]
    plans = list(strength.bond_plans(studio, parts, weak))
    assert plans
    for bonds in plans:
        assert len(bonds) == 2
        for a, b in bonds.items():
            assert bonds[b] == a and a[1:] == b[1:] and abs(a[0] - b[0]) == 1
    for part in parts[2:]:
        part.color = 0
    assert not list(strength.bond_plans(studio, parts, weak))


def test_cross_bond_excludes_sideways_and_off_grid_parts():
    from pip_premium.candidate import strength

    parts = [placement(f"1 4 {x} -8 10 1 0 0 0 1 0 0 0 1 3024.dat") for x in (10, 35, 50)]
    parts[2] = placement("1 4 50 -8 10 1 0 0 0 0 -1 0 1 0 3024.dat")
    assert strength._rectangles(parts) == {(0, 0, 0): 0}


def test_cross_bond_guest_rejects_void_or_contrast_instead_of_adding_material(real_studio):
    from pip_premium.candidate import sculpt

    code = "def design(f):\n    f.box(0,0,0,2,1,2,4)"
    bonds = {(0, 0, 1): (1, 0, 1), (1, 0, 1): (0, 0, 1)}
    parts = expand(sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 5, bonds))))
    assert any(p.name == "3069b.dat" for p in parts)
    for replacement in ("0", "None"):
        changed = code + "\n    f.box(1,0,1,1,1,1," + replacement + ")"
        with pytest.raises(ValueError, match="shape or color"):
            systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(changed, 5, bonds))


def test_review_tool_requires_one_valid_ballot_and_explicit_approval():
    from pip_premium.candidate.review import _vote

    data = {"row": 2, "approved": True, "feedback": "**Row 2** has the stronger profile."}
    choice = SimpleNamespace(type="tool_use", name="select_row", input=data)
    reply = SimpleNamespace(stop_reason="tool_use", content=[choice])
    assert _vote(reply, 2) == (1, True, data["feedback"])
    assert _vote(reply, 1) is None
    for field, value in [("approved", "true"), ("row", True), ("row", 0), ("feedback", " ")]:
        choice.input = {**data, field: value}
        assert _vote(reply, 2) is None
    choice.input = {**data, "approved": False}
    assert _vote(reply, 2) == (1, False, data["feedback"])
    reply.stop_reason = "max_tokens"
    assert _vote(reply, 2) is None
    reply.stop_reason = "tool_use"
    reply.content.append(choice)
    assert _vote(reply, 2) is None


def test_unstructured_visual_commentary_requests_a_new_decision():
    from pip_premium.candidate.review import _vote

    block = SimpleNamespace(type="text", text="**PASS 2**\n\nRow 2 is the stronger model.")
    reply = SimpleNamespace(stop_reason="end_turn", content=[block])
    assert _vote(reply, 2) is None
    block.text = "PASS 1\nFIX 2"
    assert _vote(reply, 2) is None
    block.text = "PASS 2."
    assert _vote(reply, 2) == (1, True, "")
    block.text = "**FIX 2**\nAdd two vents."
    assert _vote(reply, 2) == (1, False, block.text)


@pytest.mark.parametrize(
    ("width", "flush", "curved"),
    [
        (6, True, False),
        (8, False, False),
        (8, True, False),
        (10, False, False),
        (6, False, True),
        (8, True, True),
        (10, False, True),
    ],
)
def test_two_pairs_of_low_mudguards_clear_all_tyres_and_replay(real_studio, width, flush, curved):
    code = f"""def design(f):
    f.box(2,0,1,{width - 4},14,4,1)
    for z in (3,11):
        f.axle(0,z,{width},guard=1,flush={flush},curved={curved})
    for j in (0,5,8,13): f.box(0,j,2,{width},1,5,1)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[
            plan.Task(name="guards", brief="check seats", checks=["arches"], box=(0, 0, width, 14, 0, 10))
        ],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    names = [p.name for p in task.parts]
    assert names.count("18977.dat") == names.count("98282.dat" if flush or curved else "35789.dat") == 4
    assert names.count("93273.dat") == (0 if flush and not curved else 8)
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(guide))) == poses(expand(sections(source)))


@pytest.mark.parametrize("early", [True, False])
def test_explicit_inlays_replace_only_the_automatic_cover(real_studio, early):
    marks = """    f.part(98138,5,2,8,71)
    f.part('2412b',1,10,8,0,90)
"""
    code = f"""def design(f):
    f.box(2,0,1,4,14,4,1)
{marks if early else ''}
    for z in (3,11): f.axle(0,z,8,guard=1,flush=True)
    for j in (0,5,8,13): f.box(0,j,2,8,1,5,1)
{'' if early else marks}"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="guards", brief="inlay", checks=["arches"], box=(0, 0, 8, 14, 0, 10))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "98282.dat" for p in task.parts) == 4
    assert sum(p.name == "3068b.dat" and p.color == 1 for p in task.parts) == 2
    for name, color in (("98138.dat", 71), ("2412b.dat", 0)):
        assert sum(p.name == name and p.color == color for p in task.parts) == 1
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(guide))) == poses(expand(sections(source)))
    with pytest.raises(ValueError, match="Duplicate .*98138"):
        build.proposals(real_studio, [], layout, code + "    f.part(98138,5,2,8,4)\n")


def test_large_tyres_cannot_claim_small_guard_fit():
    from pip_premium.candidate.solid import Solid

    f = Solid(kit.Model())
    with pytest.raises(ValueError, match="small tyres only"):
        f.axle(0, 3, 8, large=True, guard=0)


@pytest.mark.parametrize("axis", ["x", "z"])
@pytest.mark.parametrize("width", [6, 8])
def test_banded_shell_has_an_inverted_keel_and_two_sided_crown(real_studio, width, axis):
    a, b = (width // 2 - 1, 0) if axis == "z" else (0, width // 2 - 1)
    code = f"""def design(f):
    f.box({a},{b},0,{2 if axis == "z" else 12},{12 if axis == "z" else 2},2,0)
    f.barrel(0,0,2,{width},12,1,bands=[(2,297),(8,297)],pads=[6],axis='{axis}')
    f.drum({a if axis == "z" else 6},{b if axis == "x" else 6},{16 if width == 6 else 20},[(2,3,0),(2,1,297)])
    f.trim({a},{b},{7 if width == 6 else 10},{0 if axis == "z" else 90},'dial',71,1,0)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="tube", brief="chamfered", checks=["contour"], box=(0, 0, 12, 12, 0, 25))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "3747b.dat" and p.color == 297 for p in task.parts) == 4
    assert sum(p.name == "3665a.dat" for p in task.parts) == (24 if width == 8 else 0)
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(guide))) == poses(expand(sections(source)))


def test_shell_rejects_partial_rings_and_out_of_range_seats():
    from pip_premium.candidate.solid import Solid

    f = Solid(kit.Model())
    for bad in ({"pads": [3]}, {"pads": [12]}, {"bands": [(-2, 4)]}):
        with pytest.raises(ValueError, match="offset"):
            f.barrel(0, 0, 0, 6, 12, 4, **bad)


@pytest.mark.parametrize(("width", "glass"), [(4, 40), (4, 47), (6, 40), (6, 47)])
def test_swept_glazing_preserves_recess_and_connects_to_back(real_studio, width, glass):
    from pip_premium.assembly.fit import contacts

    code = f"""def design(f):
    f.box(0,0,0,{width},12,4,1)
    f.box(1,1,1,{width - 2},5,3,None)
    f.box(1,3,1,{width - 2},2,1,19)
    f.box(1,5,1,{width - 2},1,3,19)
    f.visor(0,0,4,{width},1,{glass},0)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="visor", brief="glazing", checks=["trim"], box=(0, 0, width, 12, 0, 10))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    assert any(p.color == 19 for p in parts)
    index = next(i for i, p in enumerate(parts) if p.name == ("18973.dat" if width == 4 else "65633.dat"))
    assert parts[index].color == glass
    sites = {}
    links = contacts(parts, real_studio.profiles, sites)
    # Both raised sockets must be engaged above the original shoulder.
    for n, part in enumerate(parts):
        if part.name == "93273.dat":
            assert (
                sum(abs(pt[1] + 72) < 0.01 for pair, points in sites.items() if n in pair for pt in points)
                == 2
            )
    assert sum(parts[k].name == "93273.dat" for k in links[index]) == 2
    assert len(links[index]) >= 3
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(guide))) == poses(expand(sections(source)))


def test_review_selects_detail_and_keeps_background_out_of_the_score():
    from PIL import Image
    from pip_premium.candidate.review import closeup

    image = Image.new("RGB", (320, 90), (243, 244, 247))
    for x in range(35):
        for y in range(90):
            image.putpixel((x, y), (0, 0, 0))
            image.putpixel((x + 270, y), (185, 0, 10) if (x + y) % 2 else (45, 45, 45))
    crop = closeup(image, 64)
    assert crop.size == (64, 64)
    assert crop.getcolors() and any(color == (185, 0, 10) for _, color in crop.getcolors())
    assert closeup(image).size == image.size
    assert closeup(Image.new("RGB", (100, 200)), 128).size == (100, 128)


@pytest.mark.parametrize(("name", "y"), [("3700.dat", 10), ("85489a.dat", -20)])
@pytest.mark.parametrize("side", [-1, 1])
def test_half_pin_withdraws_only_stud_out_and_through_a_clear_mouth(real_studio, name, y, side):
    from dataclasses import replace

    import numpy as np
    from pip_premium.assembly import inspect
    from pip_premium.assembly.fit import DualResolutionBodies, contacts
    from pip_premium.assembly.wheels import crank_pin_fit
    from pip_premium.geometry import Piece

    part = Piece(name, 0, np.zeros(3), np.eye(3))
    seat = np.array([0.0, y, side * 10])
    outward = np.array([0.0, 0, side])
    pin = Piece("4274.dat", 0, seat, np.reshape(kit.ry(-90 * side), (3, 3)))
    fit = crank_pin_fit(part, pin, 1)
    assert np.allclose(fit.outward, outward) and not fit.reversible and not fit.interference_fit
    assert not WheelFits(real_studio.lib).match(part, pin)
    assert real_studio.profiles.wheels.match(pin, part).outward.tolist() == (-outward).tolist()
    assert not crank_pin_fit(replace(part, name="85489b.dat"), pin, 1)
    for change in (outward, -outward, np.array([0.3, 0, 0])):
        assert not crank_pin_fit(part, replace(pin, xyz=seat + change), 1)
    for angle in (90 * side, 0, -89 * side):
        assert not crank_pin_fit(part, replace(pin, rotation=np.reshape(kit.ry(angle), (3, 3))), 1)
    cap = Piece("98138.dat", 71, seat + 8 * outward, np.reshape(kit.rx(-90 * side), (3, 3)))
    parts = [part, pin, cap]
    assert set(contacts(parts, real_studio.profiles)[1]) == {0, 2}
    bodies = DualResolutionBodies(parts, real_studio.profiles)
    assert not list(bodies.collisions())
    assert bodies.blocker(1, outward, {0}) is None
    assert bodies.blocker(1, outward, {0, 2}) == 2
    assert inspect(real_studio.profiles, parts, dual=True).instructions


def test_asymmetric_long_pin_seats_respect_the_stop_and_bore_axis():
    import numpy as np
    from pip_premium.assembly.wheels import crank_pin_fit
    from pip_premium.geometry import Piece

    pin = Piece("32556.dat", 0, np.zeros(3), np.eye(3))
    for x in (-20, 0, 20, 10, 30, -21):
        receiver = Piece("32524.dat", 71, np.array([x, 0, -60]), np.reshape(kit.rz(90), (3, 3)))
        fit = crank_pin_fit(receiver, pin, 1)
        if x in (-20, 0, 20):
            assert fit and not fit.reversible and not fit.interference_fit
            assert fit.outward.tolist() == [1 if x == -20 else -1, 0, 0]
        else:
            assert not fit
    for z in (70, 80):
        receiver = Piece("32524.dat", 71, np.array([0, 0, z]), np.reshape(kit.rz(90), (3, 3)))
        assert crank_pin_fit(receiver, pin, 1) is None
    assert crank_pin_fit(Piece("32524.dat", 71, np.zeros(3), np.eye(3)), pin, 1) is None


@pytest.mark.parametrize("pitch", [5, 6, 7])
def test_double_linkage_requires_both_pinned_beams_and_intact_assembly(real_studio, pitch):
    from pip_premium.assembly.fit import contacts

    code = f"""def design(f):
    f.track(0,0,8,{16 + 2 * pitch})
    f.box(1,1,5,6,{14 + 2 * pitch},3,0)
    f.box(1,1,11,6,{14 + 2 * pitch},3,0)
    f.drivers(0,12,4,3,{pitch},drive=True)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="rod", brief="links", checks=["rods"], box=(0, 0, 12, 30, 0, 18))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    pins = [i for i, p in enumerate(parts) if p.name == "32556.dat"]
    assert len(pins) == 2
    for i in pins:
        assert {parts[j].name for j in links[i]} == {
            "85489a.dat",
            "32524.dat",
            {5: "32525.dat", 6: "41239.dat", 7: "32278.dat"}[pitch],
        }
    rods = [i for i, p in enumerate(parts) if p.name == "32524.dat"]
    assert len(rods) == 2
    for i in rods:
        assert {parts[j].name for j in links[i]} == {"3673.dat", "32556.dat"}
        front = next(j for j in links[i] if parts[j].name == "3673.dat")
        assert {parts[j].name for j in links[front]} == {"3700.dat", "32524.dat"}
        # The piston lines up visually with the rod. A clearance gap separates
        # it from the moving end, so it cannot count as a third rod support.
        piston = next(j for j, p in enumerate(parts) if p.name == "3062b.dat" and p.xyz[0] == parts[i].xyz[0])
        assert parts[piston].xyz[1] == parts[i].xyz[1]
        assert parts[i].xyz[2] - parts[piston].xyz[2] == 76
        assert {parts[j].name for j in links[piston]} == {"47905.dat"}
        mount = next(iter(links[piston]))
        housing = next(j for j in links[mount] if parts[j].name == "3941.dat")
        assert {"87087.dat", "47905.dat", "4032a.dat"} <= {parts[j].name for j in links[housing]}
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(guide))) == poses(expand(sections(source)))


@pytest.mark.parametrize("count,pitch,drive", [(2, 6, False), (2, 6, True), (3, 5, True), (3, 6, True), (3, 7, True)])
def test_slim_rod_bearings_and_each_bar_are_independently_attached(real_studio, count, pitch, drive):
    from collections import Counter
    from dataclasses import replace

    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    length = 16 + (count - 1) * pitch
    original = f"""def design(f):
    f.profile = 'side rails'
    f.track(0,0,8,{length})
    f.box(1,1,5,6,{length - 2},3,0)
    f.box(1,1,11,6,{length - 2},3,0)
    f.drivers(0,12,4,{count},{pitch},drive={drive})
"""
    code = dict(sculpt.finish_variants(original, "Heavy rods and cylinders"))["slim rods"]
    assert "f.profile = 'side rails'" in code
    assert "slim rods" not in dict(sculpt.finish_variants(code, "slimmer linkage"))
    assert "slim rods" not in dict(sculpt.finish_variants(original, "finish the roof"))
    layout, _ = _wall_assembly("unused")
    task = build.proposals(real_studio, [], layout, code, organize=False)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    pins = [i for i, p in enumerate(parts) if p.name == "4274.dat"]
    assert len(pins) == 2 * (count + drive)
    for i in pins:
        assert len(links[i]) == 2
        assert {parts[j].name for j in links[i]} & {"85489a.dat", "3700.dat"}
        assert {parts[j].name for j in links[i]} & {"35480.dat", "3623.dat", "3710.dat", "78329.dat"}
    bars = [i for i, p in enumerate(parts) if p.name == "30374.dat"]
    assert len(bars) == 2 * (count - 1 + drive)
    for i in bars:
        assert Counter(parts[j].name for j in links[i]) == {"15712.dat": 2}
    bar = parts[bars[0]]
    shifted = replace(bar, xyz=bar.xyz + bar.rotation[:, 1] * 8)
    clips = [parts[j] for j in links[bars[0]]]
    assert len(contacts([shifted, *clips], real_studio.profiles)[0]) == 1
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_final_replay_checks_printed_order_even_if_the_pose_multiset_matches(real_studio):
    from pip_premium.candidate import replay

    rows = [f"1 4 10 {-8 * n} 10 1 0 0 0 1 0 0 0 1 3024.dat" for n in range(1, 4)]
    source = "\n".join(rows)
    guide = "\n0 STEP\n".join(rows) + "\n0 STEP\n"
    assert replay.verify(real_studio.profiles, source, guide) == 3
    reversed_order = "\n0 STEP\n".join([rows[0], rows[2], rows[1]]) + "\n0 STEP\n"
    with pytest.raises(ValueError, match="no compatible"):
        replay.verify(real_studio.profiles, source, reversed_order)
    with pytest.raises(ValueError, match="final guide"):
        replay.verify(real_studio.profiles, source, guide[:-7])
    with pytest.raises(ValueError, match="does not match"):
        replay.verify(real_studio.profiles, source, guide.replace("1 4 ", "1 0 ", 1))


def test_final_replay_rejects_bad_assembly_arrows_and_missing_attachments(real_studio):
    from pip_premium.candidate import replay

    source = "1 4 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat\n1 1 10 -16 10 1 0 0 0 1 0 0 0 1 3024.dat"
    guide = """0 FILE premium.ldr
1 4 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat
0 STEP
1 16 0 0 0 1 0 0 0 1 0 0 0 1 cap.ldr
0 !BRICKBUILDER APPROACH 0 -1 0
0 !BRICKBUILDER DIRECTION Slide the completed assembly down from above.
0 STEP
0 FILE cap.ldr
1 1 10 -16 10 1 0 0 0 1 0 0 0 1 3024.dat
0 STEP
0 NOFILE
"""
    assert replay.verify(real_studio.profiles, source, guide) == 3
    flipped = guide.replace("APPROACH 0 -1 0", "APPROACH 0 1 0")
    with pytest.raises(ValueError, match="arrow"):
        replay.verify(real_studio.profiles, source, flipped)
    with pytest.raises(ValueError, match="no compatible"):
        replay.verify(real_studio.profiles, source, flipped.replace("down from above", "up from below"))
    with pytest.raises(ValueError, match="unit approach"):
        replay.verify(real_studio.profiles, source, guide.replace("APPROACH 0 -1 0", "APPROACH 0 -3 0"))


def test_guide_direction_accounts_for_the_precision_of_the_written_diagonal():
    from pip_premium.candidate import replay

    guide = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 cap.ldr\n0 !BRICKBUILDER APPROACH -0.70711 0 -0.70711\n0 STEP"
    direction = replay._steps(guide, "main.ldr")["main.ldr"][0].direction
    assert direction == pytest.approx((-(0.5**0.5), 0, -(0.5**0.5)))
    with pytest.raises(ValueError, match="unit approach"):
        replay._steps(guide.replace("0.70711", "0.70712"), "main.ldr")


@pytest.mark.parametrize(
    "vision,parts,rules,expected",
    [
        ("A striped animal with talons", "feather", "", (False, False, False)),
        ("Glazed cabin", "rim and tyres", "", (False, True, True)),
        ("Covered bridge", "railway", "", (True, True, False)),
        ("Geometric shapes", "smooth panel", "f.visor(0,0,0,4,1)", (False, False, True)),
    ],
)
def test_sculpt_specialist_briefs_follow_photo_studies_and_scale_tools(vision, parts, rules, expected):
    from pip_premium.candidate import sculpt

    ref = SimpleNamespace(vision=vision, content=[{"type": "image"}, text("Use the uploaded design")])
    refs = SimpleNamespace(features=[{"feature": "structure", "parts": parts}])
    assert sculpt._specialties(ref, refs, SimpleNamespace(rules=rules)) == expected


def test_sculpt_compact_catalog_preserves_stock_and_customer_constraints(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    refs = Studies(real_studio, [])
    refs.stock["15068"] = refs.stock["11477"] = [14, 71]
    refs.stock["24309"] = [14, 70]
    ref = SimpleNamespace(vision="Symmetrical animal", content=[text("Only yellow and gray")])
    layout = SimpleNamespace(modules=[SimpleNamespace(studies=[])], rules="Use short legs")
    content, examples = sculpt.context(ref, refs, layout)
    palette = content[-1]["text"]
    assert not examples and "f.drivers(" not in palette and "f.visor(" not in palette
    assert "11477 curved slope 1x2x2 14,71" in palette
    assert "15068 curved slope 2x2x2 same colors as 11477" in palette
    assert "24309 curved slope 2x3x3 14,70" in palette
    edited = sculpt.edit_context(content)
    assert edited[0] == ref.content[0]
    assert "same colors as 11477" in edited[-1]["text"]


def _towers():
    """An interleaved child reference and two columns on one deck."""
    m = kit.Model()
    m.add(3795, 0, 60, -8, 20)
    m.add("housing.ldr", 16, 100, -8, 20, kit.ry(90))
    for row in range(2, 22):
        m.add("3023b", 0, 20, -8 * row, 10)
        m.add(3024, 0, 50, -8 * row, 10)
    m.add(3022, 4, 0, -8, 0, group="housing.ldr")
    m.add(3003, 71, 0, -32, 0, group="housing.ldr")
    return {name: list(map(placement, rows)) for name, rows in m.groups.items()}


def test_weak_core_can_receive_a_second_grip_under_a_named_assembly(real_studio):
    from pip_premium.candidate import replay, strength

    groups = _towers()
    task = assembly.check_task(real_studio, [], groups, "Columns")
    assert [w.size for w in strength.inspect(real_studio, task.parts)] == [20]
    with pytest.raises(ValueError, match="20 pieces on one stud"):
        assembly.final(real_studio, [task])

    result = build._reinforce(real_studio, task, "Columns", lambda _: pytest.fail("Unexpected repack"))
    extra = result.groups["main.ldr"][-1]
    assert extra.name == "3023b.dat"
    assert poses(result.parts) == poses(task.parts) + poses([extra])
    assert poses(result.groups["housing.ldr"]) == poses(groups["housing.ldr"])
    src, guide = assembly.final(real_studio, [result])
    assert replay.verify(real_studio.profiles, src, guide) > 0


def test_weak_cut_inside_a_child_cannot_repaint_the_parent(real_studio):
    from pip_premium.candidate import strength

    towers = _towers()
    groups = _loose_core(("columns.ldr", 16, 0, 0, 0))
    groups["columns.ldr"] = towers["main.ldr"]
    groups["housing.ldr"] = towers["housing.ldr"]
    task = assembly.check_task(real_studio, [], groups, "Installation")
    assert not strength._rectangles(task.parts)
    with pytest.raises(ValueError, match="20 pieces on one stud"):
        build._reinforce(real_studio, task, "Installation", lambda _: pytest.fail("Repainted the child"))


def test_bond_search_counts_every_installed_copy_before_accepting_a_repack(monkeypatch):
    from pip_premium.candidate import strength

    groups = _towers()
    groups["main.ldr"].insert(1, placement("1 16 160 -8 20 1 0 0 0 1 0 0 0 1 housing.ldr"))
    expected = expand(groups)
    studio = SimpleNamespace(lib=SimpleNamespace(titles={p.name for p in expected}))
    monkeypatch.setattr(strength, "bond_plans", lambda *_: iter([{0: 1, 1: 0}]))
    examined = []

    def inspect(_, parts):
        examined.append(poses(parts))
        return ["still weak"]

    monkeypatch.setattr(strength, "inspect", inspect)
    assert not list(strength.reweave(studio, expected, ["weak"], lambda _: groups))
    assert examined == [poses(expected)] and len(expected) == 45


def test_repeat_reinforcement_keeps_old_seams_before_a_new_order_search(monkeypatch):
    from pip_premium.candidate import strength

    part = SimpleNamespace(name="3023b.dat")
    studio = SimpleNamespace(lib=SimpleNamespace(titles={part.name: "Plate"}))
    seams = []

    def pack(bonds):
        seams.append(dict(bonds))
        return {"main.ldr": [part] * (6 + len(seams))}

    def plan(_studio, parts, weak):
        a = 2 * len(parts)
        yield {a: a + 1, a + 1: a}

    monkeypatch.setattr(strength, "bond_plans", plan)
    monkeypatch.setattr(strength, "inspect", lambda _, parts: ["weak"] if len(parts) < 9 else [])
    (candidate,) = strength.reweave(studio, [part] * 6, ["weak"], pack)
    assert len(candidate["main.ldr"]) == 9
    assert list(map(len, seams)) == [2, 4, 6]
    assert all(a.items() <= b.items() for a, b in pairwise(seams))
    seams.clear()
    monkeypatch.setattr(strength, "inspect", lambda *_: ["still weak"])
    assert not list(strength.reweave(studio, [part] * 6, ["weak"], pack))
    assert len(seams) == 3


def test_repeat_reinforcement_does_not_bypass_fit_or_accept_conflicting_seams(monkeypatch):
    from pip_premium.candidate import strength

    part = SimpleNamespace(name="3023b.dat")
    studio = SimpleNamespace(lib=SimpleNamespace(titles={part.name: "Plate"}))
    result = {"main.ldr": [part, part]}
    monkeypatch.setattr(strength, "bond_plans", lambda s, p, w: iter([{0: len(p), len(p): 0}]))
    monkeypatch.setattr(strength, "inspect", lambda *_: ["weak"])
    assert not list(strength.reweave(studio, [part], ["weak"], lambda _: result))

    weak = strength.WeakJoint((0, 1), 25, (10, -8, 10))
    task = SimpleNamespace(groups=result, parts=result["main.ldr"], code="", option=0, finishing=0)
    monkeypatch.setattr(strength, "inspect", lambda *_: [weak])
    monkeypatch.setattr(interfaces, "tie_seams", lambda *args, **kwargs: [])
    monkeypatch.setattr(strength, "reweave", lambda *args: iter([result]))
    rejected = []

    def fail(*args):
        rejected.append(args[2])
        raise ValueError("Invalid fit")

    monkeypatch.setattr(build, "_fit", fail)
    with pytest.raises(ValueError, match="25 pieces on one stud"):
        build._reinforce(studio, task, "load", lambda _: result)
    assert rejected == [result]


@pytest.mark.parametrize("angle,rise,hand", [(0, 2, -1), (90, 0, 1), (180, 1, -1), (270, -1, 1)])
def test_tapered_strip_has_a_real_bonded_spar_at_quarter_turns(real_studio, angle, rise, hand):
    from pip_premium.candidate import replay

    code = f"""def design(f):
    f.box(-4,-4,0,14,14,2,72)
    f.box(0,0,2,3,3,16,70)
    f.fringe(0,0,18,{angle},[3,3,6,6,6,3],{hand},70,19,70,{rise})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="strip", brief="taper", checks=["profile"], box=(0, 0, 14, 14, 0, 40))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    ids = [p.name for p in task.parts]
    assert ids.count("78444.dat" if hand == 1 else "78443.dat") == 3
    assert ids.count("43722.dat" if hand == 1 else "43723.dat") == 3
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_fringe_rejects_unsupported_pitch_and_geometry():
    from pip_premium.candidate.solid import Solid

    for fall, lengths, hand in ((3, [3, 3], 1), (0, [4, 6], 1), (0, [3, 3], 0)):
        with pytest.raises(ValueError):
            Solid(None).fringe(0, 0, 0, 90, lengths, hand, 70, 19, 70, fall)


@pytest.mark.parametrize("width", [4, 6])
def test_panoramic_roof_tile_engages_both_real_glazed_ends(real_studio, width):
    from pip_premium.assembly.fit import contacts

    code = f"""def design(f):
    f.box(0,0,0,{width},12,3,1)
    f.box(1,1,1,{width - 2},10,2,None)
    f.visor(0,0,3,{width},1,40,0,panorama=True)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="roof", brief="glass", checks=["profile"], box=(0, 0, width, 12, 0, 10))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    tile = next(i for i, p in enumerate(parts) if p.name == "87079.dat" and p.xyz[1] == -64)
    assert parts[tile].color == 0
    links = contacts(parts, real_studio.profiles)
    assert [parts[i].name for i in links[tile]] == ["18973.dat" if width == 4 else "65633.dat"] * 2


def test_sculpt_organizes_only_the_selected_fully_checked_row(tmp_path, monkeypatch):
    from pip_premium.candidate import repeats, review, sculpt

    session = Meter(None, tmp_path)
    session.sculpt = True
    original = SimpleNamespace(code="a", parts=[])
    selected = SimpleNamespace(code="b", parts=[])
    grouped = SimpleNamespace(code="b", parts=[], adjusted_seats=())
    checked = []
    monkeypatch.setattr(sculpt, "context", lambda *_: ([], []))
    monkeypatch.setattr(build, "script", lambda *a, **kw: original.code)
    monkeypatch.setattr(build, "_retain", lambda *_: None)
    monkeypatch.setattr(build, "_finish", lambda *_, compact: [selected])
    monkeypatch.setattr(review, "select", lambda *a: a[-2][1])

    def propose(*args, **kwargs):
        assert not kwargs["organize"]
        return [original]

    def factor(studio, tasks, task, title):
        assert task is selected
        return grouped

    monkeypatch.setattr(build, "proposals", propose)
    monkeypatch.setattr(repeats, "factor", factor)
    monkeypatch.setattr(assembly, "final", lambda s, ts, l: checked.append(ts))
    layout = SimpleNamespace(modules=[SimpleNamespace(name="test")], lift=False)
    assert build.design(session, None, None, None, layout, [], "", set()) is grouped
    assert checked == [[grouped]]


@pytest.mark.parametrize("width,axis", [(6, "x"), (6, "z"), (8, "x"), (8, "z")])
def test_round_endcap_engages_both_anchors_and_replays(real_studio, width, axis):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    mid = width // 2 - 1
    support = (mid, 0, 0, 2, 10, 4, 72) if axis == "z" else (0, mid, 0, 10, 2, 4, 72)
    code = f"""def design(f):
    f.box{support}
    f.barrel(0,0,4,{width},10,0,bands=[(4,297)],axis='{axis}',cap=(72,297))
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="cap", brief="detail", checks=["disc"], box=(0, 0, 12, 12, 0, 28))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    sites = {}
    links = contacts(parts, real_studio.profiles, sites)
    name = "44375b.dat" if width == 6 else "3961.dat"
    index = next(i for i, p in enumerate(parts) if p.name == name)
    assert {parts[i].name for i in links[index]} == {"4032a.dat", "18674.dat"}
    assert any(sum(parts[j].name == "87087.dat" for j in group) == 2 for group in links)
    # Compare actual mesh vertices against the face of the shell. Width 8
    # needs one additional round plate to keep its deeper rim clear.
    dish = parts[index]
    outer = 2 if axis == "z" else 0
    vertices = real_studio.lib.mesh(name)[0].reshape(-1, 3) @ dish.rotation.T + dish.xyz
    assert vertices[:, outer].max() == pytest.approx(0, abs=0.001)
    handle = next(p for p in parts if p.name == "98138.dat")
    face = real_studio.lib.mesh(handle.name)[0].reshape(-1, 3) @ handle.rotation.T + handle.xyz
    assert face[:, outer].min() == pytest.approx(-32 if width == 6 else -40, abs=0.001)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_round_endcap_rejects_incompatible_size_and_obstructed_installation(real_studio):
    from pip_premium.candidate.solid import Solid

    with pytest.raises(ValueError, match="wide disc"):
        Solid(None).medallion(0, 0, 3, 0, 7, 0, 1)
    code = """def design(f):
    f.box(0,-4,0,8,8,26,0)
    f.medallion(3,0,8,0,8,0,297,72)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="blocked", brief="detail", checks=["disc"], box=(0, 0, 8, 8, 0, 26))],
    )
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code)


@pytest.mark.parametrize(
    "angle,run,length", [(0, 3, 6), (90, -8, 12), (180, -3, 8), (270, 8, 12), (0, 3, 10)]
)
def test_swept_wedge_has_two_distinct_rigid_wall_joints(real_studio, angle, run, length):
    import numpy as np
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    x, z = {0: (4, 1), 90: (1, 9), 180: (8, 10), 270: (10, 1)}[angle]
    code = f"""def design(f):
    f.box(0,0,0,12,12,2,72)
    f.box(1,1,2,10,10,40,70)
    f.sweep({x},{z},35,{angle},{run},{length},0,1,70,{-1 if run < 0 else 1})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="wing", brief="spar", checks=["tip"], box=(0, 0, 12, 12, 0, 48))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    anchors = [i for i, p in enumerate(parts) if p.name == "87087.dat"]
    assert len(anchors) == 2
    assert np.linalg.norm(parts[anchors[0]].xyz - parts[anchors[1]].xyz) == pytest.approx(
        100 if abs(run) == 3 else 200
    )
    (spar,) = links[anchors[0]].keys() & links[anchors[1]].keys()
    assert np.linalg.det(parts[spar].rotation) == pytest.approx(1)
    assert abs(parts[spar].rotation[1, 0]) == pytest.approx(0.8 if abs(run) == 3 else 0.6)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_diagonal_mount_rejects_incompatible_span_and_trapped_tip(real_studio):
    from pip_premium.candidate.solid import Solid

    for run, size in ((4, 6), (8, 8)):
        with pytest.raises(ValueError, match="signed run"):
            Solid(None).sweep(0, 0, 9, 0, run, size, 0, 1)
    code = """def design(f):
    f.box(-2,-1,0,14,8,2,0)
    f.box(0,1,2,10,3,24,70)
    f.sweep(4,1,19,0,3,10,0,1,70)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="wing", brief="spar", checks=["tip"], box=(0, 0, 14, 8, 0, 26))],
    )
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code)


@pytest.mark.parametrize(
    "mode", ["alternate", "truncated", "partial", "bad_shape", "short_budget", "unsettled"]
)
def test_fresh_silhouette_cannot_displace_checked_work_without_a_valid_selection(tmp_path, monkeypatch, mode):
    from pip_premium.candidate import review

    session = Meter(None, tmp_path)
    session.sculpt = True
    content = (
        [text("user limit 80"), text("old outline\nCore colors by ID: 1 blue")],
        [text("old examples")],
    )
    live = SimpleNamespace(
        code="def design(f):\n    f.box(0,0,0,1,1,1,0)",
        parts=[placement("1 0 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat")],
    )
    alt = SimpleNamespace(parts=[placement("1 1 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat")])
    layout = SimpleNamespace(modules=[SimpleNamespace(name="shape")])
    monkeypatch.setattr(review, "proof", lambda *args: {"type": "image", "source": "draft"})
    events = []

    def generate(meter, query, *args):
        assert meter.bucket == "build" and meter.hold == Decimal("0.27")
        blocks = query["messages"][0]["content"]
        assert args[0] == 2400
        assert blocks[:-1] == [
            text("user limit 80"),
            text("Core colors by ID: 1 blue"),
            {"type": "image", "source": "draft"},
        ]
        assert "2|    f.box(0,0,0,1,1,1,0)" in blocks[-1]["text"]
        if mode == "short_budget":
            raise StopBuild("budget_build")
        if mode == "unsettled":
            raise StopBuild("unsettled_request")
        output = '[[2,2,"    f.box(0,0,0,1,1,1,1)"]]'
        if mode == "partial":
            output = output[:-1] + ',[3,3,"broken'
        if mode == "truncated":
            output = output[:10]
        return SimpleNamespace(
            stop_reason="max_tokens" if mode in ("truncated", "partial") else "end_turn",
            content=[SimpleNamespace(type="text", text=output)],
        )

    def construct(*args, **kwargs):
        assert args[3] == "def design(f):\n    f.box(0,0,0,1,1,1,1)"
        events.append("fit")
        assert not kwargs["organize"]
        if mode == "bad_shape":
            raise ValueError("collision")
        return [alt]

    def compare(*args, concept=False):
        assert concept and args[-2] == [live, alt]
        events.append("compare")
        return alt, "Raise the bow"

    monkeypatch.setattr(build, "send", generate)
    monkeypatch.setattr(build, "proposals", construct)
    monkeypatch.setattr(review, "select", compare)
    args = (session, None, None, content, "", layout, live, set())
    if mode == "unsettled":
        with pytest.raises(StopBuild, match="unsettled_request"):
            build._explore(*args)
        return
    winner, feedback = build._explore(*args)
    if mode in ("alternate", "partial"):
        assert winner is alt and feedback == "Raise the bow" and events == ["fit", "compare"]
    else:
        assert winner is live and not feedback and "compare" not in events


def test_concept_preference_reserves_required_reviews_and_is_not_approval(tmp_path, monkeypatch):
    from pip_premium.candidate import review

    session = Meter(None, tmp_path)
    session.sculpt = True
    history = []
    session.event = lambda **data: history.append(data)
    ref = SimpleNamespace(content=[text("subject")], vision="profile", focus=lambda module: [])
    choices = [SimpleNamespace(parts=[], option=i) for i in range(2)]
    monkeypatch.setattr(review, "sheet", lambda *a, **kw: None)
    monkeypatch.setattr(review, "encode_image", lambda *_: {"type": "image"})
    vote = SimpleNamespace(
        type="tool_use",
        name="select_row",
        input={"approved": True, "row": 2, "feedback": "Keep larger windows"},
    )
    monkeypatch.setattr(review, "send", lambda *a: SimpleNamespace(stop_reason="tool_use", content=[vote]))
    selected, hint = review.select(session, None, ref, None, [], choices, 0, concept=True)
    assert selected is choices[1] and hint == "Keep larger windows"
    assert session.hold == Decimal("0.075") and session.bucket == "section_review"
    assert history[0]["concept_row"] == 2 and "section_pass" not in history[0]


def test_trial_snapshot_rejects_replaced_brief_photo_catalog_or_element(tmp_path, monkeypatch):
    from pip_premium.candidate import benchmark

    library = tmp_path / "library"
    parts = library / "parts"
    parts.mkdir(parents=True)
    file = parts / "3024.dat"
    sku = tmp_path / "supplier.csv"
    file.write_bytes(b"geometry")
    sku.write_bytes(b"stock")
    monkeypatch.setattr(benchmark, "catalog_path", lambda: sku)
    monkeypatch.setattr(benchmark, "default_library_dir", lambda: library)
    data = {"prompts": {"Q01": "a new idea"}, "strategy": "sculpt"}
    photo = tmp_path / "Q11.jpg"
    photo.write_bytes(b"photo")
    manifest = tmp_path / "manifest.json"
    data["snapshot"] = benchmark._snapshot(data, photo.read_bytes())
    manifest.write_text(json.dumps(data))
    assert benchmark.frozen_manifest(tmp_path) == data
    for path, field in ((photo, "photo"), (sku, "supplier"), (file, "geometry")):
        before = path.read_bytes()
        path.write_bytes(b"replacement")
        with pytest.raises(ValueError, match=field):
            benchmark.frozen_manifest(tmp_path)
        path.write_bytes(before)
    data["prompts"]["Q01"] = "different"
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="schedule"):
        benchmark.frozen_manifest(tmp_path)


def test_trial_evidence_detects_order_only_edits_and_changed_inventory(tmp_path):
    from pip_premium.candidate import evaluation, jobs

    ledger = Ledger(tmp_path / "charges.sqlite3")
    call = ledger.reserve("build", "build", 500, 0, 500, Decimal(0))
    ledger.settle(call, "end_turn", {"input_tokens": 500, "output_tokens": 50})
    pieces = [f"1 4 10 {-8 * i} 10 1 0 0 0 1 0 0 0 1 3024.dat" for i in (1, 2)]
    (tmp_path / "model.mpd").write_text("\n".join(pieces))
    guide = tmp_path / "model.ldr"
    guide.write_text("\n0 STEP\n".join(pieces) + "\n0 STEP\n")
    inventory = tmp_path / "parts.csv"
    inventory.write_text("3024,4,2")
    result = {
        **jobs.charges(ledger),
        "approved": True,
        "steps": 2,
        "verification": {"steps": 2},
        "artifacts": jobs.artifact_digests(tmp_path),
    }
    record = tmp_path / "result.json"
    record.write_text(json.dumps(result))
    assert evaluation.load_job(tmp_path) == result
    for path, changed in (
        (guide, "\n0 STEP\n".join(reversed(pieces)) + "\n0 STEP\n"),
        (inventory, "3024,4,1"),
    ):
        before = path.read_text()
        path.write_text(changed)
        with pytest.raises(ValueError, match="changed"):
            evaluation.load_job(tmp_path)
        path.write_text(before)
    result["steps"] = 1
    record.write_text(json.dumps(result))
    with pytest.raises(ValueError, match="step count"):
        evaluation.load_job(tmp_path)


@pytest.mark.parametrize("obstruction", ["cut", "covered", "flat", "tone", "floor", "stock", "none"])
def test_inverted_slope_respects_gaps_stock_and_existing_supports(monkeypatch, obstruction):
    from io import StringIO

    from pip_premium.candidate import shapes, solid

    monkeypatch.setattr(solid, "S", solid.S | shapes.SHAPES)
    palette = '{"3665a":[1]}' if obstruction != "stock" else '{"3665a":[4]}'
    monkeypatch.setattr(solid, "open", lambda path: StringIO(palette), raising=False)
    body = solid.Solid(None)
    body.box(0, 1, 3, 1, 1, 4, 1)
    body.box(0, 0, 5, 1, 1, 2, 1)
    if obstruction != "floor":
        body.box(0, 3, 0, 1, 1, 1, 1)
    if obstruction == "cut":
        body.box(0, 0, 3, 1, 1, 1, None)
    elif obstruction == "covered":
        body.covered.add((0, 1, 5))
    elif obstruction == "flat":
        body.flat.add((0, 1))
    elif obstruction == "tone":
        body.box(0, 1, 4, 1, 1, 1, 4)
    before = body.cells.copy()
    installed = []
    body.place = lambda *args: installed.append(args)
    solid.lower_edges(body)
    if obstruction == "none":
        assert installed == [("3665a", 0, 0, 3, 1, 0)]
        assert body.cells[(0, 1, 6)] == 1
    else:
        assert not installed and before == body.cells


def test_curved_underside_installs_without_a_support_in_the_gap(real_studio):
    from pip_premium.candidate import replay

    code = """def design(f):
    B=f.box
    B(0,0,0,8,8,2,0)
    B(0,5,2,8,3,12,72)
    B(0,0,10,8,8,5,1)
    B(0,3,7,2,2,3,1)
    B(0,2,8,2,1,2,1)
    B(0,1,9,2,1,1,1)
    B(5,0,7,1,2,3,1)
    B(5,2,8,1,1,2,1)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="contour", brief="underside", checks=["gap"], box=(0, 0, 8, 8, 0, 15))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    ids = {p.name for p in task.parts}
    assert {"3747b.dat", "3665a.dat"} <= ids
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("a, hand, rise", [(0, 1, 2), (90, -1, 0), (180, -1, 2), (270, 1, 0)])
def test_swept_fan_has_two_seats_per_panel_and_authentic_wedges(real_studio, a, hand, rise):
    import numpy as np
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    w, d = (3, 4) if a % 180 else (4, 3)
    x, z = ((0, 6) if a % 180 else (6, 0)) if hand < 0 else (0, 0)
    code = f"""def design(f):
    f.box(-1,-1,0,{5 if a % 180 else 12},{12 if a % 180 else 5},2,72)
    f.box({x},{z},2,{w},{d},32,70)
    f.fan(0,0,34,{a},[6,8,10],{hand},70,297,70,{rise})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="Fan", brief="swept", checks=["tips"], box=(0, 0, 26, 26, 0, 60))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    joints = contacts(parts, real_studio.profiles)
    anchors = {i for i, p in enumerate(parts) if p.name == "87087.dat"}
    assert len(anchors) == 6
    plates = [
        i
        for i, j in enumerate(joints)
        if len(anchors.intersection(j)) == 2 and abs(parts[i].rotation[1, 1]) < 0.001
    ]
    assert len(plates) == 3
    for i in plates:
        assert np.linalg.det(parts[i].rotation) == pytest.approx(1)
        assert abs(parts[i].rotation[1, 0]) == pytest.approx(0.8)
    wedge = "78444.dat" if hand == 1 else "78443.dat"
    assert sum(p.name == wedge for p in parts) == 3
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


def test_swept_fan_rejects_invalid_rotations_offsets_and_lengths():
    from pip_premium.candidate.solid import Solid

    for a, widths, hand, rise in [
        (13, [6, 8], 1, 1),
        (90, [5, 8], 1, 1),
        (0, [6], 1, 1),
        (0, [6, 6], 0, 1),
        (180, [8, 8], 1, 4),
    ]:
        with pytest.raises(ValueError):
            Solid(None).fan(0, 0, 30, a, widths, hand, 0, 1, 0, rise)


def test_bounded_repair_keeps_photo_limits_and_ingredient_colors():
    from pip_premium.candidate import sculpt

    spec = """Old plan
Measured construction tools
f.drum(x,z,h) circular
f.visor(x,z,h) raked roof
f.sweep(x,z,h) palette
f.fan(x,z,h) uses sweep
f.band(x,z,h) colors
Core colors by ID
Restricted inventory. First lots [('15068', 1, 3)]
11477 curved slope 1x2x2 1,4
15068 curved slope 2x2x2 same colors as 11477
4073 round plate 1x1x1 1
3700 technic hole 2x1x3 71"""
    original = [text("No red. At most 60 parts."), {"type": "image", "source": "photo"}]
    data = [*original, text(spec)]
    result = sculpt.repair_context(data, "P=f.part; P(15068,0,0,0,1); f.fan(1,2,3)", "3700.dat disconnected")
    assert result[:-1] == original
    instructions = result[-1]["text"]
    for term in ("Restricted inventory", "f.fan", "f.sweep", "11477 curved", "15068 curved", "3700 technic"):
        assert term in instructions
    for term in ("Old plan", "f.visor", "4073", "f.band"):
        assert term not in instructions
    art = sculpt.repair_context(data, "", "Visual repair: soften")
    assert "f.band" in art[-1]["text"]
    assert "f.band" in data[-1]["text"]


@pytest.mark.parametrize("axis", ["h", "x", "z"])
def test_loft_interpolation_retains_voids_and_internal_ribs(axis):
    from pip_premium.candidate.solid import Solid

    body = Solid(None)
    body.box(4, 4, 4, 1, 1, 1, 72)
    body.loft([(0, 0, 0, 10, 10), (10, 0, 0, 10, 10)], 1, axis, 1)
    assert body.cells[4, 4, 4] == 72
    assert (5, 5, 5) not in body.cells
    assert (0, 0, 0) not in body.cells
    assert body.cells[0, 5, 5] == 1
    assert body.cells[5, 0, 5] == 1
    assert body.cells[5, 5, 0] == 1
    assert all(0 <= min(key) and max(key) < 10 for key in body.cells)
    body.loft([(0, 0, 0, 10, 10), (10, 0, 0, 10, 10)], None, axis)
    assert not body.cells
    assert (4, 4, 4) in body.protected


def test_loft_rejects_ambiguous_or_excessive_stations():
    from pip_premium.candidate.solid import Solid

    origin = (3, 0, 0, 3, 3)
    for last in [(2, 1, 1, 9, 9), (6, 0, 0, -1, 3), (6, 0, 0, 1.1, 3), (6, 0, 0, 4), (400, 0, 0, 60, 60)]:
        with pytest.raises(ValueError):
            Solid(None).loft([origin, last], 1)


@pytest.mark.parametrize("axis,wall", [("x", 1), ("z", 2), ("h", 0)])
def test_lofted_body_uses_stock_and_replays_from_the_opening_layer(real_studio, axis, wall):
    from pip_premium.candidate import replay

    stations = (
        [(2, 5, 5, 7, 7), (10, 2, 2, 14, 12), (22, 4, 4, 10, 11), (31, 5, 8, 6, 5)]
        if axis == "h"
        else [(1, 6, 2, 6, 9), (6, 3, 2, 12, 17), (12, 3, 2, 12, 17), (17, 6, 2, 6, 7)]
    )
    code = f"""def design(f):
    f.box(0,0,0,18,18,2,72)
    f.loft({stations},1,'{axis}',{wall})
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="Loft", brief="shell", checks=["contour"], box=(0, 0, 18, 18, 0, 32))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert {p.color for p in task.parts} == {1, 72}
    assert {p.name for p in task.parts} & {"50950.dat", "24309.dat", "15068.dat", "11477.dat"}
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


def test_thirty_automatic_copies_keep_all_prefix_checks_and_one_definition(real_studio, monkeypatch):
    from pip_premium.candidate import repeats, replay

    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,8,6,0,0)
    for i in range(30):
        x,z=i%6,i//6
        b(x,z,1,1,1,0)
        p(x,z,1,1,4,71)
        t(x,z,1,1,5,4)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    original = assembly.check_task(real_studio, [], groups, "rack")
    counts = []
    original_check = real_studio.validate_parts

    def validate(parts):
        counts.append(len(parts))
        if original_check:
            original_check(parts)

    monkeypatch.setattr(real_studio, "validate_parts", validate)
    task = repeats.factor(real_studio, [], original, "rack")
    assert poses(original.parts) == poses(task.parts)
    assert len(task.units) == 31 and len(task.groups) == 2
    assert set(range(1, 92, 3)) <= set(counts)
    assert counts.count(3) >= 30
    source, guide = assembly.final(real_studio, [task])
    assert guide.count("!BRICKBUILDER COPY ") == 30 and "COPY 30 30" in guide
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("where, problem", [(0, "plastic conflicts"), (200, "real connector")])
def test_cached_copy_checks_cannot_use_a_future_mount_or_an_occupied_site(real_studio, where, problem):
    groups = sections(f"""0 FILE main.ldr
1 0 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat
1 16 0 0 0 1 0 0 0 1 0 0 0 1 part.ldr
1 16 {where} 0 0 1 0 0 0 1 0 0 0 1 part.ldr
0 FILE part.ldr
1 4 10 -16 10 1 0 0 0 1 0 0 0 1 3024.dat""")
    with pytest.raises(ValueError, match=problem):
        assembly.check_task(real_studio, [], groups, "blocked", repeats=True)


def test_only_preceding_instances_can_support_repeated_parts(real_studio):
    groups = sections("""0 FILE main.ldr
1 0 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat
1 16 0 -8 0 1 0 0 0 1 0 0 0 1 part.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 part.ldr
0 FILE part.ldr
1 4 10 -16 10 1 0 0 0 1 0 0 0 1 3024.dat""")
    with pytest.raises(ValueError, match="real connector"):
        assembly.check_task(real_studio, [], groups, "order", repeats=True)
    root = groups["main.ldr"]
    root[1], root[2] = root[2], root[1]
    assert len(assembly.check_task(real_studio, [], groups, "order", repeats=True).units) == 3


def test_trapped_member_does_not_discard_two_clear_copies(monkeypatch):
    from pip_premium.candidate import repeats

    links = [{1: {(0, 1, 0)}, 2: {(0, 1, 0)}, 3: {(0, 1, 0)}, 4: {(0, 1, 0)}}]
    links += [{0: {(0, -1, 0)}} for _ in range(4)]
    links[4][5] = {(0, 1, 0)}
    links.append({4: {(0, -1, 0)}})
    monkeypatch.setattr(repeats, "contacts", lambda *_: links)
    bodies = SimpleNamespace(blocker=lambda i, axis, fixed: 0 if i == 2 else None)
    monkeypatch.setattr(repeats, "DualResolutionBodies", lambda *_: bodies)
    family = [(frozenset([i]), None, None) for i in (1, 2, 3, 4)]
    chosen = repeats._removable(SimpleNamespace(profiles=None), [None] * 6, [family])
    assert chosen == [[family[2], family[0]]]


@pytest.mark.parametrize("a,x,z", [(0, 0, 0), (90, 0, 0), (180, 0, 3), (270, 3, 0)])
def test_jointed_strip_engages_four_clips_and_replays_from_every_side(real_studio, a, x, z):
    from collections import Counter
    from dataclasses import replace

    import numpy as np
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    code = f"""def design(f):
    f.box(-2,-2,0,8,8,2,0)
    f.box(0,0,2,4,4,32,70)
    f.jointed({x},{z},34,{a},[45,90,90,45],70,297)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="Linkage", brief="panels", checks=["joints"], box=(0, 0, 8, 8, 0, 38))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    pins = [i for i, p in enumerate(parts) if p.name == "30374.dat"]
    assert len(pins) == 4
    for i in pins:
        assert Counter(parts[j].name for j in links[i]) == {"61252.dat": 2, "60470a.dat": 1}
        assert all(len(options) == 2 for options in links[i].values())
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    pin = parts[pins[0]]
    # One unit off the common axis is no longer a legal bar joint.
    displaced = replace(pin, xyz=pin.xyz + np.array([0, 1, 0]))
    receivers = [parts[j] for j in links[pins[0]]]
    assert not contacts([displaced, *receivers], real_studio.profiles)[0]
    # Sliding the shaft past an outer clip loses that engagement.
    shifted = replace(pin, xyz=pin.xyz + pin.rotation[:, 1] * 10)
    assert len(contacts([shifted, *receivers], real_studio.profiles)[0]) == 2


def test_jointed_strip_rejects_bad_pitches_and_blocked_link(real_studio):
    from pip_premium.candidate.linkage import jointed

    for steps in ([], [90], [45, 135], [0, 13], [0] * 5, [45, 90, 135, 180]):
        with pytest.raises(ValueError):
            jointed(None, 0, 0, 0, 0, steps, 0, 1, 71)
    code = """def design(f):
    f.box(0,0,0,8,8,18,70)
    f.jointed(0,4,9,0,[45,90],70,297)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="Trap", brief="panel", checks=["bar"], box=(0, 0, 8, 8, 0, 18))],
    )
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code)


@pytest.mark.parametrize(
    "a, sizes", [(0, [24, 40, 40, 24]), (90, [40, 24, 24, 40]), (180, [40, 40]), (270, [24, 40])]
)
def test_staggered_teeth_fit_each_bearing_and_replay(real_studio, a, sizes):
    w, d = (20, 4) if a % 180 == 0 else (4, 20)
    x, z = {0: (2, 0), 90: (0, 2), 180: (2, 3), 270: (3, 2)}[a]
    code = f"""def design(f):
    f.box(0,0,0,{w},{d},20,0)
    f.gears({x},{z},9,{a},{[(n, 71) for n in sizes]})
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="shaft", brief="drive", checks=["bearing"], box=(0, 0, w, d, 0, 20))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.groups["main.ldr"]
    wheels = [p for p in parts if p.name in ("3648.dat", "3649.dat")]
    assert len(wheels) == len(sizes) == sum(p.name == "4519.dat" for p in parts)
    assert [abs(b.xyz[2 if a % 180 else 0] - a1.xyz[2 if a % 180 else 0]) for a1, b in pairwise(wheels)] == [
        (u + v) * 1.25 for u, v in pairwise(sizes)
    ]
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    # A keyed wheel turned independently of its shaft must fail.
    import numpy as np

    wheels[0].rotation[:] = wheels[0].rotation @ np.array(kit.rz(7.5)).reshape(3, 3)
    with pytest.raises(ValueError):
        assembly.check_task(real_studio, [], task.groups, "shaft")


def test_sculpt_empty_retry_keeps_the_user_and_limits_and_drops_the_unused_blueprint(tmp_path, monkeypatch):
    session = Meter(None, tmp_path)
    session.sculpt = True
    calls = []

    def resume(session, req, tokens, reserve, effort):
        calls.append((req["messages"][0]["content"], effort))
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="def design(f): pass")], stop_reason="end_turn"
        )

    monkeypatch.setattr(build, "send", resume)
    photo = {"type": "image", "source": {}}
    content = (
        [photo, text("customer"), text("plan only\nMeasured construction tools\nRestricted inventory A")],
        [text("example")],
    )
    build.script(session, content, "", 0, error="Truncated. Simplify.")
    prompt, effort = calls[0]
    assert prompt[:2] == [photo, text("customer")]
    assert prompt[2] == text("Restricted inventory A")
    assert "Simplify" in prompt[-1]["text"] and effort == "low"


def test_grid_feedback_distinguishes_builder_height_from_ldraw_y():
    from pip_premium.candidate.sculpt import grid_feedback

    issue = "15068.dat at [60.0, -86.0, -10.0] intersects 3004.dat at [70.0, -72.0, 0.0]."
    message = grid_feedback(issue)
    assert issue in message and "(3,-0.5,10.75)" in message and "(3.5,0,9)" in message
    assert grid_feedback("Too many parts") == "Too many parts"


def _wall_assembly(details):
    design = f"""def design(f):
    f.box(0,0,0,6,6,15,1)
    accents=[("2412b",i,0,71) for i in (0,2)]
    accents+=[{details} for i in (0,2)]
    accents+=[(15068,i,2,1) for i in (0,2)]
    for x,z,a in ((1,0,0),(1,5,180),(0,1,90),(5,1,270)):
        f.plaque(x,z,3,a,4,4,0,accents)
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="walls", brief="inlay", checks=["wall"], box=(0, 0, 6, 6, 0, 15))],
    )
    return layout, design


def test_inlaid_panels_reuse_one_definition_on_four_walls(real_studio):
    layout, design = _wall_assembly('("3069b",i,1,15)')
    task = build.proposals(real_studio, [], layout, design)[0]
    assert set(task.groups) == {"main.ldr", "panel-1.ldr"}
    assert len(task.groups["panel-1.ldr"]) == 7
    assert sum(p.name == "87087.dat" for p in task.parts) == 16
    assert sum(p.name == "panel-1.ldr" for p in task.groups["main.ldr"]) == 4
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))


@pytest.mark.parametrize(
    "details,defect",
    [
        ('("3069b",i,0,15)', "plastic conflicts"),
        ('("3069b",i,1,15,0,3)', "disconnected"),
    ],
)
def test_inlaid_panels_reject_overlap_and_loose_trim(real_studio, details, defect):
    layout, design = _wall_assembly(details)
    with pytest.raises(ValueError, match=defect):
        build.proposals(real_studio, [], layout, design)


@pytest.mark.parametrize("w,color,g", [(4, 4, 47), (6, 1, 40)])
def test_roof_matches_side_windows_and_raked_glazing(real_studio, w, color, g):
    layout = plan.Plan(
        rules="enclosure",
        modules=[plan.Task(name="glass", brief="cockpit", checks=["sills"], box=(0, 0, w, 12, 0, 9))],
    )
    program = f"""def design(f):
    f.box(0,0,0,{w},12,4,{color})
    f.roof(0,0,4,{w},{color},{g})
"""
    result = build.proposals(real_studio, [], layout, program)[0]
    assert sum(p.name == "61678.dat" and p.color == g for p in result.parts) == w - 2
    assert sum(p.name == "3004.dat" and p.color == g for p in result.parts) == 2
    source, guide = assembly.final(real_studio, [result])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))


def test_repair_of_overwritten_loop_body_is_still_checked(monkeypatch):
    calls = []
    code = """def design(f):
    for x in (1, 2):
        for h in (1, 2):
        for h in (1, 2, 3):
        f.face(x,1,3,0,71)
"""
    expected = """def design(f):
    for x in (1, 2):
        f.face(x,1,3,0,71)"""

    def reject(studio, tasks, layout, source, **options):
        calls.append(source)
        if len(calls) == 1:
            raise ValueError("IndentationError: expected an indented block after 'for' statement")
        raise ValueError("loose")

    monkeypatch.setattr(build, "proposals", reject)
    with pytest.raises(ValueError, match="IndentationError"):
        build._checked_options(SimpleNamespace(sculpt=True), None, [], None, code, [], set())
    assert calls == [code, expected]


@pytest.mark.parametrize("angle,height", [(0, 12), (90, 24)])
def test_piston_has_two_continuous_stays_and_replays(real_studio, angle, height):
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="column", brief="detail", checks=["stays"], box=(0, 0, 6, 6, 0, height + 3))],
    )
    code = f"""def design(f):
    f.box(0,0,0,6,6,3,0)
    f.piston(1,1,3,{height},70,71,297,{angle})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "3062b.dat" for p in task.parts) == 2 * (height // 3 - 2)
    source, guide = assembly.final(real_studio, [task])
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))


def test_local_contour_choices_match_the_build_tools_and_do_not_change_the_source():
    from pip_premium.candidate import sculpt

    program = "def design(f):\n    f.visor(0,0,4,4,1)\n    f.axle(0,8,10,guard=1)\n    f.fan()"
    choices = list(sculpt.profiles(program))
    assert [key for key, _ in choices] == ["raked glazing", "fan elevation"]
    for _, code in choices:
        assert code.splitlines()[2:] == program.splitlines()[1:]
        assert not list(sculpt.profiles(code))
    assert not list(sculpt.profiles("def design(f):\n    f.drivers(0,12,4,drive=True)"))


def test_profile_calls_keep_unrelated_openings_axes_and_handrails_separate():
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.oval(1,1,1,6,6,6,0,axis='ball')
    f.box(0,0,0,1,1,4,None)
    f.skin(0,1,3,[],[],axis='x')
    f.rail(0,0,4,0,3,71)
    f.barrel(0,4,3,6,12,0,
             bands=[(4,297)])
"""
    assert list(dict(sculpt.profiles(code))) == ["closer contour", "side rails"]
    for other in (
        code.replace("bands=", "rail=297, bands="),
        code.replace("6,12", "6,6"),
        code.replace("bands=", "pads=") + "    bands = []",
    ):
        assert list(dict(sculpt.profiles(other))) == ["closer contour"]
    assert not list(sculpt.profiles("def design(f):\n    f.barrel("))
    code = """def design(f):
    f.oval(0,0,0,2,8,20,None,'x')
    f.oval(0,0,0,2,4,20,0,'x')
    f.drivers(0,12,4,3,6,4,71,True)
    f.axle(0,0,8)
    guard=1
"""
    assert not list(sculpt.profiles(code))
    choices = dict(sculpt.profiles(code + "    f.oval(0,0,0,2,8,20,0,'x')\n    f.drivers(0,40,4)"))
    assert list(choices) == ["spoked discs", "second linkage"]


def test_local_contours_compare_only_checked_different_results(tmp_path, monkeypatch):
    from pip_premium.candidate import review

    meter = Meter(None, tmp_path)
    base = SimpleNamespace(
        code="def design(f):\n    f.visor(0,0,4,4,1)\n    f.axle(0,8,10,guard=1)",
        parts=[placement("1 0 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat")],
    )
    variant = SimpleNamespace(parts=[placement("1 1 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat")])
    layout = SimpleNamespace(modules=[None])
    checked = []

    def validate(studio, tasks, layout, code, **options):
        checked.append(code)
        if "arches" in code:
            raise ValueError("conflict")
        return [variant]

    def compare(*args, concept):
        assert len(checked) == 2 and args[-2] == [base, variant] and concept
        return variant, "close gap"

    monkeypatch.setattr(build, "proposals", validate)
    monkeypatch.setattr(review, "select", compare)
    monkeypatch.setattr(build, "send", lambda *args: pytest.fail("Paid for an unnecessary second designer"))
    assert build._explore(meter, None, None, [], "", layout, base, set()) == (variant, "close gap")


def test_specialists_compare_two_new_examples_of_their_own_technique(monkeypatch):
    from pip_premium.candidate.studies import Studies

    subject = SimpleNamespace(shelf=None, ws=SimpleNamespace(read=lambda _: "{}"))
    features = [
        {"feature": "side windows", "parts": "windscreen pane"},
        {"feature": "front lamp", "parts": "round headlight and grille"},
        {"feature": "shoulder linkage", "parts": "gear axle coupling lever"},
    ]
    refs = Studies(subject, features)

    def pairs(index):
        for i in range(2):
            yield {"source": f"archive-{index}-{i}"}, {"type": "image", "source": str(i)}

    monkeypatch.setattr(refs, "examples", pairs)
    shown = set()
    for stage, index in [("surfaces", 0), ("pattern", 1), ("finish", 2)]:
        blocks = refs.details(stage, shown)
        assert features[index]["feature"] in blocks[0]["text"]
        assert [json.loads(blocks[i]["text"])["source"] for i in (1, 3)] == [
            f"archive-{index}-0",
            f"archive-{index}-1",
        ]
        assert all(blocks[i]["type"] == "image" for i in (2, 4))
    assert refs.details("finish", shown) == []
    directed = refs.details("finish", set(), "recess the front lamp grille")
    assert "front lamp" in directed[0]["text"]


def test_studied_pair_builds_on_painted_support_and_keeps_exact_guide(real_studio, monkeypatch):
    from pip_premium.candidate import replay, sculpt, studies

    s = real_studio
    feature = {"set": "demo", "feature": "grille", "parts": "grille tile plate"}
    refs = studies.Studies(s, [feature])
    path = "refs/library/grille.mpd"
    child = "vent.ldr"
    m = kit.Model()
    m.add(child, 16, 0, 0, 0)
    m.add("3023b", 0, 60, 16, -60, group=child)
    m.add("2412b", 71, 60, 8, -60, group=child)
    data = "0 FILE main.ldr\n" + m.groups[m.name][0] + "\n0 FILE vent.ldr\n" + "\n".join(m.groups[child])
    shelf = SimpleNamespace(
        paths={},
        descriptions={path: "Example vent"},
        assemblies={path + "#" + child: "grille"},
    )
    monkeypatch.setattr(s, "shelf", shelf)
    monkeypatch.setitem(s.ws.references, path, data)
    monkeypatch.setitem(s.ws.references, studies.MOUNTS, "{}")
    refs.ranked["grille"] = [(path, child)]
    layout = plan.Plan(
        rules="demo",
        modules=[
            plan.Task(
                name="Body",
                brief="vent",
                box=(0, 0, 8, 4, 0, 6),
                checks=["vent"],
                studies=[0],
            )
        ],
    )
    ref = SimpleNamespace(vision="detail", content=[], focus=lambda task: [])
    _, cards = sculpt.context(ref, refs, layout)
    assert "f.pair(" in cards[0]["text"] and cards[2]["type"] == "image"
    card = json.loads(cards[1]["text"])
    assert card["mount"]["key"] in [int(k) for k in refs.mounts]
    assert "braceXZ" in card["mount"]
    assert card["pairLDU"]["ids"][0] == "2412b"
    assert not studies.used_mounts(s, "f.pair(999,0,0,0)")
    assert "pair(m,key" in build.context(s, ref, refs, layout, 0, [])[0][-1]["text"]
    assert refs.example.cache_info().hits
    code = f"""def design(f):
    f.box(0,0,0,8,4,2,0)
    f.pair({card["mount"]["key"]},1,1,2)
    f.pair({card["mount"]["key"]},5,1,2,a=90,colors=[0,0])
"""
    summary = studies.used_mounts(s, code)[0]["text"]
    assert summary.count('"braceXZ"') == 1 and '"2412b"' in summary
    assert "Brot" not in summary
    task = build.proposals(s, [], layout, code)[0]
    source, guide = assembly.final(s, [task])
    assert replay.verify(s.profiles, source, guide) > 0
    assert sorted(p.color for p in task.parts if p.name == "2412b.dat") == [0, 71]
    sites = {}
    studies.contacts(task.parts, s.profiles, sites)
    mounts = set().union(*(points for (a, b), points in sites.items() if a < 4 <= b))
    assert len(mounts) == 4
    assert poses(expand(sections(source))) == poses(expand(sections(guide)))
    for broken, reason in [
        (code.replace(",1,1,2)", ",1,1,5)"), "Paint a support"),
        (code.replace(",1,1,2)", ",5,1,2,a=90)"), "Duplicate"),
        (code.replace("colors=[0,0]", "colors=[123456,0]"), "explicit library color"),
    ]:
        with pytest.raises(ValueError, match=reason):
            build.proposals(s, [], layout, broken)


def test_blind_views_rotate_to_the_model_front_without_revealing_the_bearing(tmp_path, monkeypatch):
    from pip_premium.candidate import evaluation

    model = tmp_path / "one.ldr"
    model.write_text("1 0 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat\n")
    studio = SimpleNamespace(
        lib=SimpleNamespace(titles={"3024.dat": True}),
        profiles=SimpleNamespace(wheels=SimpleNamespace(resolve=lambda parts: parts)),
    )
    monkeypatch.setattr(
        evaluation, "sheet", lambda studio, rows, size: [(key, y, a) for row in rows for key, _, y, a in row]
    )
    views = evaluation._render(studio, model, front=-36.87)
    assert views == [(f"{y}/{p}", y - 36.87, p) for y, p in evaluation.ANGLES]
    for value in ("90", True, 361, float("nan")):
        with pytest.raises(ValueError):
            evaluation._render(studio, model, front=value)


def test_frozen_study_restarts_preflight_entire_schedule_before_spending(tmp_path):
    from pip_premium.candidate import benchmark

    schedule = [(key, arm) for key in benchmark.TRIALS for arm in benchmark.ARMS]
    manifest = {
        "jobs": schedule,
        "prompts": dict.fromkeys(benchmark.SUBJECTS, "one brief"),
        "strategy": "sculpt",
    }
    for key in benchmark.TRIALS[-4:]:
        job = tmp_path / key / "candidate"
        job.mkdir(parents=True)
        (job / "result.json").write_text(json.dumps({"approved": False, "settled": True}))
    with pytest.raises(ValueError, match="Four failed"):
        benchmark._pending(tmp_path, manifest, 1, False)
    jobs, losses = benchmark._pending(tmp_path, manifest, 72, True)
    assert len(jobs) == 68 and losses == 4
    assert jobs[0] == (tmp_path, benchmark.TRIALS[0], "candidate", "sculpt", "one brief")
    assert jobs[1][2:4] == ("baseline", "baseline")
    (job / "result.json").write_text(json.dumps({"approved": False, "settled": False}))
    with pytest.raises(ValueError, match="uncertain"):
        benchmark._pending(tmp_path, manifest, 1, True)
    with pytest.raises(ValueError, match="four workers"):
        benchmark.run(tmp_path, 72, workers=5)


@pytest.mark.parametrize("width,rows,finish", [(4, 4, "lens"), (6, 4, "vent"), (4, 8, "smooth")])
def test_curved_shells_attach_at_each_corner_and_install_as_verified_copies(real_studio, width, rows, finish):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,{width + 2},{width + 2},{rows * 5 // 2 + 3},71)
    for x,z,a in ((1,0,0),(0,1,90),(1,{width + 1},180),({width + 1},1,270)):
        f.shell(x,z,2,a,{width},{rows},1,15,0,'{finish}')
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert set(task.groups) == {"main.ldr", "panel-1.ldr"}
    assert sum(p.name == "67810.dat" for p in task.parts) == 16
    assert sum(p.name == "87087.dat" for p in task.parts) == 16
    assert sum(p.name == "6091.dat" for p in task.parts) == 8 * (max(width, rows) - 4)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_curved_shell_rejects_obstructed_mount(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,6,15,1)
    f.shell(1,0,2,0,4,4,1)
    f.box(0,-2,0,6,4,2,1)
    f.box(1,-2,2,4,2,8,1)
"""
    with pytest.raises(ValueError, match="conflicts|slide into place"):
        build.proposals(real_studio, [], layout, code)


def test_curved_shells_respect_available_stock(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    refs = Studies(real_studio, [])
    ref = SimpleNamespace(vision="Round body", content=[text("Only yellow")])
    layout = SimpleNamespace(modules=[SimpleNamespace(studies=[])], rules="Flat support")

    def description():
        return sculpt.context(ref, refs, layout)[0][-1]["text"]

    assert "f.shell(" in description()
    refs.stock.pop("67810", None)
    assert "f.shell(" not in description()


@pytest.mark.parametrize("pid", [27925, 85080])
@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
def test_quarter_round_retiles_only_the_obstructed_stud(real_studio, pid, yaw):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,4,4,4,1)
    f.part({pid},1,1,4,15,{yaw})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    inner = {0: (30, 50), 90: (50, 50), 180: (50, 30), 270: (30, 30)}[yaw]
    assert any(
        p.name == "3070b.dat" and p.color == 1 and tuple(p.xyz) == (inner[0], -32, inner[1])
        for p in task.parts
    )
    assert any(p.name == f"{pid}.dat" and p.color == 15 for p in task.parts)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("pid", [27925, 85080])
def test_quarter_round_preserves_explicit_support_and_rejects_overlap(real_studio, pid):
    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,4,4,3,1)
    f.part(3022,1,1,3,1)
    f.part({pid},1,1,4,15)
"""
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code)


@pytest.mark.parametrize(
    "diameter,part,a", [(4, "3960", 0), (6, "44375b", 90), (8, "3961", 180), (8, "3961", 270)]
)
def test_clear_ports_have_a_real_transparent_stack_and_four_mounts(real_studio, diameter, part, a):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    x, z = {0: (3, 0), 90: (0, 3), 180: (3, 11), 270: (11, 3)}[a]
    span = 5 if diameter == 8 else 3
    dx, dz = (span, 0) if a % 180 == 0 else (0, span)
    code = f"""def design(f):
    B=f.box
    B(0,0,0,12,12,3,1)
    B({x},{z},3,1,1,19,15)
    B({x + dx},{z + dz},3,1,1,19,15)
    B({x},{z},22,{dx + 1},{dz + 1},1,15)
    f.porthole({x},{z},10,{a},{diameter})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    parts = task.parts
    child = task.groups["panel-1.ldr"]
    assert len(child) == 4 and all(p.color == 47 for p in child)
    assert child[-1].name == part + ".dat"
    links = contacts(parts, real_studio.profiles)
    back = next(i for i, p in enumerate(parts) if p.color == 47 and p.name == child[0].name)
    assert sum(parts[i].name == "87087.dat" for i in links[back]) == 4
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_flat_round_windows_repeat_on_four_walls_with_real_mounts_and_clear_tiles(real_studio):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,8,8,20,19)
    for x,z,a in ((2,0,0),(0,2,90),(2,7,180),(7,2,270)):
        f.porthole(x,z,5,a,base=15)
"""
    alt = dict(sculpt.profiles(code))["flat windows"]
    assert alt == dict(sculpt.finish_variants(code, "Replace these domed portholes"))["flat windows"]
    assert "flat windows" not in dict(sculpt.profiles(code.replace("base=15", "diameter=8")))
    explicit = code.replace("base=15", "base=15,rim=15")
    assert "flat windows" not in dict(sculpt.profiles(explicit))
    task = build.proposals(real_studio, [], layout, alt)[0]
    assert poses(build.proposals(real_studio, [], layout, explicit)[0].parts) == poses(task.parts)
    child = task.groups["panel-1.ldr"]
    assert len(child) == 17
    assert all(p.name != "30357.dat" for p in child)
    assert sum(p.name == "79393.dat" and p.color == 15 for p in child) == 4
    assert sum(p.name == "25269.dat" and p.color == 47 for p in child) == 8
    assert sum(p.name == "panel-1.ldr" for p in task.groups["main.ldr"]) == 4
    links = contacts(task.parts, real_studio.profiles)
    for i, p in enumerate(task.parts):
        if p.name == "79393.dat":
            assert sorted(task.parts[j].name for j in links[i]) == ["3022.dat", "3795.dat"]
    feet = [i for i, p in enumerate(task.parts) if p.name == "3031.dat" and p.color == 47]
    assert len(feet) == 4
    for i in feet:
        assert sum(task.parts[j].name == "87087.dat" for j in links[i]) == 4
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_flat_window_does_not_hide_a_color_shortage_or_a_collision(real_studio, monkeypatch):
    from pip_premium.candidate import sculpt

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,14,4,20,19)
    for x in (2,8):
        f.porthole(x,0,5,0,rim=15)
"""
    with pytest.raises(ValueError, match="rim color"):
        build.proposals(real_studio, [], layout, code.replace("rim=15", "diameter=8,rim=15"))
    with pytest.raises(ValueError, match="conflicts|slide into place"):
        build.proposals(real_studio, [], layout, code + "    f.box(3,-1,0,2,1,20,19)\n")
    original = real_studio.validate_parts

    def restricted(parts):
        original(parts)
        if sum(p.name == "25269.dat" and p.color == 47 for p in parts) > 15:
            raise ValueError("Glass tile shortage.")

    monkeypatch.setattr(real_studio, "validate_parts", restricted)
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match="Glass tile shortage"):
        assembly.check_task(real_studio, [], groups, "Two windows")


def test_painted_window_alternative_requires_concentric_glazing_and_one_accessible_face(real_studio):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,8,8,20,19)
    f.oval(6,1,3,2,6,14,15,'x')
    f.oval(6,2,5,2,4,10,43,'x')
"""
    assert "flat windows" not in dict(sculpt.finish_variants(code, "Improve the angular rear"))
    variant = dict(sculpt.finish_variants(code, "Round side window"))["flat windows"]
    task = build.proposals(real_studio, [], layout, variant)[0]
    assert sum(p.name == "25269.dat" and p.color == 43 for p in task.parts) == 8
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    for change in (
        variant.replace("6,2,5", "6,2,6"),
        variant.replace("10,43", "10,4"),
        variant + "    f.box(8,4,0,1,1,15,1)\n",
        variant + "    f.box(7,2,7,1,1,1,None)\n",
        variant + "    f.box(7,3,5,1,2,10,1)\n",
    ):
        groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(change, 3)))
        assert not any(p.name == "79393.dat" for p in expand(groups))


def test_flat_glazing_prompt_requires_stocked_corners_and_matching_clear_pieces(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    ref = SimpleNamespace(vision="Round window", content=[text("glazed opening")])
    layout = SimpleNamespace(modules=[SimpleNamespace(studies=[])], rules="Keep the pane visible.")
    refs = Studies(real_studio, [])

    def label():
        return next(
            (line for line in sculpt.context(ref, refs, layout)[0][-1]["text"].splitlines() if "rim makes" in line),
            "",
        )

    assert label()
    refs.stock["25269"] = [15, 43]
    assert "Glass [43]" in label()
    refs.stock["3068b"] = [15, 47]
    assert not label()
    refs.stock["25269"] = [47]
    refs.stock.pop("79393")
    assert not label()


def test_round_window_rejects_invalid_width_and_unstocked_glazing(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,12,4,21,1)
    f.porthole(2,0,8,0,SIZE,43)
"""
    with pytest.raises(ValueError, match="diameter"):
        build.proposals(real_studio, [], layout, code.replace("SIZE", "7"))
    with pytest.raises(ValueError, match="unavailable"):
        build.proposals(real_studio, [], layout, code.replace("SIZE", "8"))


def test_repeated_repacked_collision_restores_selected_program_and_view(tmp_path, monkeypatch):
    from pip_premium.candidate import review, sculpt

    session = Meter(None, tmp_path)
    session.sculpt = True
    image = {"type": "image", "source": "chosen"}
    base = SimpleNamespace(code="checked", parts=[])
    monkeypatch.setattr(sculpt, "context", lambda *_: ([text("subject")], []))
    monkeypatch.setattr(build, "_finish", lambda *_, compact: [])
    monkeypatch.setattr(build, "_retain", lambda *_: None)
    seen = []

    def scripted(session, content, guidance, remaining, code, error, *, image, variants, studies):
        assert not studies
        seen.append((code, error, image))
        if len(seen) == 4:
            raise StopBuild("budget_repair")
        return ("checked", "edit1", "edit2")[len(seen) - 1]

    def proposals(studio, tasks, layout, code, **options):
        if code == "checked":
            return [base]
        pair = ("3020.dat", "27925.dat") if code == "edit1" else ("27925.dat", "3020.dat")
        raise ValueError(f"2 plastic conflicts. Most frequent pairs {[(pair, 2)]}. Index {len(seen)}")

    def reject(*args):
        raise review.Revision("keep window visible", base, image)

    monkeypatch.setattr(build, "script", scripted)
    monkeypatch.setattr(build, "proposals", proposals)
    monkeypatch.setattr(review, "select", reject)
    with pytest.raises(StopBuild, match="budget_repair"):
        build.design(session, None, None, None, SimpleNamespace(modules=[None]), [], "", set())
    assert seen[2][0] == "edit1" and seen[2][2] is None
    assert "keep window visible" in seen[2][1]
    assert seen[3][0] == "checked" and seen[3][2] is image
    assert "another construction technique" in seen[3][1] and "keep window visible" in seen[3][1]
    assert "3020.dat" in seen[3][1] and "27925.dat" in seen[3][1]


@pytest.mark.parametrize("blades,pid", [(3, "6041.dat"), (8, "41530.dat")])
@pytest.mark.parametrize("a", [0, 90, 180, 270])
def test_rotors_turn_on_full_depth_axles_and_replay(real_studio, blades, pid, a):
    from pip_premium.candidate import motion, replay

    layout, _ = _wall_assembly("unused")
    x, z = {0: (2, 0), 90: (0, 2), 180: (2, 5), 270: (5, 2)}[a]
    code = f"""def design(f):
    f.box(0,0,0,6,6,14,15)
    f.propeller({x},{z},8,{a},{blades},71,0)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert {pid, "3700.dat", "4519.dat", "32123.dat"} <= {p.name for p in task.parts}
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    with pytest.raises(ValueError, match="fully engaged"):
        motion.require_rotor_clearance(real_studio, [p for p in task.parts if p.name != "4519.dat"])


def test_rotor_sweep_catches_a_later_obstacle_between_blades(real_studio):
    from pip_premium.assembly.fit import DualResolutionBodies
    from pip_premium.candidate import motion

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,6,14,15)
    f.propeller(2,0,8,0,3,71,0)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    rotor = next(p for p in task.parts if p.name == "6041.dat")
    # The lower edge of the swept volume is empty in this parked pose.
    obstacle = placement("1 1 60 -46 -14 1 0 0 0 1 0 0 0 1 3024.dat")
    bodies = DualResolutionBodies([rotor, obstacle], real_studio.profiles)
    assert not bodies.hit(0, 1)
    with pytest.raises(ValueError, match="turning clearance"):
        motion.require_rotor_clearance(real_studio, [*task.parts, obstacle])


def test_rotor_requires_ground_clearance(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,6,10,15)
    f.propeller(2,0,2,0,3,71,0)
"""
    with pytest.raises(ValueError, match="supporting surface"):
        build.proposals(real_studio, [], layout, code)


def test_separate_rotors_reject_intersecting_envelopes_even_if_both_are_parked(real_studio):
    from pip_premium.assembly.fit import DualResolutionBodies
    from pip_premium.candidate import motion

    m = kit.Model()
    # Tips point away from one another. Shaft centres are 65 LDU
    # apart but the sum of the two measured sweep radii exceeds 68.
    for y, angle in ((-120, 0), (-55, 180)):
        m.add(6041, 71, 0, y, 0, kit.rz(angle))
        m.add(4519, 71, 0, y, 0, kit.ry(90))
    m.add(3001, 71, 0, -24, 0)
    parts = list(map(placement, m.groups["main.ldr"]))
    bodies = DualResolutionBodies(parts, real_studio.profiles)
    assert not bodies.hit(0, 2)
    with pytest.raises(ValueError, match="turning clearance"):
        motion.require_rotor_clearance(real_studio, parts)


def test_related_columns_preserve_variants_and_label_only_true_copies(real_studio):
    from pip_premium.candidate import repeats, replay

    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,8,2,0,0)
    for x in (0,3,6):
        for h in range(1,25,6):
            for k in range(2):
                b(x+k,0,1,2,h,71)
                b(x,k,2,1,h+3,71)
        for k in range(2):
            t(x+k,0,1,2,25,4 if x==3 else 1)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    original = assembly.check_task(real_studio, [], groups, "columns")
    task = repeats.factor(real_studio, [], original, "columns")
    assert poses(original.parts) == poses(task.parts)
    assert sorted(len(u.parts) for u in task.units) == [1, 18, 18, 18]
    assert len(task.groups) == 3
    source, guide = assembly.final(real_studio, [task])
    assert guide.count("!BRICKBUILDER COPY ") == 2
    assert guide.count("COPY 2 2") == 1
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("trim,expected", [(0, True), (1, True), (8, True), (9, False), (21, False)])
def test_branch_may_carry_only_small_captive_pieces(trim, expected):
    from pip_premium.candidate import repeats

    # Removing the central section of a chain disconnects its attached tip.
    links = [{} for _ in range(36 + trim)]
    for i in range(1, len(links)):
        links[i - 1][i] = {(0, 1, 0)}
        links[i][i - 1] = {(0, -1, 0)}
    pending = set(range(len(links)))
    fixed = repeats._remaining_core(links, pending, set(range(20, 36)))
    assert fixed == (set(range(20)) if expected else None)


def test_variants_must_share_more_than_dimensions():
    from pip_premium.candidate import repeats

    parts = [SimpleNamespace(name="3004.dat" if i < 16 else "3023b.dat") for i in range(32)]
    columns = {0: [(frozenset(range(i, i + 16)), None, None) for i in (0, 16)]}
    assert list(repeats._related(parts, columns)) == []


@pytest.mark.parametrize("size,cover", [(2, "14769.dat"), (3, "98138.dat"), (4, "67095.dat")])
@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
def test_smooth_optical_inlays_and_their_wall_seats_replay(real_studio, size, cover, yaw):
    import numpy as np
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    x, z = {0: (2, 0), 90: (0, 2), 180: (2, 5), 270: (5, 2)}[yaw]
    code = f"""def design(f):
    f.box(0,0,0,6,6,14,15)
    f.optic({x},{z},5,{yaw},{size},71,43,0)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert [p.color for p in task.parts if p.name == cover] == [43]
    assert sum(p.name == "87087.dat" for p in task.parts) == 2
    if size == 3:
        assert not any(p.name == "4032a.dat" for p in task.parts)
        jumper, dish, pupil = (
            next(p for p in task.parts if p.name == pid + ".dat") for pid in ("18674", "43898", "98138")
        )
        assert [jumper.color, dish.color, pupil.color] == [0, 71, 43]
        assert np.allclose(dish.xyz - jumper.xyz, -8 * jumper.rotation[:, 1])
        assert np.allclose(pupil.xyz - jumper.xyz, -16 * jumper.rotation[:, 1])
    if size == 4:
        assert [p.color for p in task.parts if p.name == "68325.dat"] == [71]
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_optical_inlays_need_size_stock_and_clearance(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,6,14,15)
    f.optic(2,0,5,0,4,71,43,0)
"""
    with pytest.raises(ValueError, match="2, 3 or 4"):
        build.proposals(real_studio, [], layout, code.replace("0,4,71", "0,5,71"))
    with pytest.raises(ValueError, match="unavailable"):
        build.proposals(real_studio, [], layout, code.replace(",43,", ",40,"))
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code + "    f.box(0,-2,0,6,2,14,15)\n")


def test_optical_inlays_need_actual_anchor_stock_for_each_size():
    from pip_premium.candidate import sculpt

    stock = {"4032a": [0, 71], "87087": [0], "68325": [71, 297], "67095": [43]}
    assert "{4: [[71], [43], [0]]}" in sculpt._optics(stock)
    assert not sculpt._optics(dict(stock, **{"87087": [1]}))
    assert not sculpt._optics(dict(stock, **{"68325": [297]}))
    assert not sculpt._optics(dict(stock, **{"67095": []}))


def test_shallow_dish_needs_two_side_studs_and_a_matching_jumper_without_spacers():
    from pip_premium.candidate import sculpt

    stock = {"87087": [15, 1], "18674": [15], "43898": [1], "98138": [0]}
    assert "{3: [[1], [0], [15]]}" in sculpt._optics(stock)
    for part in stock:
        assert not sculpt._optics(dict(stock, **{part: []}))
    assert not sculpt._optics(dict(stock, **{"18674": [71]}))


def test_offer_optics_for_visual_details_only(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    refs = Studies(real_studio, [])
    layout = SimpleNamespace(modules=[SimpleNamespace(studies=[])], rules="Flat support")
    ref = SimpleNamespace(vision="Curved shell with inlaid eyes", content=[text("Use a black rim")])
    assert "f.optic(" in sculpt.context(ref, refs, layout)[0][-1]["text"]
    ref.vision = "Wooden footbridge"
    assert "f.optic(" not in sculpt.context(ref, refs, layout)[0][-1]["text"]


@pytest.mark.parametrize("nested", [False, True])
def test_core_copies_preserve_the_authored_installations(real_studio, monkeypatch, nested):
    from pip_premium.candidate import repeats, replay

    code = """def build(m):
    p,b,t,q=grid(m)
    p(0,0,8,2,0,0)
    for x in (0,3):
        b(x,0,1,1,1,0)
        p(x,0,1,1,4,71)
        t(x,0,1,1,5,4)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + "\n" + code))
    # Two stacked authored caps must stay ordered after the newly discovered copies.
    extra = sections("""0 FILE main.ldr
1 16 120 0 0 1 0 0 0 1 0 0 0 1 detail-2.ldr
1 16 120 -8 0 1 0 0 0 1 0 0 0 1 detail-2.ldr
0 FILE detail-2.ldr
1 4 10 -16 10 1 0 0 0 1 0 0 0 1 3024.dat""")
    if nested:
        extra["small.ldr"] = extra["detail-2.ldr"]
        extra["detail-2.ldr"] = sections("""0 FILE main.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 small.ldr""")["main.ldr"]
    authored = extra.pop("main.ldr")
    groups["main.ldr"][1:1] = authored
    groups.update(extra)
    original = assembly.check_task(real_studio, [], groups, "base")
    monkeypatch.setattr(repeats, "_label", lambda *_: "detail")
    task = repeats.factor(real_studio, [], original, "base")
    if nested:
        assert task is original
        return
    assert set(task.groups) == {"main.ldr", "detail-2.ldr", "detail-3.ldr"}
    assert task.groups["main.ldr"][-2:] == authored
    assert task.groups["detail-2.ldr"] is groups["detail-2.ldr"]
    assert poses(task.parts) == poses(original.parts)
    source, guide = assembly.final(real_studio, [task])
    assert guide.count("COPY 2 2") == 2
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    "width,height,color,wall,cap", [(4, 10, 15, "85080", "5852"), (6, 7, 1, "5152", "76797")]
)
def test_contoured_walls_use_four_real_turns_and_two_stud_joints(
    real_studio, width, height, color, wall, cap
):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    shape = "box" if width == 4 else "oval"
    code = f"def design(f):\n    f.{shape}(0,0,0,{width},{width},{height},{color})"
    original = build.proposals(real_studio, [], layout, code, organize=False)[0]
    expected = poses(original.parts)
    variant = build.proposals(
        real_studio, [], layout, sculpt.rounded(code), organize=False, compare=original
    )[0]
    assert poses(original.parts) == expected != poses(variant.parts)
    sites = {}
    contacts(variant.parts, real_studio.profiles, sites)
    for pid in (cap, wall, *(("79491",) if width == 4 else ())):
        members = [i for i, part in enumerate(variant.parts) if part.name == pid + ".dat"]
        assert len({tuple(variant.parts[i].rotation.round(4).flat) for i in members}) == 4
        for i in members:
            assert any(i in pair and len(points) >= 2 for pair, points in sites.items())
    source, guide = assembly.final(real_studio, [variant])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("rise,pid,count", [(2, "85984", 21), (3, "3039", 21), (6, "60481a", 42)])
def test_continuous_ramps_reuse_rear_studs_and_replay(real_studio, rise, pid, count):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,6,8,1,72)
    for z in range(8):
        f.box(0,z,1,6,1,{rise}*(z+1),25)
"""
    task = build.proposals(real_studio, [], layout, sculpt.rounded(code), organize=False)[0]
    assert sum(p.name == pid + ".dat" for p in task.parts) == count
    if rise >= 3:
        assert sum(p.name == "37352.dat" for p in task.parts) == 3
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("a,dx,dz", [(0, 0, 1), (90, 1, 0), (180, 0, -1), (270, -1, 0)])
@pytest.mark.parametrize("width,small,large,rise", [(1, "54200", "3040b", 3), (2, "85984", "3039", 4)])
def test_short_slopes_can_share_studded_heels_in_all_directions(
    real_studio, a, dx, dz, width, small, large, rise
):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,6,6,2,72)
    for i in range(5):
        x={4 if dx < 0 else 0}+i*{dx}
        z={4 if dz < 0 else 0}+i*{dz}
        f.box(x,z,2,{width if dz else 1},{width if dx else 1},1+{rise}*i,4)
        f.part('{small}',x,z,3+{rise}*i,4,{a})
"""
    assert "pitch" not in dict(sculpt.finish_variants(code, "improve the windows"))
    pitched = dict(sculpt.finish_variants(code, "stepped slope transition"))["pitch"]
    original = build.proposals(real_studio, [], layout, code, organize=False)[0]
    assert sum(p.name == small + ".dat" for p in original.parts) == 5
    task = build.proposals(real_studio, [], layout, pitched, organize=False, compare=original)[0]
    assert sum(p.name == small + ".dat" for p in task.parts) == 1
    joints = contacts(task.parts, real_studio.profiles)
    slopes = [i for i, p in enumerate(task.parts) if p.name == large + ".dat" and p.color == 4]
    assert len(slopes) == 4
    assert all(len(joints[i]) >= 2 for i in slopes)
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


def test_linked_slopes_require_matching_direction_color_stock_and_an_intact_seat(tmp_path, monkeypatch):
    from pip_premium.candidate import corners
    from pip_premium.candidate.solid import Solid

    monkeypatch.chdir(tmp_path)
    Path("refs").mkdir()
    Path("refs/stock.json").write_text('{"3039": [4]}')
    limits = {("3039", 4): 1}
    monkeypatch.setattr(corners, "inventory", lambda _: limits)

    def propose(yaw=0, tone=4, paint=4, rise=3, cut=False):
        body = Solid(None)
        body.box(0, 0, 0, 2, 2, 1, 4)
        body.box(0, 1, 1, 2, 1, 3, paint)
        if cut:
            body.box(1, 1, 2, 1, 1, 1, None)
        body.part(85984, 0, 0, 1, 4)
        body.part(85984, 0, 1, 1 + rise, tone, yaw)
        corners.pitched_steps(body)
        return str(body.features[0][1][0])

    for kw in ({"yaw": 90}, {"tone": 1}, {"paint": 1}, {"rise": 2}, {"cut": True}):
        assert propose(**kw) == "85984"
    assert propose() == "3039"
    assert propose() == "85984"


def test_unmodified_surface_skips_duplicate_checks(real_studio, monkeypatch):
    from pip_premium.candidate import sculpt

    layout, _ = _wall_assembly("unused")
    code = "def design(f):\n    f.box(1,1,0,4,2,1,71)"
    original = build.proposals(real_studio, [], layout, code, organize=False)[0]
    monkeypatch.setattr(build, "_fit", lambda *_: pytest.fail("identical geometry reached validation twice"))
    assert build.proposals(real_studio, [], layout, sculpt.rounded(code), compare=original) == []


@pytest.mark.parametrize("width,screen", [(4, "18972.dat"), (6, "65632.dat")])
@pytest.mark.parametrize("glass", [40, 47])
def test_alternate_glazing_lip_tiles_and_rear_slope_have_equal_height(real_studio, width, screen, glass):
    import numpy as np
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,{width},12,4,1)
    f.box(1,1,1,{width - 2},5,3,None)
    f.roof(0,0,4,{width},1,glass={glass},flush=True)
"""
    task = build.proposals(real_studio, [], layout, code, organize=False)[0]
    names = {p.name for p in task.parts}
    tile = "6636.dat" if width == 6 else "87079.dat"
    assert {screen, tile, "61678.dat"} <= names
    for pid in (screen, tile, "61678.dat"):
        levels = []
        for p in task.parts:
            if p.name == pid:
                vertices = real_studio.lib.mesh(p.name)[0].reshape(-1, 3)
                levels.append((vertices @ p.rotation[1] + p.xyz[1]).min())
        assert np.isclose(min(levels), -72)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    "width,floor,wall,cap", [(4, 79491, 85080, 27925), (6, 30357, 5152, 79393), (8, 30565, 48092, 27507)]
)
def test_curved_rings_replay_on_a_common_centered_mount(real_studio, width, floor, wall, cap):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    d = width // 2 - 2
    code = f"""def design(f):
    f.drum({d},{d},0,[(4,3,0)])
    f.ring(0,0,3,{width},15,courses=2,rim=0)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    for part, n, color in ((floor, 4, 15), (wall, 8, 15), (cap, 4, 0)):
        assert [p.color for p in task.parts if p.name == f"{part}.dat"] == [color] * n
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_round_walls_are_solid_at_the_rim_and_open_at_the_center(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.drum(2,2,0,[(4,3,0)])
    f.ring(0,0,3,8,15)
    f.drum(3,3,4,[(2,3,0)])
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert any(p.name == "3941.dat" for p in task.parts)
    with pytest.raises(ValueError, match="conflict|collision"):
        build.proposals(real_studio, [], layout, code.replace("3,3,4", "3,0,4"))
    with pytest.raises(ValueError, match="disconnected"):
        build.proposals(real_studio, [], layout, code.replace("0,0,3,8", "0,0,6,8"))


def test_curved_rings_use_technique_and_available_floor_wall_and_rim(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    refs = Studies(real_studio, [])
    layout = SimpleNamespace(modules=[SimpleNamespace(studies=[])], rules="Use an accent")
    ref = SimpleNamespace(vision="A hollow circular vessel", content=[text("Wind up clock")])
    assert "f.ring(" in sculpt.context(ref, refs, layout)[0][-1]["text"]
    ref.vision = "Layered rectangular case"
    assert "f.ring(" not in sculpt.context(ref, refs, layout)[0][-1]["text"]


@pytest.mark.parametrize("width", [4, 6, 8])
def test_one_row_inlays_have_two_seats_each_and_one_reusable_guide(real_studio, width):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,{width + 2},{width + 2},9,1)
    for x,z,a in ((1,0,0),(1,{width + 1},180),(0,1,90),({width + 1},1,270)):
        f.band(x,z,3,a,[4]*{width},base=1,grille=0)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert set(task.groups) == {"main.ldr", "panel-1.ldr"}
    assert sum(p.name == "87087.dat" for p in task.parts) == 8
    assert sum(p.name == "2412b.dat" for p in task.parts) == (8 if width == 8 else 4)
    assert sum(p.name == "98138.dat" and p.color == 4 for p in task.parts) == (8 if width == 4 else 16)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    assert guide.count("COPY 4 4") >= 1


def test_one_row_inlay_rejects_unseated_and_overlapping_parts(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,6,9,1)
    f.plaque(0,0,3,0,6,1,1,[(98138,0,0,4),(98138,0,0,4)])
"""
    with pytest.raises(ValueError, match="duplicate|conflicts|Duplicate"):
        build.proposals(real_studio, [], layout, code)
    with pytest.raises(ValueError, match="disconnected"):
        build.proposals(real_studio, [], layout, code.replace("(98138,0,0,4)]", "(98138,2,0,4,0,3)]"))


@pytest.mark.parametrize("mode", ["skylight", "open screen"])
def test_accessible_glazing_replays_and_requires_both_end_seats(real_studio, mode):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    method = "f.roof(0,0,3,6,1)" if mode == "skylight" else "f.canopy(0,0,3,6,12,1)"
    code = f"""def design(f):
    f.box(0,0,0,6,12,3,1)
    f.box(1,1,1,4,10,2,None)
    {method}
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="roof", brief="glass", checks=["profile"], box=(0, 0, 6, 12, 0, 10))],
    )
    key, variant = next(sculpt.profiles(code, open_glazing=True))
    assert key == mode
    task = build.proposals(real_studio, [], layout, variant)[0]
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    if mode == "skylight":
        panels = {i for i, p in enumerate(parts) if p.name == "65632.dat"}
        ties = {i for i, p in enumerate(parts) if p.name == "2431.dat" and p.xyz[1] == -64}
        assert len(ties) == len(panels) == 2
        assert all(set(links[i]) == panels for i in ties)
    else:
        assert sum(p.name == "92583.dat" for p in parts) == 1
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    with pytest.raises(ValueError):
        build.proposals(real_studio, [], layout, variant.replace("(0,0,3,6,", "(0,0,5,6,"))


def test_molded_body_height_uses_top_plane_and_keeps_origin_and_stud_tips():
    import numpy as np
    from pip_premium.candidate import stock

    tops = {"a.dat": -29.52, "b.dat": -4.0, "c.dat": -4.6}
    lib = SimpleNamespace(bounds=lambda name: np.array([[0, tops[name], 0], [20, 8, 20]]))
    stud = SimpleNamespace(kind="stud", point=[10, 0, 10], axis=[0, -1, 0])
    profiles = SimpleNamespace(get=lambda name: SimpleNamespace(ports=[stud]))
    dims = {pid: (2, 1, 1, 1, 0.5) for pid in "abc"}
    assert stock.body_heights(SimpleNamespace(lib=lib, profiles=profiles), dims) == {"a": 5, "b": 1, "c": 2}
    assert dims["a"][2] == 1


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_body_of_offset_molded_part_clears_painted_upper_courses(real_studio, turn):
    from pip_premium.candidate import replay

    code = f"""def design(f):
    f.box(0,0,0,4,4,1,0)
    f.box(0,0,1,4,4,5,1)
    f.part("3829a",1,1,1,0,{turn})
"""
    layout = plan.Plan(
        rules="test", modules=[plan.Task(name="case", brief="fit", checks=["slot"], box=(0, 0, 4, 4, 0, 6))]
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    part = next(p for p in task.parts if p.name == "3829a.dat")
    assert part.xyz[1] == -16
    doc, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")


def test_recovered_truncation_preserves_local_contours_but_avoids_second_full_request(tmp_path, monkeypatch):
    from pip_premium.candidate import review

    meter = Meter(None, tmp_path)
    meter.sculpt = True
    events = []
    meter.event = lambda **kw: events.append(kw)
    monkeypatch.setattr(build, "send", lambda *args: pytest.fail("unnecessary independent designer"))
    module = SimpleNamespace(modules=[None])
    base = SimpleNamespace(code="def design(f):\n    f.box(0,0,0,2,2,2,1)", parts=[])
    assert build._explore(meter, None, None, [], "", module, base, set(), compact=True) == (base, "")
    assert events[-1]["alternative_skipped"] == "previous_truncation"
    alternate = SimpleNamespace(parts=[placement("1 0 10 -8 10 1 0 0 0 1 0 0 0 1 3024.dat")])
    monkeypatch.setattr(build, "proposals", lambda *args, **kw: [alternate])
    monkeypatch.setattr(review, "select", lambda *args, **kw: (alternate, "better profile"))
    base.code = "def design(f):\n    f.visor(0,0,4,4,1)"
    assert build._explore(meter, None, None, [], "", module, base, set(), compact=True) == (
        alternate,
        "better profile",
    )


@pytest.mark.parametrize("slim", [False, True])
def test_spoked_disc_repeated_mounts_in_four_orientations_replay(real_studio, slim):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,12,12,1,0)
    f.box(0,0,1,12,12,13,72)
    f.box(1,1,1,10,10,13,None)
    for x,z,a in [(5,0,0),(0,5,90),(5,11,180),(11,5,270)]:
        f.spokes(x,z,11,a,0,179,72)
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="base", brief="fit", checks=["motif"], box=(0, 0, 12, 12, 0, 24))],
    )
    if slim:
        alt = dict(sculpt.profiles(code))["slim spokes"]
        assert list(sculpt.finish_variants(code, "Open the thick spokes")) == [("slim spokes", alt)]
        assert not list(sculpt.profiles(alt))
        assert not list(sculpt.finish_variants(alt, "thick spokes"))
        code = alt
    task = build.proposals(real_studio, [], layout, code)[0]
    doc, guide = assembly.final(real_studio, [task])
    assert len([k for k in sections(doc) if "spoked-disc" in k]) == 1
    assert sum(p.name == "27507.dat" for p in task.parts) == 16
    if slim:
        links = contacts(task.parts, real_studio.profiles)
        ends = {i for i, p in enumerate(task.parts) if p.name == "35480.dat"}
        rims = {i for i, p in enumerate(task.parts) if p.name == "48092.dat"}
        arms = {i for i, p in enumerate(task.parts) if p.name == "77850.dat"}
        assert len(arms) == len(rims) == len(ends) == 16
        assert all(len(set(links[i]) & ends) == 2 for i in rims)
        assert all(len(set(links[i]) & rims) == 2 for i in ends)
        assert all(len(set(links[i]) & arms) == 1 for i in ends)
        assert sum(p.name == "98138.dat" and p.color == 179 for p in task.parts) == 32
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code.replace("(5,0,0)", "(5,1,0)"))


def test_disc_selector_requires_four_apertures_both_layers_and_a_real_backing():
    from pip_premium.candidate.solid import Solid
    from pip_premium.candidate.spokes import try_disc

    def outline():
        body = Solid(None)
        body.box(0, 0, 0, 8, 2, 20, 0)
        for x in (1, 5):
            for h in (2, 12):
                body.box(x, 0, h, 2, 2, 6, None)
        return body

    for invalid in ("filled", "lost_spoke", "third_color", "mismatch", "missing_wall", "protected", None):
        body = outline()
        if invalid != "missing_wall":
            body.box(3, 2, 0, 2, 1, 14, 72)
        if invalid == "filled":
            body.box(1, 0, 2, 2, 2, 6, 0)
        elif invalid == "lost_spoke":
            body.box(4, 0, 2, 1, 2, 5, None)
        elif invalid == "third_color":
            body.box(1, 0, 0, 1, 2, 1, 4)
        elif invalid == "mismatch":
            body.box(4, 0, 0, 1, 1, 1, 1)
        elif invalid == "protected":
            body.covered.add((0, 0, 0))
        before = body.cells.copy()
        try_disc(body, 0, 0, 0, 8, 20, 0, "z")
        if invalid:
            assert not body.features and body.cells == before
        else:
            assert body.features == [("spokes", (3, 2, 7, 0, 0, 0, 72))]


def test_spoked_discs_require_stock_and_a_specific_design_feature():
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.solid import Solid

    with pytest.raises(ValueError):
        Solid(None).spokes(0, 0, 0, 30, 1, 0)
    refs = SimpleNamespace(
        features=[],
        stock={
            pid: [0, 4]
            for pid in ["3034", "3021", "3020", "48092", "27507", "3069b", "98138", "4032a", "18674", "87087"]
        },
        studio=SimpleNamespace(ws=SimpleNamespace(references={})),
    )
    ref = SimpleNamespace(vision="decorative flanges", content=[text("brass")])
    layout = SimpleNamespace(modules=[SimpleNamespace(studies=[])], rules="a stand")

    def prompt():
        return sculpt.context(ref, refs, layout)[0][-1]["text"]

    assert "f.spokes(" not in prompt()
    ref.vision = "spoked flywheel"
    assert "f.spokes(" in prompt()
    assert "slim_spokes" not in prompt()
    refs.stock.update({pid: [4] for pid in ["3022", "3023b", "35480", "77850"]})
    assert "slim_spokes" in prompt() and "2.4 studs outward. Rim [4]" in prompt()
    refs.stock["35480"] = [0]
    assert "slim_spokes" not in prompt()
    refs.stock["3034"] = [15]
    assert "f.spokes(" not in prompt()
    code = "def design(f):\n    f.oval(0,0,0,8,2,20,0,axis='z')\n    f.oval(1,0,2,6,2,16,None,axis='z')"
    assert next(sculpt.profiles(code))[0] == "spoked discs"


@pytest.mark.parametrize("call", ["f.visor(0,0,2,6,1,panorama=True)", "f.roof(0,0,2,6,1)"])
def test_closed_glazing_uses_all_eight_rear_studs_and_exact_guide(real_studio, call):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    code = f"""def design(f):
    f.box(0,0,0,6,12,2,0)
    {call}
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="case", brief="glass", checks=["slot"], box=(0, 0, 6, 12, 0, 7))],
    )
    variant = sculpt.flush_glazing(code, "Blend roof into glazing")
    assert "f.flush_glazing = True" in variant
    if "panorama" in code:
        assert sculpt.surface_finish(code) == variant
    task = build.proposals(real_studio, [], layout, variant)[0]
    links = contacts(task.parts, real_studio.profiles)
    panels = {i for i, p in enumerate(task.parts) if p.name == "65632.dat"}
    tiles = {i for i, p in enumerate(task.parts) if p.name == "6636.dat" and p.xyz[1] == -56}
    assert len(panels) == 2 and len(tiles) == 4
    for index in panels:
        assert len(set(links[index]) & tiles) == 2
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_truncated_foundation_tells_specialists_to_keep_the_recovered_shape(monkeypatch, tmp_path):
    from pip_premium.candidate import sculpt

    session = Meter(None, tmp_path)
    session.sculpt = True
    module = SimpleNamespace(modules=[None])
    content = ([text("request"), text("Measured construction tools")], [])
    monkeypatch.setattr(sculpt, "context", lambda *_: content)
    calls = iter(
        [
            SimpleNamespace(content=[], stop_reason="max_tokens"),
            SimpleNamespace(
                content=[SimpleNamespace(type="text", text="def design(f): pass")], stop_reason="end_turn"
            ),
        ]
    )
    monkeypatch.setattr(build, "send", lambda *args: next(calls))
    monkeypatch.setattr(build, "proposals", lambda *args, **kwargs: [SimpleNamespace(parts=[])])
    monkeypatch.setattr(build, "_retain", lambda *args: None)

    def finish(*args, compact):
        assert compact
        raise StopBuild("recovered")

    monkeypatch.setattr(build, "_finish", finish)
    with pytest.raises(StopBuild, match="recovered"):
        build.design(session, None, None, None, module, [], "", set())


@pytest.mark.parametrize(("turn", "direction"), [(0, (0, 3)), (90, (3, 0)), (180, (0, 0)), (270, (0, 0))])
def test_bowed_slope_high_end_fills_only_supported_steps(turn, direction, real_studio, monkeypatch):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay
    from pip_premium.candidate.shapes import SHAPES
    from pip_premium.candidate.solid import Solid
    from pip_premium.grid import S

    monkeypatch.setitem(S, "61678", SHAPES["61678"])
    w, d = (1, 4) if turn % 180 == 0 else (4, 1)
    body = Solid(None)
    body.place = lambda *args: None
    body._part(61678, 0, 0, 1, 1, turn)
    assert not body.cells
    body.box(0, 0, 0, w, d, 1, 1)
    body._part(61678, 0, 0, 1, 1, turn)
    assert body.cells[(*direction, 2)] == 1
    assert sum(h > 0 for x, z, h in body.cells) == 3
    code = f"""def design(f):
    f.box(0,0,0,{w},{d},1,1)
    f.part(61678,0,0,1,1,{turn})
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="crown", brief="slope", checks=["support"], box=(0, 0, w, d, 0, 4))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    part = next(i for i, p in enumerate(task.parts) if p.name == "61678.dat")
    assert len(contacts(task.parts, real_studio.profiles)[part]) >= 2
    doc, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")


def test_rounded_spokes_hold_every_quadrant_by_two_rails_and_mount_twice(real_studio):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,12,12,1,0)
    f.box(0,0,1,12,12,13,72)
    f.box(1,1,1,10,10,13,None)
    f.spokes(5,0,11,0,0,71,72)
    f.spokes(11,5,11,270,0,71,72)
"""
    layout = plan.Plan(
        rules="test",
        modules=[plan.Task(name="case", brief="fit", checks=["discs"], box=(0, 0, 12, 12, 0, 24))],
    )
    alt = dict(sculpt.profiles(code))["rounded spokes"]
    task = build.proposals(real_studio, [], layout, alt)[0]
    links = contacts(task.parts, real_studio.profiles)
    rails = {i for i, p in enumerate(task.parts) if p.name == "77850.dat"}
    rims = {i for i, p in enumerate(task.parts) if p.name == "48092.dat"}
    assert len(rails) == 16 and len(rims) == 8
    assert all(len(set(links[i]) & rails) == 2 for i in rims)
    doc, guide = assembly.final(real_studio, [task])
    assert len([k for k in sections(doc) if "spoked-disc" in k]) == 1
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    ("status", "tokens", "fits"),
    [
        ("end_turn", 5399, True),
        ("end_turn", 5400, False),
        ("end_turn", 6100, False),
        ("max_tokens", 5210, False),
    ],
)
def test_short_redraw_uses_first_attempt_usage_even_after_restart(tmp_path, status, tokens, fits):
    meter = Meter(None, tmp_path)
    assert meter.ledger.redraw_fits(5400)
    call = meter.ledger.reserve("task_0_try_0", "build", 500, 0, 7000, Decimal(0))
    meter.ledger.settle(call, status, {"input_tokens": 480, "output_tokens": tokens})
    retry = meter.ledger.reserve("task_0_try_1", "repair", 500, 0, 700, Decimal(0))
    meter.ledger.settle(retry, "end_turn", {"input_tokens": 480, "output_tokens": 300})
    restored = Meter(None, tmp_path)
    assert restored.ledger.redraw_fits(5400) is fits
    if not fits:
        layout = SimpleNamespace(modules=[None])
        base = SimpleNamespace(code="def design(f): pass")
        assert build._explore(restored, None, None, [], "", layout, base, set()) == (base, "")


def test_upright_curves_keep_four_turns_inside_the_original_envelope(real_studio):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.round_walls = True
    f.box(0,0,0,6,6,2,15)
    f.oval(0,0,2,6,6,8,15)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "85080.dat" for p in task.parts) == 8
    assert sum(p.name == "79491.dat" for p in task.parts) == 4
    assert sum(p.name == "27925.dat" for p in task.parts) == 4
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    for p in task.parts:
        vertices = real_studio.lib.mesh(p.name)[0].reshape(-1, 3) @ p.rotation.T + p.xyz
        assert vertices[:, (0, 2)].min() >= -0.01
        assert vertices[:, (0, 2)].max() <= 120.01


@pytest.mark.parametrize(("costly", "expected"), [(True, "budget_section_review"), (False, "edit")])
def test_visual_edit_requires_room_for_the_next_ballot(tmp_path, monkeypatch, costly, expected):
    from pip_premium.candidate import review, sculpt

    session = Meter(None, tmp_path)
    ledger = session.ledger
    context = 22000 if costly else 18000
    call = ledger.reserve("concept", "section_review", context, 1, 850, 0)
    ledger.settle(call, "tool_use", {"input_tokens": context, "output_tokens": 250})
    call = ledger.reserve("check_0", "section_review", 5600, 3, 850, 0)
    ledger.settle(call, "tool_use", {"input_tokens": 5600, "output_tokens": 250})
    # The cheaper case still permits a short vote even if 850 tokens do not fit.
    assert not ledger.fits_comparison(review.SELECTION_TOKENS)
    restart = Meter(None, tmp_path)
    restart.sculpt = True
    monkeypatch.setattr(sculpt, "context", lambda *_: ([], []))
    monkeypatch.setattr(review, "repair_proof", lambda *_: None)
    edits = []

    def script(*args, **kwargs):
        edits.append(args[4])
        raise StopBuild("edit")

    monkeypatch.setattr(build, "script", script)
    old = SimpleNamespace(code="checked", parts=[])
    with pytest.raises(StopBuild, match=expected):
        build.design(restart, None, None, None, SimpleNamespace(modules=[None]), [], "", set(),
                     old=old, feedback="replace the supports")
    assert edits == ([] if costly else ["checked"])
    assert restart.ledger.spent("repair") == 0


def test_optional_comparison_uses_settled_context_and_protects_review_budget(tmp_path):
    from pip_premium.candidate.review import SELECTION_TOKENS

    db = tmp_path / "meter.sqlite3"
    ledger = Ledger(db)
    assert not ledger.fits_comparison(SELECTION_TOKENS)
    call = ledger.reserve("concept", "section_review", 800, 1, 850, 0)
    ledger.settle(call, "tool_use", {"input_tokens": 800, "output_tokens": 200})
    assert not ledger.fits_comparison(SELECTION_TOKENS)
    call = ledger.reserve("check_0", "section_review", 3200, 1, 850, 0)
    ledger.settle(call, "tool_use", {"input_tokens": 3200, "output_tokens": 250})
    assert Ledger(db).fits_comparison(SELECTION_TOKENS)
    # This preliminary estimate cannot authorize a new, much larger request.
    with pytest.raises(StopBuild, match="budget"):
        ledger.reserve("check_0", "section_review", 30000, 4, 850, 0)
    call = ledger.reserve("check_0", "section_review", 18000, 3, 850, 0)
    assert not Ledger(db).fits_comparison(SELECTION_TOKENS)
    ledger.settle(call, "tool_use", {"input_tokens": 18000, "output_tokens": 250})
    assert not Ledger(db).fits_comparison(SELECTION_TOKENS)


@pytest.mark.parametrize(
    "failure,decision",
    [
        ("budget_repair", "approved"),
        ("repeated truncation", "approved"),
        ("budget_repair", "unchanged"),
        ("budget_repair", "rejected"),
        ("unsettled_request", None),
        ("budget_section_review", None),
    ],
)
def test_checked_local_repair_after_failed_edit_preserves_every_gate(
    real_studio, tmp_path, monkeypatch, failure, decision
):
    from pip_premium.candidate import replay, review, sculpt

    session = Meter(None, tmp_path)
    session.sculpt = True
    code = """def design(f):
    f.box(0,0,0,6,6,2,15)
    f.oval(0,0,2,6,6,8,15)
"""
    layout, _ = _wall_assembly("unused")
    monkeypatch.setattr(sculpt, "context", lambda *_: ([], []))
    monkeypatch.setattr(build, "_finish", lambda *_, compact: [])
    scripts, votes = [], []

    def script(*args, **kw):
        scripts.append(args[4])
        if len(scripts) == 1:
            return code
        if failure == "repeated truncation":
            raise ValueError("Truncated edit")
        raise StopBuild(failure)

    def choose(session, studio, ref, module, tasks, choices, remaining, *, correction=""):
        assert ("Smooth the blocky wall" in correction) == bool(votes)
        votes.append(choices)
        if len(votes) == 1:
            call = session.ledger.reserve("check_0", "section_review", 3000, 1, 850, 0)
            session.ledger.settle(call, "tool_use", {"input_tokens": 3000, "output_tokens": 160})
            raise review.Revision("Smooth the blocky wall", choices[0], None)
        assert len(votes) == len(choices) == 2 and choices[0] is votes[0][0]
        assert sum(p.name == "85080.dat" for p in choices[1].parts) == 8
        if decision == "rejected":
            raise review.Revision("Still too bulky", choices[1], None)
        return choices[0] if decision == "unchanged" else choices[1]

    monkeypatch.setattr(build, "script", script)
    monkeypatch.setattr(review, "select", choose)
    args = (session, real_studio, None, None, layout, [], "", set())
    if decision == "approved":
        selected = build.design(*args)
        assert poses(selected.parts) == poses(votes[1][1].parts)
        source, guide = assembly.final(real_studio, [selected])
        assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    else:
        with pytest.raises(StopBuild, match=failure):
            build.design(*args)
    assert len(votes) == (2 if decision else 1)
    assert len(scripts) == (3 if failure == "repeated truncation" else 2)
    prior = (tmp_path / "checked.mpd").read_text()
    assert poses(expand(sections(prior))) == poses(votes[0][0].parts)
    replay.verify(real_studio.profiles, prior, (tmp_path / "checked.ldr").read_text())


@pytest.mark.parametrize("a,x,z", [(0, 0, 0), (90, 0, 0), (180, 0, 2), (270, 2, 0)])
def test_alternating_links_mount_with_a_clear_pin_at_every_joint(real_studio, a, x, z):
    from collections import Counter
    from dataclasses import replace

    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,3,3,43,70)
    f.links({x},{z},43,{a},[45,90,90,90,45,0],70,297)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert "links-1.ldr" in task.groups
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    pins = [i for i, p in enumerate(parts) if p.name == "87994.dat"]
    assert len(pins) == 6
    for i in pins:
        assert Counter(parts[j].name for j in links[i]) == {"61252.dat": 2, "60470a.dat": 1}
        assert all(len(v) == 2 for v in links[i].values())
    # Shift along the pin until it no longer spans the outer pair.
    pin = parts[pins[0]]
    moved = replace(pin, xyz=pin.xyz + pin.rotation[:, 1] * 10)
    assert len(contacts([moved, *(parts[j] for j in links[pins[0]])], real_studio.profiles)[0]) == 2
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_slim_links_reject_unmeasured_bends_and_trapped_assemblies(real_studio):
    from pip_premium.candidate.linkage import links

    for steps in ([], [30], [90], [45, 135], [0] * 7, [45, 90, 135, 180, 225]):
        with pytest.raises(ValueError):
            links(None, steps, 70, 297, 71)
    layout, _ = _wall_assembly("unused")
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(
            real_studio,
            [],
            layout,
            """def design(f):
    f.box(0,0,0,6,6,20,70)
    f.links(1,4,9,0,[45,90],70,297)
""",
        )


@pytest.mark.parametrize(
    "foot,style,height,cap", [(6, "stays", 27, 3), (4, "cone", 24, 2), (4, "plain", 42, 3)]
)
def test_capped_columns_clear_a_shared_deck_and_replay_individual_installations(
    real_studio, foot, style, height, cap
):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,{height},12,4,4,1)
    for x in (0,8):
        f.column(x,0,0,{height},70,72,297,{foot},'{style}',{cap})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "column-1.ldr" for p in task.groups["main.ldr"]) == 2
    assert sum(p.name == "87087.dat" for p in task.groups["column-1.ldr"]) == 8
    assert len(task.units) == 3 and all(u.outward for u in task.units[1:])
    doc, guide = assembly.final(real_studio, [task])
    assert "0 !BRICKBUILDER COPY 2 2" in guide
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")


def test_capped_columns_reject_overlap_and_unknown_sizes(real_studio):
    from pip_premium.candidate.linkage import column

    for height, foot, style, cap in [(22, 4, "stays", 2), (24, 5, "cone", 2), (30, 4, "stays", 4)]:
        with pytest.raises(ValueError):
            column(None, height, 1, 72, 15, foot, style, cap)
    layout, _ = _wall_assembly("unused")
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(
            real_studio,
            [],
            layout,
            """def design(f):
    f.box(0,0,27,11,4,4,1)
    for x in (0,7):
        f.column(x,0,0,27,70,72,297,6,'stays',3)
""",
        )


def test_component_palette_requires_stock_for_each_role():
    from pip_premium.candidate.samples import linkage_tools

    parts = dict.fromkeys(
        ("61252", "3024", "3021", "3022", "3023b", "60470a", "63864", "3069b", "2412b"), (4,)
    )
    assert not list(linkage_tools("segmented hinge", parts))
    parts["87994"] = [71]
    assert "f.links(" in next(linkage_tools("curled appendage", parts))
    assert not list(linkage_tools("cabin", parts))
    parts["2412b"] = [72]
    assert not list(linkage_tools("segmented hinge", parts))
    parts = dict.fromkeys(
        (
            "3943b",
            "87081",
            "18897",
            "3941",
            "4032a",
            "3003",
            "87087",
            "18674",
            "98138",
            "14769",
            "3069b",
            "3062b",
            "43898",
        ),
        (72,),
    )
    assert "f.column(" in next(linkage_tools("hydraulic piston", parts))
    parts["18674"] = [1]
    assert not list(linkage_tools("hydraulic piston", parts))


def test_illustrated_techniques_use_bounded_job_local_cache_and_only_trusted_code(real_studio, monkeypatch):
    import base64
    from io import BytesIO

    from PIL import Image
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    layout, _ = _wall_assembly("unused")
    features = [{"feature": name, "parts": ""} for name in ("gears", "flanged columns", "segmented strip")]
    ref = plan.Reference([text("untrusted_string()")], "illustrated mechanical assembly with optics")
    refs = Studies(real_studio, features)
    original = systems.run_guest
    programs = []

    def capture(studio, program):
        programs.append(program)
        return original(studio, program)

    monkeypatch.setattr(systems, "run_guest", capture)
    _, examples = sculpt.context(ref, refs, layout)
    assert len(programs) == 3 and all("untrusted_string" not in p for p in programs)
    assert all(tool in examples[-2]["text"] for tool in ("f.links(", "f.column(", "f.gears("))
    assert "minX,minZ,maxX,maxZ,minH,maxH" in examples[-2]["text"]
    with Image.open(BytesIO(base64.b64decode(examples[-1]["source"]["data"]))) as image:
        assert image.size == (720, 240)
    assert sculpt.context(ref, refs, layout)[1] == examples
    assert len(programs) == 3

    def reject(_):
        raise ValueError("Fixture exceeds inventory")

    monkeypatch.setattr(real_studio, "validate_parts", reject)
    assert not sculpt.context(ref, Studies(real_studio, features), layout)[1]


@pytest.mark.parametrize(
    "mark,cap,part", [("clock", 4, "14769p0f"), ("eye", 2, "14769p01"), ("lid", 4, "14769p0d")]
)
def test_stock_prints_keep_their_identity_orientation_and_color_in_the_guide(real_studio, mark, cap, part):
    import numpy as np
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,6,6,14,72)
    for x,z,a in ((2,0,0),(0,2,90),(2,5,180),(5,2,270)):
        f.optic(x,z,5,a,{cap},297,15,0,mark='{mark}')
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    faces = [p for p in expand(sections(guide)) if p.name == part + ".dat"]
    assert len(faces) == 4
    for face in faces:
        assert face.color == 15
        assert np.allclose(face.rotation[:, 2], (0, -1, 0))


def test_prints_require_specific_stock_white_and_a_compatible_bezel():
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.solid import Solid

    stock = {"4032a": [0, 71], "87087": [0], "68325": [71], "67095": [43], "14769p0f": [0]}
    assert "'clock'" not in sculpt._optics(stock)
    stock["14769p0f"] = [15]
    assert "'clock'" in sculpt._optics(stock) and "'eye'" not in sculpt._optics(stock)
    for diameter, glass, mark in [(3, 15, "eye"), (2, 19, "clock"), (4, 15, "control")]:
        with pytest.raises(ValueError, match="Printed optics"):
            Solid(None).optic(0, 0, 0, 0, diameter, 0, glass, mark=mark)


def test_tapered_link_variant_keeps_the_pins_and_adds_real_curved_armor(real_studio):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(-3,-2,0,9,7,2,72)
    f.box(0,0,2,3,3,41,72)
    f.links(0,0,43,0,[45,90,90,45,0],70,297)
"""
    name, variant = next(sculpt.finish_variants(code, "curl the segmented arm"))
    assert name == "taper"
    assert not list(sculpt.finish_variants(code, "revise the cabin"))
    assert ("tapered links", variant) in sculpt.profiles(code)
    before, after = (build.proposals(real_studio, [], layout, design)[0] for design in (code, variant))
    assert poses([p for p in before.parts if p.name == "87994.dat"]) == poses(
        [p for p in after.parts if p.name == "87994.dat"]
    )
    assert sum(p.name == "24309.dat" for p in after.parts) == 2
    assert sum(p.name == "50950.dat" for p in after.parts) == 3
    source, guide = assembly.final(real_studio, [after])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    "a,x,z,direction",
    [(0, 2, 0, (0, 0, -1)), (90, 0, 2, (-1, 0, 0)), (180, 2, 6, (0, 0, 1)), (270, 6, 2, (1, 0, 0))],
)
def test_strips_install_on_three_side_studs_when_the_wall_blocks_a_vertical_drop(
    real_studio, a, x, z, direction
):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,7,7,47,72)
    f.links({x},{z},36,{a},[45,90,90,45,0],72,297,taper=70)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert task.units[-1].outward == direction
    wall, strip = task.units
    links = contacts(wall.parts + strip.parts, real_studio.profiles)
    mounts = [i for i in range(len(wall.parts)) if any(j >= len(wall.parts) for j in links[i])]
    assert [wall.parts[i].name for i in mounts] == ["87087.dat"] * 3
    doc, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("a,depth,high", [(0, 3, True), (90, 4, True), (180, 3, False), (270, 4, False)])
def test_curved_seats_repeat_and_steering_jumper_keeps_its_socket(real_studio, a, depth, high):
    from dataclasses import replace

    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    w, d = (depth + 3, 5) if a % 180 else (5, depth + 3)
    x, z = {0: (0, 3), 90: (3, 0), 180: (0, 0), 270: (0, 0)}[a]
    cx, cz = (depth, 0) if a == 270 else (0, depth) if a == 180 else (0, 0)
    code = f"""def design(f):
    f.box(0,0,0,{w},{d},2,72)
    for i in (0,3):
        f.seat({x}+i*{int(a % 180 == 0)},{z}+i*{int(a % 180 != 0)},2,19,0,{a},{depth},{high})
    f.control({cx},{cz},2,0,71,{a})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert len(task.units) == 4
    assert len(task.groups["seat-1.ldr"]) == 8 + int(high)
    assert sum(p.name == "seat-1.ldr" for p in task.groups["main.ldr"]) == 2
    parts = task.parts
    rim = next(p for p in parts if p.name == "16091.dat")
    boss = next(p for p in parts if p.name == "18674.dat")
    assert contacts([rim, boss], real_studio.profiles)[0]
    shifted = replace(rim, xyz=rim.xyz + rim.rotation[:, 0] * 5)
    assert not contacts([shifted, boss], real_studio.profiles)[0]
    doc, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, doc, guide) == guide.count("0 STEP")


def test_seating_obeys_stock_and_rejects_unmeasured_footprints_and_overlaps(real_studio):
    from pip_premium.candidate import samples
    from pip_premium.candidate.solid import Solid

    stock = dict.fromkeys(["3023b", "3069b", "18674", "87087", "16091"], (0,))
    assert "f.control" in next(samples.linkage_tools("dashboard", stock))
    stock["16091"] = [4]
    assert not list(samples.linkage_tools("dashboard seat", stock))
    with pytest.raises(ValueError, match="seat"):
        Solid(None).seat(0, 0, 0, 1, depth=2)
    layout, _ = _wall_assembly("unused")
    with pytest.raises(ValueError, match="Duplicate"):
        build.proposals(
            real_studio,
            [],
            layout,
            """def design(f):
    f.box(0,0,0,4,5,2,71)
    f.seat(0,0,2,19)
    f.seat(1,0,2,4)
""",
        )


def test_real_sample_envelopes_include_the_outermost_mold_and_track(real_studio):
    from pip_premium.candidate import samples, sculpt

    refs = SimpleNamespace(studio=real_studio, features=[{"feature": "connecting rod"}], previews={})
    tools = "f.drivers(x,z,floor)"
    scales = [(10, 40, 20), (12, 40, 20), (13, 30, 16)]
    notes, image = samples.cards(
        refs, "piston", tools, lambda code: sculpt.GRID_SOURCE + sculpt.wrap(code, 3), scales=scales
    )
    assert image["type"] == "image"
    assert notes["text"].count("f.drivers(") == 1 and "drive=True" in notes["text"]
    assert notes["text"].endswith("2 (0, 4, 0)")
    assert len(refs.previews) == 1
    # Same cached fixture, different scales, no rerender.
    rotated, _ = samples.cards(refs, "piston", tools, None, scales=[(30, 13, 16)])
    assert rotated["text"].endswith("0 swap_xz (0, 4, 0)")
    small, _ = samples.cards(refs, "piston", tools, None, scales=[(13, 26, 15)])
    assert "No proposed size" in small["text"]


def test_planning_coupled_wheels_uses_actual_stock_and_matching_rod_colors(real_studio):
    from pip_premium.candidate import samples

    assert samples.running_gear("Three driving wheels")
    assert not samples.running_gear("driver seat and roof rails")
    available = dict.fromkeys(["3700", "3707", "3673", "32556", "47905", "3941", "87087"], (0,))
    available.update({"85489a": [4], "32525": [71, 4], "32524": [71], "4032a": [71], "3062b": [71]})
    assert samples.driver_options(available) == {(2, 6): [71], (3, 5): [4, 71]}
    assert samples.driver_options(available, drive=True) == {(2, 6): [71], (3, 5): [71]}
    advice = samples.driver_scales(real_studio, available)
    assert "4.6 studs" in advice and "W12" in advice
    assert "(3, 5, 26)" in advice and "(3, 6" not in advice
    available["4032a"] = [4]
    assert not samples.driver_options(available, drive=True)
    assert "W12" not in samples.driver_scales(real_studio, available)
    available["3707"] = [4]
    assert not samples.driver_scales(real_studio, available)


def test_rolling_scale_probes_use_measured_diameters_and_clearance(real_studio):
    from pip_premium.candidate import samples

    stock = dict.fromkeys(["66727", "55981", "2458", "18977", "92402"], (0,))
    scales = [(9, 21, 15), (11, 24, 9), (4, 3, 2)]
    report = samples.axle_scales(real_studio, stock, scales)
    assert "D=3 [(0, 3.0, 7.0, 7), (1, 3.7, 8.0, 1)]" in report
    assert "D=3.8 [(0, 2.4, 5.5, 5)]" in report
    assert "scale 0, large=False, axle width 9" in report
    stock.update(dict.fromkeys(["62361", "93273", "85984"], (1,)))
    flared = samples.axle_scales(real_studio, stock, [(12, 24, 12)])
    assert "large=True, axle width 11, fairing lip to width 12, h11 flush" in flared
    assert "h13" not in flared
    assert "fairing" not in samples.axle_scales(real_studio, stock, [(12, 24, 10)])
    stock["92402"] = [1]
    assert "large=True" not in samples.axle_scales(real_studio, stock, scales)
    del stock["2458"]
    assert not samples.axle_scales(real_studio, stock, scales)


@pytest.mark.parametrize("retry", [False, True])
def test_builder_keeps_measured_choices_and_customer_constraints_without_unrelated_tools(retry):
    from pip_premium.candidate import sculpt

    photo = {"type": "image", "source": {}}
    original = [text("Customer notes"), photo]
    content = [
        *original,
        text("""Target X width 9, Z depth 22, H 18 plates.
Use f.visor and a striking profile.
Measured construction tools
Visual goals keep supporting detail in view
f.visor a selected pane
f.roof supporting table
f.control wheel
f.propeller unrelated
f.fan unrelated
f.plaque plate
Restricted inventory A
15068 curve same colors as 3069b
3069b color 4
92950 arch 15"""),
    ]
    cards = [text("f.control(0,0,0)"), photo]
    packet = sculpt.drawing_context(content, cards, retry=retry)
    assert packet[:-1] == original
    tools = packet[-1]["text"]
    assert all(
        key in tools
        for key in (
            "Target X width 9",
            "f.visor a selected",
            "f.roof supporting",
            "f.control wheel",
            "Restricted inventory A",
            "Visual goals",
            "15068 curve",
            "3069b color 4",
        )
    )
    assert "f.propeller" not in tools and "f.fan" not in tools
    assert ("92950" in tools) != retry
    assert ("striking profile" in tools) != retry
    assert "f.propeller" in content[-1]["text"]


_ENCLOSURE = """def design(f):
    f.box(0,0,0,6,12,2,72)
    for x in (0,5):
        f.box(x,0,2,1,12,8,1)
    f.box(0,0,2,6,1,8,1)
    f.box(0,11,2,6,1,8,1)
    for x in (1,3):
        f.seat(x,3,2,19,0,high=False)
"""


@pytest.mark.parametrize(
    "roof,loose",
    [
        ("    f.box(0,6,2,6,6,8,1)\n    f.visor(0,0,10,6,1,40)", 4),
        ("    f.visor(0,0,10,6,1,40,panorama=True)", 0),
        ("    for z in (3,5):\n        f.part(3666,0,z,10,15)", 2),
    ],
)
def test_enclosures_close_after_both_chairs_without_changing_any_part(real_studio, roof, loose):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = _ENCLOSURE + roof
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match="slide into place"):
        assembly.check_task(real_studio, [], groups, "order")
    task = build.proposals(real_studio, [], layout, code)[0]
    source, guide = assembly.final(real_studio, [task])
    assert task.finishing == loose
    assert poses(expand(groups)) == poses(task.parts) == poses(expand(sections(source)))
    assert "0 !BRICKBUILDER COPY 2 2" in guide
    assert all(len(rows) > 1 for name, rows in sections(guide).items() if name.startswith("cover-"))
    if loose:
        assert all(len(unit.parts) == 1 and not unit.moves and unit.outward for unit in task.units[-loose:])
    if "visor" in roof:
        assert "cover-1.ldr" in task.groups
        assert guide.index("seat-1-") < guide.index("cover-1-")
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_finishing_order_never_repairs_a_solid_intersection(real_studio):
    layout, _ = _wall_assembly("unused")
    code = (
        _ENCLOSURE
        + """    for z in (3,5):
        f.part(3666,0,z,9,15)
"""
    )
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code)


@pytest.mark.parametrize("width,flush", [(6, True), (8, False), (10, True), (12, False)])
def test_four_wide_arch_installations_clear_large_tyres_and_replay(real_studio, width, flush):
    from dataclasses import replace

    from pip_premium.assembly.fit import DualResolutionBodies, contacts
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(1,-1,3,{width - 4},18,4,1)
    for j in (3,13): f.axle(-1,j,{width},floor=1,large=True,fairing=1,flush={flush})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    assert len(task.groups["arch-1.ldr"]) == 6
    assert sum(p.name == "arch-1.ldr" for p in task.groups["main.ldr"]) == 4
    parts = task.parts
    arches = [i for i, p in enumerate(parts) if p.name == "62361.dat"]
    tires = [p for p in parts if p.name == "92402.dat"]
    assert len(arches) == 8 and len(tires) == 4
    mounting = {}
    graph = contacts(parts, real_studio.profiles, mounting)
    for i in arches:
        anchors = {site for j in graph[i] for site in mounting[tuple(sorted((i, j)))] if site[1] == -72}
        assert len(anchors) == 2
    lowered = [replace(parts[i], xyz=parts[i].xyz + [0, 8, 0]) for i in arches]
    assert len(list(DualResolutionBodies(lowered + tires, real_studio.profiles).collisions())) == 8
    source, guide = assembly.final(real_studio, [task])
    assert "0 !BRICKBUILDER COPY 4 4" in guide
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    preference = dict(sculpt.finish_variants(code, "Improve the arches"))
    assert "alternate arches" in preference["arch"]


@pytest.mark.parametrize(("width", "flush"), [(6, False), (8, True), (10, False), (12, True)])
def test_arch_lining_clears_both_lips_and_ties_end_supports_to_the_bearing(real_studio, width, flush):
    from dataclasses import replace

    from pip_premium.assembly.fit import DualResolutionBodies, contacts
    from pip_premium.candidate import replay, sculpt

    code = f"""def design(f):
    f.box(1,-1,3,{width - 4},8,4,1)
    f.axle(-1,3,{width},floor=1,large=True,fairing=1,flush={flush})
"""
    assert "lined_arch" in sculpt.surface_finish(code)
    option = dict(sculpt.finish_variants(code, "Gaps around both arches"))["lining"]
    assert "lining" not in dict(sculpt.finish_variants(option, "Close the gaps"))
    assert "lining" not in dict(sculpt.finish_variants(code, "Smoother curves"))
    layout, _ = _wall_assembly("unused")
    task = build.proposals(real_studio, [], layout, option)[0]
    sites = {}
    parts = task.parts
    graph = contacts(parts, real_studio.profiles, sites)
    tiles = [i for i, part in enumerate(parts) if part.name == "6636.dat" and part.xyz[1] == -72]
    assert len(tiles) == 2
    for i in tiles:
        supports = {p for j in graph[i] for p in sites[tuple(sorted((i, j)))]}
        assert {p[2] for p in supports} >= {10, 50, 70, 110}
        bridge = next(j for j in graph[i] if parts[j].name == "3023b.dat" and parts[j].xyz[2] == 60)
        assert "2458.dat" in {parts[k].name for k in graph[bridge]}
    raised = [replace(parts[i], xyz=parts[i].xyz - [0, 8, 0]) for i in tiles]
    arches = [p for p in parts if p.name == "62361.dat"]
    assert len(list(DualResolutionBodies(raised + arches, real_studio.profiles).collisions())) == 2
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_arch_lining_skips_cuts_and_different_color_seats():
    from pip_premium.candidate.solid import Solid

    for color in (None, 4):
        body = Solid(None)
        body.box(2, 3, 7, 1, 1, 1, color)
        prior = body.cells.copy(), body.protected.copy()
        body._line_arch(2, 3, 0, 1)
        assert (body.cells, body.protected) == prior


def test_arch_profiles_require_common_stock_and_the_correct_axle():
    from pip_premium.candidate import samples
    from pip_premium.candidate.solid import Solid

    stock = dict.fromkeys(("62361", "3023b", "24309", "93273", "85984"), (1, 2))
    stock["85984"] = [2]
    stock["24309"] = [1, 15]
    assert list(samples.arch_options(stock)) == [(False, [1]), (True, [2])]
    del stock["62361"]
    assert not list(samples.arch_options(stock))
    with pytest.raises(ValueError, match="large=True"):
        Solid(None).axle(0, 3, 8, fairing=1)
    with pytest.raises(ValueError, match="small tyres only"):
        Solid(None).axle(0, 3, 8, guard=1, large=True, fairing=1)


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_glass_sills_preserve_measured_sockets_and_thin_lenses(real_studio, angle):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    code = f"""def design(f):
    f.box(0,0,0,8,8,3,1)
    f.part(65632,1,1,3,40,{angle})
    f.band(0,0,3,{angle},[47,47],base=0,slim=True)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "test")
    parts = task.parts
    lens = [p for p in parts if p.color == 47]
    assert len(lens) == 1 and lens[0].name == "3023b.dat" and lens[0].xyz[1] == -40
    i = next(j for j, p in enumerate(parts) if p.name == "65632.dat")
    pane = parts[i]
    sites = {}
    links = contacts(parts, real_studio.profiles, sites)[i]
    actual = set().union(*(sites[tuple(sorted((i, j)))] for j in links))
    expected = {
        tuple(pane.xyz + pane.rotation @ port.point)
        for port in real_studio.profiles.get(pane.name).ports
        if port.kind == "socket"
    }
    assert len(expected) == 2 and expected == actual
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_only_paired_single_color_lamps_can_use_a_thin_strip():
    from pip_premium.candidate.solid import Solid

    f = Solid(None)
    for colors in ([1], [1, 4], [47, 47, 47]):
        with pytest.raises(ValueError, match="Slim strips"):
            f.band(0, 0, 0, 0, colors, slim=True)
    f.inset_bands = True
    f.band(0, 0, 0, 0, [1, 4])
    f.band(0, 0, 0, 0, [1, 1])
    f.band(0, 0, 0, 0, [47, 47])
    assert [name for name, _ in f.features] == ["band", "band", "part", "part", "part"]


@pytest.mark.parametrize("edge,shoulder", [(None, 1), (0, 0), (4, 4)])
def test_curved_glass_supports_join_the_pillar_color_unless_trim_is_specified(edge, shoulder):
    from pip_premium.candidate.solid import Solid

    body = Solid(None)
    body.roof(3, 4, 5, 6, 1, edge=edge, flush=True)
    for i in range(3, 9):
        expected = shoulder if i in (3, 8) else (edge or 0)
        assert {body.cells[i, z, h] for z in range(12, 16) for h in (5, 6)} == {expected}
        supports = [params[-1] for name, params in body.features if name == "rake" and params[0] == i]
        assert supports == [expected]


def test_skin_keeps_stripe_boundaries_directions_and_stock():
    from pip_premium.candidate import skin

    colors = [1, 1, 15, 1]
    points = [(0, 0.5), (3, 3), (6, 0.5)]
    stock = {"24309": [1], "50950": [1, 15]}
    limits = {("24309", 1): 2, ("50950", 1): 2, ("50950", 15): 2}
    path = skin.fit_skin(colors, points, stock, limits)
    assert [(j, h, a) for j, h, a, _ in path] == [(0, 0, False), (3, 0, True)]
    for *_, row in path:
        assert [(pid, offset, w, c) for pid, offset, w, c, _ in row] == [
            ("24309", 0, 2, 1),
            ("50950", 2, 1, 15),
            ("50950", 3, 1, 1),
        ]
    assert limits["50950", 15] == 2
    limits["50950", 15] = 1
    with pytest.raises(ValueError, match="No stocked skin"):
        skin.fit_skin(colors, points, stock, limits)
    with pytest.raises(ValueError, match="No stocked skin"):
        skin.fit_skin(colors, points, {"24309": [1, 15]})
    # The rear two rows of studded bows need an additional finish tile.
    shelf = {"44126": [1], "3068b": [1]}
    assert skin.fit_skin([1, 1], [(0, 0.5), (4, 4), (6, 4)], shelf)[0][-1][0][0] == "44126"
    with pytest.raises(ValueError, match="No stocked skin"):
        skin.fit_skin([1, 1], [(0, 0.5), (4, 4), (6, 4)], shelf, {("44126", 1): 1})


@pytest.mark.parametrize(
    "colors,stations",
    [
        ([1], [(1, 1), (2, 1)]),
        ([1], [(0, 0.5), (2, 2), (2, 2)]),
        ([1], [(0, 0.5), (49, 2)]),
        ([1] * 25, [(0, 1), (5, 2)]),
        ([True], [(0, 1), (3, 1)]),
        ([1], [(0, 1), (1, 32)]),
        ([1], [(0, 0), (3, 1)]),
        ([1], [(0, 1), (3, float("nan"))]),
    ],
)
def test_skin_rejects_bad_or_unreachable_profiles(colors, stations):
    from pip_premium.candidate.skin import fit_skin

    with pytest.raises(ValueError):
        fit_skin(colors, stations, {"3070b": [1], "54200": [1]})


def test_optional_contour_repairs_only_between_matching_seated_parts():
    from pip_premium.candidate import sculpt, skin
    from pip_premium.candidate.solid import Solid

    body = Solid(None)
    body.box(0, 0, 0, 6, 4, 2, 1)
    body.part(61678, 1, 0, 2, 15)
    body.part(61678, 4, 0, 2, 1)
    body.part(61678, 3, 0, 2, 1, 180)
    body.part(50950, 3, 0, 2, 1)
    (gap,) = skin._pairs(body.features)
    assert gap == (0, 2, 0, 4, 2, 4)
    assert skin._channel(body, *gap) == [1, 1]
    body.box(2, 2, 1, 1, 1, 1, 4)
    assert skin._channel(body, *gap) is None
    body.box(2, 2, 1, 1, 1, 1, 1)
    body.box(2, 2, 2, 1, 1, 1, None)
    assert skin._channel(body, *gap) is None
    body.box(2, 2, 2, 1, 1, 1, 1)
    body.covered.add((2, 2, 1))
    assert skin._channel(body, *gap) is None
    code = "def design(f):\n    f.part(61678,1,0,2,1)"
    option = dict(sculpt.finish_variants(code, "Remove a sunken channel"))["contour"]
    assert "f.continuous_curves = True" in option
    assert "continuous_curves" in sculpt.surface_finish(code)
    assert not sculpt._close_channels(option)
    assert not sculpt._close_channels("def design(f):\n    f.part(54200,0,0,2,1)")
    assert "contour" not in dict(sculpt.finish_variants(code, "Replace the headlights"))


@pytest.mark.parametrize("axis", ["x", "z"])
def test_striped_skin_has_two_mirrored_banks_with_every_socket_supported(real_studio, axis):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    w, d = (8, 10) if axis == "z" else (10, 8)
    code = f"""def design(f):
    f.box(-2,1,0,{w},{d},3,1)
    f.skin(-2,1,3,[1,1,15,1,1,15,1,1],[(0,0.5),(3,3),(7,3),(10,0.5)],axis='{axis}')
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "skin")
    pieces = task.parts
    stations = {}
    graph = contacts(pieces, real_studio.profiles, stations)
    bows = [i for i, p in enumerate(pieces) if p.name == "61678.dat"]
    assert len(bows) == 16
    cross, along = (0, 2) if axis == "z" else (2, 0)
    assert sorted(pieces[i].xyz[cross] for i in bows if pieces[i].color == 15) == (
        [10, 10, 70, 70] if axis == "z" else [70, 70, 130, 130]
    )
    assert {pieces[i].rotation[along, 2] for i in bows} == {-1, 1}
    for i in bows:
        p = pieces[i]
        expected = {
            tuple(p.xyz + p.rotation @ port.point)
            for port in real_studio.profiles.get(p.name).ports
            if port.kind == "socket"
        }
        actual = set().union(*(stations[tuple(sorted((i, j)))] for j in graph[i]))
        assert len(expected) == 4 and expected == actual
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    "pid,w,d,a", [(88930, 4, 2, 0), (42022, 6, 1, 90), (44126, 2, 6, 180), (28192, 2, 1, 270)]
)
def test_long_bows_and_slopes_use_measured_origins(real_studio, pid, w, d, a):
    from pip_premium.candidate import replay, sculpt

    code = f"""def design(f):
    f.box(0,0,0,{w},{d},3,4)
    f.part({pid},0,0,3,4,{a})
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "slope")
    (piece,) = [p for p in task.parts if p.name == f"{pid}.dat"]
    vertices = real_studio.lib.mesh(piece.name)[0].reshape(-1, 3) @ piece.rotation.T + piece.xyz
    assert vertices.min(axis=0)[[0, 2]] == pytest.approx([0, 0])
    assert vertices.max(axis=0) == pytest.approx([w * 20, -24, d * 20])
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_skin_does_not_lose_a_shallow_crest_to_a_single_flat_tile():
    from pip_premium.candidate import skin

    stock = {pid: [1] for pid in ("15068", "85984", "3069b", "3068b", "87079", "4162")}
    choice = skin.fit_skin([1, 1], [(0, 0.5), (4, 2), (8, 0.5)], stock)
    assert [row[0][0] for *_, row in choice] == ["15068", "87079", "15068"]
    assert choice[-1][2]


@pytest.mark.parametrize("axis", ["x", "up"])
@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
def test_fitted_relief_attaches_as_a_complete_panel_in_the_local_frame(real_studio, axis, yaw):
    from pip_premium.candidate import replay, sculpt

    w, d = (6, 10) if yaw % 180 else (10, 6)
    x, z = {0: (1, 0), 90: (0, 1), 180: (1, 5), 270: (5, 1)}[yaw]
    colors, points = (
        ([1, 15], [(0, 0.5), (3, 3), (6, 0.5)])
        if axis == "x"
        else ([1, 1, 15, 1, 1, 15], [(0, 0.5), (2, 3), (4, 0.5)])
    )
    code = f"""def design(f):
    f.box(0,0,0,{w},{d},14,1)
    f.relief({x},{z},2,{yaw},{colors},{points},1,axis='{axis}')
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "relief")
    assert len(task.units) == 2
    assert sum(p.name == "87087.dat" for p in task.parts) == (2 if axis == "x" else 4)
    assert any(p.color == 15 and abs(p.rotation[1, 1]) < 0.01 for p in task.parts)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_relief_rejects_obstructed_panels_and_preserves_its_helper_dependencies(real_studio):
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.box(0,0,0,6,3,9,1)
    f.relief(0,1,2,0,[1,15],[(0,0.5),(3,3),(6,0.5)],1)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match="collision|conflict|intersect"):
        assembly.check_task(real_studio, [], groups, "blocked")
    tools = text("Measured construction tools\nf.plaque mounts\nf.relief side\nf.skin colors\nf.unrelated()")
    packet = sculpt.repair_context([tools], "", "Visual repair: side panel")
    assert set(packet[0]["text"].splitlines()) == {"f.plaque mounts", "f.relief side", "f.skin colors"}
    assert [name for name, _ in sculpt.profiles(code + "    f.skin(0,0,0,[],[])")] == ["closer contour"]


def test_explicit_model_limits_do_not_leak_from_component_goals_or_images():
    from pip_premium.candidate import dimensions

    limits = dimensions.requested(
        [
            {"type": "image", "source": "Maximum width 1 stud"},
            text(
                "The rim must be at most two studs wide. A target height of 20 plates. "
                "The complete model including glass and wheels must fit within eight studs of width. "
                "Maximum depth 12.5 studs. Max height: 17 plates. Max height 6 bricks. "
                "Maximum width 4 studs for each tower. Fit within 2 studs wide excluding handles."
            ),
        ]
    )
    assert limits == {"width": 160, "depth": 250, "height": 136}
    assert (
        dimensions.requested(
            [
                text(
                    "At most 20 physical pieces. The roof must fit within six studs of width. "
                    "At most 2 studs wide windows. Maximum width 3 studs, excluding tires."
                )
            ]
        )
        == {}
    )
    assert dimensions.requested([text("The build must be no more than 24 studs long.")]) == {"depth": 480}


def test_mesh_span_includes_arbitrary_rotation_and_both_extremes():
    import numpy as np
    from pip_premium.candidate import dimensions

    parts = [
        placement("1 1 0 0 0 0.8 0 0.6 0 1 0 -0.6 0 0.8 a.dat"),
        placement("1 1 100 0 0 1 0 0 0 1 0 0 0 1 b.dat"),
    ]
    # The absent back corner of a triangular piece cannot enlarge its footprint.
    lib = SimpleNamespace(mesh=lambda _: (np.array([[-20.0, 0, 0], [0, 8, -20], [0, 0, 0]]),))
    spans = dimensions.spans(lib, parts)
    assert spans["width"] == (116.0, "a.dat", "b.dat")
    dimensions.require(lib, parts, {"width": 116, "height": 8, "depth": 32})
    with pytest.raises(ValueError, match=r"width .*exceeds.*a.dat and b.dat"):
        dimensions.require(lib, parts, {"width": 115.99})
    with pytest.raises(ValueError, match="finite"):
        dimensions.require(lib, [], {"width": 100})


def test_checked_proposals_enforce_overall_span_including_vertical_cladding(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,3,9,1)
    f.relief(0,0,2,0,[1,15],[(0,0.5),(3,3),(6,0.5)],1)
"""
    layout.max_span_ldu = {"width": 120.0, "depth": 60.0}
    with pytest.raises(ValueError, match="Overall depth"):
        build.proposals(real_studio, [], layout, code)
    layout.max_span_ldu["depth"] = 100.0
    assert build.proposals(real_studio, [], layout, code)[0].parts


def test_molded_bow_may_clear_a_seat_only_on_its_raised_side():
    from pip_premium.candidate.skin import fit_skin

    goals = [(0, 0.5), (4, 3)]
    stock = {"61678": [1]}
    assert fit_skin([1], goals, stock, clearance={(0, 2): 1, (0, 3): 2})[0][1] == 0
    with pytest.raises(ValueError, match="No stocked skin"):
        fit_skin([1], goals, stock, clearance={(0, 1): 1})
    descending = [(0, 3), (4, 0.5)]
    assert fit_skin([1], descending, stock, clearance={(0, 0): 2})[0][2]


@pytest.mark.parametrize("axis", ["x", "z"])
def test_skin_spacers_do_not_overwrite_an_existing_seat(real_studio, axis):
    from pip_premium.candidate import replay, sculpt

    w, d = (2, 6) if axis == "z" else (6, 2)
    code = f"""def design(f):
    f.box(0,0,0,{w},{d},3,1)
    f.part(3022,0,0,3,4)
    f.skin(0,0,3,[1,1],[(0,1),(3,4),(6,1)],axis='{axis}')
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "seat")
    (part,) = [p for p in task.parts if p.name == "3022.dat" and p.color == 4]
    assert list(part.xyz) == [20, -32, 20]
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_skin_can_taper_around_a_reserved_edge_but_not_lose_any_stripe():
    from pip_premium.candidate.skin import fit_skin

    stock = {"3068b": [1, 15], "3069b": [1, 15], "3070b": [1, 15], "87079": [1, 15], "2431": [1, 15]}
    edge = {(i, j): 2 for i in (0, 3) for j in range(2, 6)}
    path = fit_skin([1, 15, 15, 1], [(0, 1), (6, 1)], stock, clearance=edge)
    observed = {
        (i, start + j): color
        for start, _, _, row in path
        for _, offset, w, color, shims in row
        for i in range(offset, offset + w)
        for j in range(len(shims))
    }
    assert observed == {
        (i, j): tone for i, tone in enumerate([1, 15, 15, 1]) for j in range(6) if (i, j) not in edge
    }
    for blocked in ({(1, 1): 1}, {(0, j): 1 for j in range(6)}, {(i, 4): 1 for i in range(4)}):
        with pytest.raises(ValueError, match="skin"):
            fit_skin([1, 15, 15, 1], [(0, 1), (6, 1)], stock, clearance=blocked)


def test_specialist_pass_reuses_original_brief_and_reduces_unused_palette():
    from pip_premium.candidate import sculpt

    photo = {"type": "image", "source": "project"}
    content = [
        text("Display case"),
        photo,
        text("""prior vision
Measured construction tools
Restricted inventory exact colors only
f.driver assembly
f.skin finish
f.relief bulge
f.plaque support
f.control steering
f.fan unused
99999 other part
1126 explicit piece"""),
    ]
    code = "f.control(0,0,1);f.part(1126,0,1,2,4)"
    for stage in ("alternative", "contour", "pattern"):
        blocks = sculpt.commission_context(content, code, stage, "change local shape")
        assert blocks[:-1] == content[:-1]
        message = blocks[-1]["text"]
        assert "f.control" in message and "f.relief" in message and "f.plaque" in message
        assert "Restricted inventory" in message and "1126" in message
        assert "prior vision" not in message and "f.fan" not in message
        assert ("99999" in message) == (stage == "pattern")


def test_comparison_checks_original_final_review_issue_and_measured_projection(tmp_path, monkeypatch):
    import numpy as np
    from pip_premium.candidate import review

    session = Meter(None, tmp_path)
    session.sculpt = True
    ref = SimpleNamespace(content=[text("original")], vision="shape", focus=lambda module: [])
    choices = [
        SimpleNamespace(
            parts=[placement(f"1 1 10 {y} 10 1 0 0 0 1 0 0 0 1 3024.dat") for y in (-8, top)], option=3
        )
        for top in (-136, -112)
    ]
    studio = SimpleNamespace(lib=SimpleNamespace(mesh=lambda _: (np.array([[-10, 0, -10], [10, 8, 10]]),)))
    monkeypatch.setattr(review, "sheet", lambda *a, **kw: None)
    monkeypatch.setattr(review, "encode_image", lambda *_: {"type": "image"})

    def ballot(meter, query, *args):
        labels = [b["text"] for b in query["messages"][0]["content"] if b["type"] == "text"]
        assert any("Lower the crown" in label for label in labels)
        assert any("Row 1 measured" in label and "17.00 plates" in label for label in labels)
        assert any("Row 2 measured" in label and "14.00 plates" in label for label in labels)
        assert "Lower the crown" not in query["system"]
        vote = SimpleNamespace(
            type="tool_use", name="select_row", input={"approved": True, "row": 2, "feedback": "lower"}
        )
        return SimpleNamespace(stop_reason="tool_use", content=[vote])

    monkeypatch.setattr(review, "send", ballot)
    assert (
        review.select(session, studio, ref, None, [], choices, 0, correction="Lower the crown") is choices[1]
    )


def test_expensive_errors_are_sanitized_before_feedback_is_shortened(real_studio, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError(
            'Traceback (most recent call last):\n  File "/private/workspace/'
            + "x" * 1100
            + '/prototype.py", line 42\nValueError: bad slope'
        )

    monkeypatch.setattr(systems, "run_guest", fail)
    layout, _ = _wall_assembly("unused")
    with pytest.raises(ValueError, match="bad slope") as caught:
        build.proposals(real_studio, [], layout, "def design(f):\n    f.box(0,0,0,1,1,1,0)")
    assert "xxxx" not in str(caught.value)
    assert "prototype.py" in str(caught.value)


@pytest.mark.parametrize("a,x,z", [(0, 1, 0), (90, 0, 1), (180, 1, 5), (270, 5, 1)])
@pytest.mark.parametrize("kind,n", [("rod", 3), ("rod", 4), ("rail", 3), ("rail", 4)])
def test_clipped_bars_use_measured_grips_and_slide_to_their_seats(real_studio, kind, n, a, x, z):
    from dataclasses import replace

    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    drop = ",drop=4" if kind == "rod" else ""
    code = f"""def design(f):
    f.box(0,0,0,6,6,11,1)
    f.{kind}({x},{z},9,{a},{n},179,0{drop})
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "grip")
    parts = task.parts
    index = next(i for i, p in enumerate(parts) if p.name in ("87994.dat", "30374.dat"))
    rod = parts[index]
    links = contacts(parts, real_studio.profiles)[index]
    seats = [parts[j] for j in links]
    assert sorted(p.name for p in seats) == (["60897.dat"] if kind == "rod" else ["61252.dat"] * 2)
    assert all(len(directions) == 2 for directions in links.values())
    if kind == "rod":
        assert rod.xyz[1] + 20 * n == -8 * (9 - 4)
    # Retain the same length and orientation but miss each clip laterally.
    moved = replace(rod, xyz=rod.xyz + rod.rotation[:, 2])
    assert not contacts([moved, *seats], real_studio.profiles)[0]
    # One end now stops partway through the clip or beyond it.
    offset = 20 * n - 8 * 4.5 if kind == "rod" else 10
    shifted = replace(rod, xyz=rod.xyz + rod.rotation[:, 1] * offset)
    assert len(contacts([shifted, *seats], real_studio.profiles)[0]) == len(links) - 1
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_clipped_bar_guide_rejects_unsupported_grips_and_respects_inventory():
    from pip_premium.candidate import linkage, samples, sculpt

    for angle, n, drop in [(45, 4, 2), (90, 5, 2), (0, 3, 6.5), (0, 3, 0), (0, 4, 1.2), (0, 4, 9)]:
        with pytest.raises(ValueError):
            linkage.clip_bar(None, 0, 0, 2, angle, n, 71, 0, drop)
    stock = {"30374": [179], "60897": [15]}
    assert not list(samples.linkage_tools("ladder railing", stock))
    (vertical,) = samples.linkage_tools("thin needle", stock)
    assert "f.rod(" in vertical and "{4: [179]}" in vertical and "base [15]" in vertical
    stock.pop("60897")
    assert not list(samples.linkage_tools("needle", stock))
    stock["61252"] = [72]
    (horizontal,) = samples.linkage_tools("handrail", stock)
    assert "f.rail(" in horizontal
    stock.pop("30374")
    assert not list(samples.linkage_tools("handrail", stock))
    assert "rod" in sculpt._repair_methods("A slim antenna")
    assert "rail" in sculpt._repair_methods("ladder rungs")


def test_rail_lengths_require_two_clips_each_and_choose_an_exact_available_partition():
    from pip_premium.candidate.linkage import rail_lengths

    stock = {"30374": [179], "87994": [179], "61252": [0]}
    limits = {("30374", 179): 2, ("87994", 179): 4, ("61252", 0): 8}
    assert rail_lengths(12, 179, 0, stock, None) == [4, 4, 4]
    assert rail_lengths(12, 179, 0, stock, limits) == [3, 3, 3, 3]
    assert rail_lengths(10, 179, 0, stock, limits) == [3, 4, 3]
    assert ("30374", 179) in limits and limits["87994", 179] == 4
    for bad in (2, 5, 8.0, 97):
        with pytest.raises(ValueError):
            rail_lengths(bad, 179, 0, stock, None)
    with pytest.raises(ValueError, match="two clips"):
        rail_lengths(10, 179, 4, stock, None)
    with pytest.raises(ValueError, match="two clips"):
        rail_lengths(10, 71, 0, stock, None)
    limits["61252", 0] -= 1
    with pytest.raises(ValueError, match="two clips"):
        rail_lengths(12, 179, 0, stock, limits)


@pytest.mark.parametrize("axis,width,length", [("x", 8, 14), ("z", 6, 12)])
def test_long_rails_replay_each_physical_bar_between_its_own_clips(real_studio, axis, width, length):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    w, d = (length, width) if axis == "x" else (width, length)
    code = f"""def design(f):
    f.box(0,0,0,{w},{d},3,71)
    f.barrel(0,0,3,{width},{length},0,bands=[(4,297)],axis='{axis}')
"""
    alternative = dict(sculpt.profiles(code))["side rails"]
    assert dict(sculpt.finish_variants(code, "Add fine piping"))["side rails"] == alternative
    assert "side rails" not in dict(sculpt.profiles(code.replace("bands=[(4,297)],", "")))

    def assemble(program):
        return sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(program, 3)))

    assert not any(p.name == "61252.dat" for p in expand(assemble(code)))
    groups = assemble(alternative)
    explicit = assemble(code.replace("bands=", "rail=297,bands="))
    assert poses(expand(groups)) == poses(expand(explicit))
    task = assembly.check_task(real_studio, [], groups, "Tank")
    parts = task.parts
    links = contacts(parts, real_studio.profiles)
    rods = [i for i, p in enumerate(parts) if p.name in {"30374.dat", "87994.dat"}]
    assert len(rods) == (6 if length == 14 else 4)
    clips = {i for i, p in enumerate(parts) if p.name == "61252.dat"}
    for i in rods:
        assert parts[i].color == 297 and len(links[i]) == 2
        assert set(links[i]) <= clips
        clips.difference_update(links[i])
    assert not clips
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) > 0


def test_long_rail_rejects_an_obstructed_route_or_a_missing_clip_seat(real_studio):
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.box(0,0,0,12,2,4,1)
    f.rail(0,0,2,0,12,179,0)
"""
    blocked = code + "    f.box(6,-1,0,1,1,4,1)\n"
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(blocked, 3)))
    with pytest.raises(ValueError, match="plastic conflicts"):
        assembly.check_task(real_studio, [], groups, "Obstructed")
    missing = code + "    f.box(4,0,2,1,1,1,None)\n"
    with pytest.raises(ValueError, match="explicit cut"):
        systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(missing, 3))


def test_interior_bar_cannot_be_slid_in_after_both_neighbors(real_studio):
    from pip_premium.assembly import modules
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,12,2,4,1)
    f.rail(0,0,2,0,12,179,0)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "Continuous rail")
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) > 0
    bars = sorted((p for p in task.parts if p.name == "30374.dat"), key=lambda p: p.xyz[0])
    assert len(bars) == 3
    prefix = [p for p in task.parts if p is not bars[1]]
    with pytest.raises(ValueError, match="cannot slide"):
        modules._mount(real_studio.profiles, [*prefix, bars[1]], len(prefix))


def test_clipped_bar_cannot_overlap_a_wall(real_studio):
    from pip_premium.candidate import sculpt

    code = """def design(f):
    f.box(0,0,0,6,6,11,1)
    f.rod(2,1,8,0,3,179,0,drop=5)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match="plastic conflicts"):
        assembly.check_task(real_studio, [], groups, "rod")


def test_named_sculpture_repeats_nested_children_upright_and_flat(real_studio):
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,12,12,1,0)
    f.box(0,0,1,12,12,12,72)
    f.box(1,1,1,10,10,12,None)
    f.box(0,0,13,12,12,2,72)
    body=f.unit("housing",4,2,0)
    body.box(0,0,1,4,2,3,1)
    lens=body.unit("lens",2,2,72)
    lens.part(15068,0,0,1,4)
    for x in (0,2):
        body.mount(lens,x,0,4)
    for x,z,a in ((4,0,0),(0,4,90),(4,11,180),(11,4,270)):
        f.mount(body,x,z,5,a,wall=72)
    for x,z,a in ((4,0,0),(0,4,90),(4,10,180),(10,4,270)):
        f.mount(body,x,z,15,a)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    assert set(groups) == {"main.ldr", "housing.ldr", "lens.ldr"}
    assert sum(p.name == "housing.ldr" for p in groups["main.ldr"]) == 8
    assert sum(p.name == "lens.ldr" for p in groups["housing.ldr"]) == 2
    task = assembly.check_task(real_studio, [], groups, "stack")
    src, guide = assembly.final(real_studio, [task])
    assert sum(p.name == "15068.dat" for p in task.parts) == 16
    assert guide.count("0 !BRICKBUILDER COPY ") == 24
    assert "0 !BRICKBUILDER COPY 8 8" in guide and "0 !BRICKBUILDER COPY 16 16" in guide
    assert "0 !BRICKBUILDER ORIENTATION" in guide
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    ("x", "error"), [(0, "Duplicate"), (7, "disconnected|attach|joint|connect")]
)
def test_unit_rechecks_every_placement(real_studio, x, error):
    from pip_premium.candidate import sculpt

    code = f"""def design(f):
    f.box(0,0,0,5,2,2,72)
    cap=f.unit("cap",2,2,0)
    cap.box(0,0,1,2,2,1,4)
    f.mount(cap,0,0,2)
    f.mount(cap,{x},0,2)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match=error):
        assembly.check_task(real_studio, [], groups, "caps")


def test_parameterized_units_swap_handed_parts_and_keep_two_wall_anchor_rows(real_studio):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,12,12,2,0)
    f.box(0,0,2,12,12,14,72)
    f.box(1,1,2,10,10,14,None)
    def panel(hand, color):
        p=f.unit('panel',2,4,0)
        p.part(43722 if hand==1 else 43723,0,0,1,color)
        p.part('3069b',0,3,1,15)
        return p
    left=panel(-1,1)
    right=panel(1,4)
    for x,z,a in [(4,0,0),(0,4,90),(4,11,180),(11,4,270)]:
        f.mount(left,x,z,3,a,wall=72)
        f.mount(right,x+2*(a%180==0),z+2*(a%180!=0),3,a,wall=72)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    assert set(groups) == {"main.ldr", "panel.ldr", "panel-2.ldr"}
    task = assembly.check_task(real_studio, [], groups, "blades")
    src, guide = assembly.final(real_studio, [task])
    links = contacts(task.parts, real_studio.profiles)
    anchors = {i for i, p in enumerate(task.parts) if p.name == "87087.dat"}
    feet = {
        j for k in anchors for j in links[k] if task.parts[j].name == "3020.dat" and task.parts[j].color == 0
    }
    assert len(anchors) == 32 and len(feet) == 8
    assert all(len(set(links[i]) & anchors) == 4 for i in feet)
    for pid, color in (("43722.dat", 4), ("43723.dat", 1)):
        assert sum(p.name == pid and p.color == color for p in task.parts) == 4
    assert guide.count("0 !BRICKBUILDER COPY 4 4") == 2
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(("style", "dx", "dz"), [("open", -1, 0), ("banded", 0, 1), ("banded", 1, 0)])
def test_ribbed_cylinders_hold_across_offset_steps_and_replay(real_studio, style, dx, dz):
    from pip_premium.candidate import replay

    code = f"""def design(f):
    f.ribbed = '{style}'
    f.box(0,0,0,8,8,1,0)
    for i in range(3):
        x,z,h=2+{dx}*i,2+{dz}*i,1+3*i
        f.oval(x,z,h,4,4,3,70)
        f.oval(x,z,h,4,4,1,297)
"""
    layout = plan.Plan(
        rules="fixture",
        modules=[plan.Task(name="stack", brief="curve", checks=["offset"], box=(0, 0, 8, 8, 0, 11))],
    )
    task = build.proposals(real_studio, [], layout, code)[0]
    assert sum(p.name == "65138.dat" and p.color == 70 for p in task.parts) == 3
    assert sum(p.name == "35480.dat" and p.color == 297 for p in task.parts) == (12 if style == "banded" else 0)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("cap,height,a,tile", [(1, 18, 90, "98138"), (2, 21, 270, "14769")])
def test_side_caps_fit_a_rotated_flange_and_replay(real_studio, cap, height, a, tile):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,8,8,2,0)
    f.piston(2,2,2,{height},70,71,297,{a},cap={cap})
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    support = task.groups["bearing-1.ldr"]
    assert sum(p.name == "87087.dat" for p in support) == cap * 4
    assert sum(p.name == tile + ".dat" for p in support) == 4
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    with pytest.raises(ValueError, match="cap=1"):
        build.proposals(real_studio, [], layout, code.replace(f",{height},70", f",{height - 3},70"))


def test_piston_choices_require_stock_and_a_matching_critique():
    from pip_premium.candidate import samples, sculpt

    ids = ("87087", "87081", "3941", "4032a", "3062b", "3003", "14769", "98138")
    stock = dict.fromkeys(ids, (72,))
    assert "cap=2" in samples.piston_caps("piston", stock)
    assert not samples.piston_caps("glass", stock)
    stock["14769"] = [1]
    assert "cap=1" in samples.piston_caps("piston", stock)
    assert "cap=2" not in samples.piston_caps("piston", stock)
    del stock["87087"]
    assert not samples.piston_caps("piston", stock)
    code = "def design(f):\n    f.piston(0,0,0,21,70)"
    assert "f.piston_cap = 1" in dict(sculpt.profiles(code))["side caps"]
    assert "f.piston_cap = 2" in dict(sculpt.finish_variants(code, "shaft detail"))["bearing"]
    assert not list(sculpt.finish_variants(code, "roof detail"))


_POSTS = """def design(f):
    u=f.unit("post",2,2,0)
    u.part(3003,0,0,1,1)
    f.box(0,0,0,10,4,3,72)
    for x,a in [(1,0),(7,90)]:
        f.mount(u,x,1,3,a)
"""


def test_collect_matching_trim_on_rotated_children_before_installing(real_studio):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = _POSTS + "        f.part(18674,x,1,7,71,a)"
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match="3 disconnected"):
        assembly.check_task(real_studio, [], groups, "posts")
    task = build.proposals(real_studio, [], layout, code)[0]
    assert len(task.groups["post.ldr"]) == 3
    assert poses(expand(groups)) == poses(task.parts)
    source, guide = assembly.final(real_studio, [task])
    assert "0 !BRICKBUILDER COPY 2 2" in guide
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize(
    "extra",
    [
        "        f.part(18674,x,1,7,71 if x==1 else 72,a)",  # Different colors
        "    f.part(18674,1,1,7,71)",  # One copy only
        "    f.part(3460,1,1,7,71)",  # Shared across both posts
        "    f.part(18674,1,1,8,71)",  # Floating
    ],
)
def test_trim_requires_one_owner_and_identical_local_placements(real_studio, extra):
    from pip_premium.candidate import repeats, sculpt

    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(_POSTS + extra, 3)))
    assert repeats.collect_trim(real_studio, groups) is None


def test_trim_cannot_rest_on_tiled_posts(real_studio):
    from pip_premium.candidate import repeats, sculpt

    code = _POSTS.replace("u.part(3003,0,0,1,1)", "u.box(0,0,1,2,2,3,1)") + "        f.part(18674,x,1,7,71,a)"
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    assert repeats.collect_trim(real_studio, groups) is None


def test_indexed_joint_suggestions_are_measured_again_and_respect_inventory(real_studio, monkeypatch):
    from pip_agent.examples.premium_library import SetShelf
    from pip_premium.candidate import connections, studies

    from scripts.build_premium_connections import measure

    s = real_studio
    monkeypatch.setattr(s, "shelf", SetShelf(None))
    monkeypatch.setattr(s.ws, "references", dict(s.ws.references))
    # Exercise the archive index independently of direct subject matches.
    monkeypatch.setattr(research, "select", lambda *args, **kwargs: ())
    features = [
        {"set": "rig", "feature": "folding joint", "parts": "hinge clip bar"},
        {"set": "rig", "feature": "driven gear", "parts": "gear axle"},
        {"set": "rig", "feature": "wheel", "parts": "tyre rim"},
        {"set": "rig", "feature": "connecting rod", "parts": "pin beam"},
    ]
    refs = studies.Studies(s, features)
    for i, expected in enumerate(("bar-clip", "axle", "rim-tyre", "pin")):
        card, image = next(refs.examples(i))
        assert image["type"] == "image"
        joint = card["pairLDU"]
        assert expected in joint["fit"] and "rows" not in joint
        assert next(refs.examples(i))[0] == card
        assert card["technique"].startswith("Alternative static fit.")
        pair = studies._isolated(joint)
        kinds = {}
        links = studies.contacts(pair, s.profiles, joint_kinds=kinds)
        assert expected in kinds[0, 1]
        assert links == studies.contacts(pair, s.profiles)
        indexed = measure(s, refs.stock, pair, {})
        assert (expected, *sorted(joint["ids"])) in indexed
        pair[0].xyz[0] += 500
        assert not measure(s, refs.stock, pair, {})
    assert not any(connections.alternatives(s, {}, features).values())

    def exhausted(parts):
        raise ValueError("Inventory exhausted")

    monkeypatch.setattr(s, "validate_parts", exhausted)
    assert not list(studies.Studies(s, features).examples(0))


@pytest.mark.parametrize("primitive", ["stud6", "stud6a"])
def test_round_studs_require_opt_in_and_unscaled_outward_geometry(tmp_path, primitive):
    from pip_premium.assembly import Profiles
    from pip_premium.geometry import Library

    (tmp_path / "p").mkdir()
    (tmp_path / "parts").mkdir()
    (tmp_path / "LDConfig.ldr").write_text("0 !COLOUR Red CODE 4 VALUE #FF0000 EDGE #333333")
    (tmp_path / "p" / (primitive + ".dat")).write_text("3 16 0 0 0 0 0 8 0 8 0")
    lines = [
        "0 test",
        f"1 16 0 0 0 0 -1 0 1 0 0 0 0 1 {primitive}.dat",
        f"1 16 20 0 0 2 0 0 0 1 0 0 0 1 {primitive}.dat",
        f"1 16 40 0 0 1 0 0 0 1 0 0.2 0 1 {primitive}.dat",
        "0 BFC INVERTNEXT",
        f"1 16 60 0 0 1 0 0 0 1 0 0 0 1 {primitive}.dat",
    ]
    (tmp_path / "parts/test.dat").write_text("\n".join(lines))
    library = Library(tmp_path)
    control, active = Profiles(library), Profiles(library)
    assert not active.get("test.dat").ports
    active.enable_round_studs()
    measured = active.get("test.dat")
    active.enable_round_studs()
    assert active.get("test.dat") is measured
    assert [(p.kind, tuple(p.point), tuple(p.axis)) for p in measured.ports] == [
        ("stud", (0, 0, 0), (1, 0, 0))
    ]
    assert not control.get("test.dat").ports


@pytest.mark.parametrize(
    "pid,count,height",
    [
        ("17485", 4, 0),
        ("3940b", 4, 0),
        ("24947", 4, 0),
        ("2654a", 4, 0),
        ("30361a", 4, -10),
        ("49309", 4, 0),
        ("18909", 2, 0),
        ("38317", 2, 0),
        ("2655", 4, 0),
    ],
)
def test_round_open_studs_engage_only_at_the_measured_plane(real_studio, pid, count, height):
    import numpy as np
    from pip_premium.assembly import Profiles, inspect
    from pip_premium.assembly.fit import contacts
    from pip_premium.geometry import Piece

    name = pid + ".dat"
    control = Profiles(real_studio.lib)
    assert not any(p.kind == "stud" for p in control.get(name).ports)
    profiles = real_studio.profiles
    studs = [p for p in profiles.get(name).ports if p.kind == "stud"]
    expected = {(x, height, z) for x in (-10, 10) for z in ((-10, 10) if count == 4 else (-10,))}
    assert {tuple(p.point) for p in studs} == expected
    root = Piece(name, 0, np.zeros(3), np.eye(3))
    for point in expected:
        tile = Piece("3024.dat", 4, np.array(point, dtype=float) - [0, 8, 0], np.eye(3))
        sites = {}
        contacts([root, tile], profiles, sites)
        assert sites == {(0, 1): {point}}
        assert inspect(profiles, [root, tile], dual=True).instructions.count("0 STEP") == 2
        tile.xyz[1] -= 2
        assert not inspect(profiles, [root, tile], dual=True).instructions
        tile.xyz[1] += 8
        collision = inspect(profiles, [root, tile], dual=True)
        assert not collision.instructions and collision.report["collisions"]


@pytest.mark.parametrize(
    "style,pid,height",
    [("cup", "24947", 6), ("flare", "49309", 9), ("point", "3942c", 7), ("dome", "30367c", 4)],
)
def test_tipped_shapes_build_upright_and_on_two_studs_in_all_directions(real_studio, style, pid, height):
    from pip_premium.candidate import replay, sculpt

    program = f"""def design(f):
    f.box(0,0,0,6,6,10,72)
    f.tip(2,2,10,'{style}',0,297,0)
    for x,z,a in [(2,0,0),(0,2,90),(2,5,180),(5,2,270)]:
        f.tip(x,z,4,'{style}',0,297,0,a)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(program, 3)))
    task = assembly.check_task(real_studio, [], groups, "Tips")
    assert sum(p.name == pid + ".dat" for p in task.parts) == 5
    assert sum(p.name == "87087.dat" for p in task.parts) == 8
    assert min(p.xyz[1] for p in task.parts) == -8 * (10 + height)
    assert pid + ".dat" in real_studio.fittings
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_tapered_end_is_only_a_physical_proposal_for_a_compatible_upright_stack(real_studio, monkeypatch):
    from pip_premium.candidate import replay, sculpt

    code = """def design(f):
    f.box(0,0,0,12,4,3,72)
    f.drum(0,0,3,[(2,3,0),(4,3,4)])
    f.drum(4,0,3,[(2,5,0),(2,1,71),(4,3,4)])
    f.drum(8,0,3,[(4,3,0),(2,3,4)])
"""
    option = dict(sculpt.finish_variants(code, "smooth the flared chimney cap"))["tapered tips"]
    assert "tapered tips" not in dict(sculpt.finish_variants(code, "seat the landing gear"))

    def build_stack(program):
        groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(program, 3)))
        return assembly.check_task(real_studio, [], groups, "Flared caps")

    result = build_stack(option)
    assert {p.name for p in result.parts} >= {"49309.dat", "24947.dat", "87081.dat"}
    assert {tuple(p.xyz) for p in result.parts if p.name == "14769.dat" and p.color == 4} == {
        (40, -72, 40),
        (120, -96, 40),
    }
    src, guide = assembly.final(real_studio, [result])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")
    validate = real_studio.validate_parts

    def limited(parts):
        validate(parts)
        if sum(p.name == "14769.dat" and p.color == 4 for p in parts) > 1:
            raise ValueError("Only one red tile available")

    monkeypatch.setattr(real_studio, "validate_parts", limited)
    with pytest.raises(ValueError, match="Only one red tile"):
        build_stack(option)
    assert sum(p.name == "87081.dat" for p in build_stack(code).parts) == 3


def test_tip_choices_intersect_body_stock_and_keep_trim_independent():
    from pip_premium.candidate import samples, sculpt

    stock = {"18674": [1], "49309": [0], "4032a": [71], "14769": [0]}
    assert not samples.tip_tool(stock)
    stock["18674"].append(0)
    note = samples.tip_tool(stock)
    assert "flare 9 plates [[0], [71], [0]]" in note
    assert "cup 6 plates" not in note
    assert "270" not in note
    stock["87087"] = [71]
    assert "270" in samples.tip_tool(stock)
    assert "tip" in sculpt._repair_methods("taper the chimney")


@pytest.mark.parametrize(
    "support",
    ["f.ring(0,0,9,4,0)", "f.part('3024',2,2,9,4)", "f.box(1,1,9,2,2,1,4)", "f.drum(1,1,9,[(2,1,0)])"],
)
def test_tapered_tip_keeps_the_full_cap_under_a_load(real_studio, support):
    from pip_premium.candidate import sculpt

    program = f"""def design(f):
    f.box(0,0,0,4,4,3,0)
    f.drum(0,0,3,[(2,1,297),(2,2,0),(4,3,0)])
    {support}
"""
    modified = dict(sculpt.finish_variants(program, "stepped funnel cap"))["tapered tips"]

    def render_parts(code):
        return expand(sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3))))

    original = render_parts(program)
    assert any(p.name == "87081.dat" for p in original)
    assert poses(original) == poses(render_parts(modified))


def test_marked_faces_are_stocked_and_rebuild_as_one_repeat_with_two_mounts(real_studio):
    from pip_premium.candidate import accents, replay

    layout, _ = _wall_assembly("unused")
    code = "def design(f):\n    f.box(-1,0,0,8,8,3,71)\n    f.box(-1,0,3,8,8,18,1)"
    target = build.proposals(real_studio, [], layout, code, organize=False)[0]
    stock = json.loads(real_studio.ws.read("refs/stock.json"))
    lib = real_studio.lib
    sites = accents.sites(lib, target.parts, stock)
    assert {(s.x, s.z, s.a) for s in sites if s.rows == 4} == {
        (-1, 0, 0), (-1, 0, 90), (-1, 7, 180), (6, 0, 270)
    }
    assert not accents.sites(lib, target.parts, stock | {"87087": []})
    diagram = accents.diagram(lib, target.parts, sites)
    assert diagram.size == (870, 870)
    for left in (0, 435):
        for top in (0, 435):
            view = diagram.crop((left, top, left + 435, top + 435))
            assert (238, 71, 112) in view.getdata()
    motif = {
        "sites": [i for i, s in enumerate(sites) if s.rows == 4 and s.a in (0, 180)],
        "field": 1,
        "paint": [[0, 0, 8, 1, 71]],
        "parts": [["18674", 3, 1, 71, 0, 1], ["2412b", 0, 1, 71, 0]],
    }
    edited = accents.compose(code, sites, [1, 71], stock, json.dumps([motif]))
    task = build.proposals(real_studio, [], layout, edited, organize=False, compare=target)[0]
    assert sum(p.name == "panel-1.ldr" for p in task.groups["main.ldr"]) == 2
    assert sum(p.name == "87087.dat" for p in task.parts) == 8
    assert sum(p.name == "98138.dat" and p.color == 1 for p in task.parts) == 2
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    assert poses(expand(sections(guide))) == poses(task.parts)


@pytest.mark.parametrize("x,z,angle,h", [(2, -1, 0, 0), (-1, 2, 90, 3), (2, 5, 180, 3), (5, 2, 270, 0)])
def test_step_brace_seats_a_side_vent_without_moving_it(real_studio, x, z, angle, h):
    from pip_premium.candidate import replay, sculpt, strength

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,5,5,9,1)
    f.trim({x},{z},{h},{angle},'vent',71,72,0)
"""
    loose = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    with pytest.raises(ValueError, match="disconnected"):
        assembly.check_task(real_studio, [], loose, "Wall")
    assert len(strength.ledges(real_studio, loose)) == 1
    trial = build.proposals(real_studio, [], layout, code, organize=False, compare=SimpleNamespace(parts=[]))[0]
    anchors = {"87087.dat", "2412b.dat", "3022.dat"}

    def trim(parts):
        return poses([p for p in parts if p.name in anchors and p.color != 1])

    assert trim(trial.parts) == trim(expand(loose))
    assert sum(p.name == "87087.dat" for p in trial.parts) == 2
    strength.require_braces(real_studio, trial.parts)
    source, guide = assembly.final(real_studio, [trial])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_step_brace_respects_existing_bonds_explicit_voids_and_floor():
    from pip_premium.candidate.laminate import brace_edges

    a, b, c, d = ((i, 0, 3) for i in range(4))
    cells = {a: 71, b: 71, c: 0, d: 1}
    one, two = (2, 1, 3), (3, 1, 3)
    packed = brace_edges(cells, {one}, {a: b, b: a}, [(1, [(a, (0, 1, 3)), (c, one), (d, two)])])
    assert cells == {a: 71, b: 71, c: 0, d: 1, two: 1}
    assert packed == {a: b, b: a, d: two, two: d}
    for edge in [one, two, (2, 0, 2)]:
        with pytest.raises(ValueError, match="No clear ledge"):
            brace_edges(cells.copy(), {one}, packed, [(1, [(c, edge)])])


def test_no_step_brace_into_a_reserved_opening(real_studio):
    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,5,5,9,1)
    f.box(0,-1,0,5,1,9,None)
    f.trim(2,-1,3,0,'vent',71,72,0)
"""
    with pytest.raises(ValueError, match="disconnected"):
        build.proposals(real_studio, [], layout, code, organize=False, compare=SimpleNamespace(parts=[]))


def test_two_step_braces_need_separate_columns():
    from pip_premium.candidate.laminate import brace_edges

    a, b, c = (0, 0, 3), (0, 0, 6), (1, 0, 3)
    p, q, r = (0, 1, 3), (0, 1, 6), (1, 1, 3)
    cells = {a: 1, b: 1, c: 1}
    with pytest.raises(ValueError, match="No clear ledge"):
        brace_edges(cells.copy(), set(), None, [(2, [(a, p), (b, q)])])
    result = brace_edges(cells.copy(), set(), None, [(2, [(a, p), (b, q), (c, r)])])
    assert result == {a: p, p: a, c: r, r: c}


@pytest.mark.parametrize("angles,long_bows", [([45, 90, 90, 90, 45, 0], 5), ([45, 90, 90, 45, 0], 3)])
def test_graduated_link_covers_match_the_turn_and_preserve_every_pin(real_studio, angles, long_bows):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(-3,-2,0,9,7,2,72)
    f.box(0,0,2,3,3,41,72)
    f.links(0,0,43,0,{angles},72,297,taper=70)
"""
    assert "graduated links" not in dict(sculpt.finish_variants(code, "Smooth the base"))
    variant = dict(sculpt.finish_variants(code, "Hide the hinge between segments"))["graduated links"]
    assert "graduated links" not in dict(sculpt.finish_variants(variant, "Hide the hinge"))
    before, after = (build.proposals(real_studio, [], layout, program)[0] for program in (code, variant))
    pins = poses([p for p in after.parts if p.name == "87994.dat"])
    assert len(pins) == len(angles)
    assert pins == poses([p for p in before.parts if p.name == "87994.dat"])
    assert sum(p.name == "50950.dat" for p in after.parts) == long_bows
    source, guide = assembly.final(real_studio, [after])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("a", [0, 90, 180, 270])
def test_splayed_tips_use_both_grips_and_corresponding_real_socket_edges(real_studio, a):
    from collections import Counter

    import numpy as np
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    arrays = []
    for hand in (1, -1):
        w, d = (3, 4) if a % 180 else (4, 3)
        x, z = ((0, 6) if a % 180 else (6, 0)) if hand < 0 else (0, 0)
        code = f"""def design(f):
    f.box(-1,-1,0,{5 if a % 180 else 12},{12 if a % 180 else 5},2,72)
    f.box({x},{z},2,{w},{d},32,70)
    f.fan(0,0,34,{a},[6,8,6],{hand},308,70,484,2,spread=True)
"""
        task = build.proposals(real_studio, [], layout, code)[0]
        parts = task.parts
        anchors = {i for i, p in enumerate(parts) if p.name == "87087.dat"}
        assert len(anchors) == 8
        joints = contacts(parts, real_studio.profiles)
        blades = [parts[i] for i, joint in enumerate(joints) if len(anchors.intersection(joint)) == 2]
        assert sorted(abs(b.rotation[1, 0]) for b in blades if abs(b.rotation[1, 1]) < 0.001) == pytest.approx(
            [0.0, 0.6, 0.8, 0.8]
        )
        wedge = "78444.dat" if hand == 1 else "78443.dat"
        assert sum(p.name == wedge for p in parts) == 4
        points = Counter()
        for part in parts:
            if abs(part.rotation[1, 1]) > 0.001:
                continue
            assert np.linalg.det(part.rotation) == pytest.approx(1)
            center = part.xyz.copy()
            if hand < 0:
                axis = 2 if a % 180 else 0
                center[axis] = 200 - center[axis]
            points[part.name.replace(wedge, "tip"), tuple(center.round(5))] += 1
        arrays.append(points)
        src, guide = assembly.final(real_studio, [task])
        assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")
    assert arrays[0] == arrays[1]


def test_splayed_tips_are_eligible_once_without_overwriting_explicit_choices():
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.solid import Solid

    code = "def design(f):\n    f.fan(0,0,35,0,[6,8,6],1,70,19)"
    options = dict(sculpt.profiles(code))
    assert list(options) == ["fan elevation", "splayed tips"]
    assert not list(sculpt.finish_variants(code, "Finish the wheels"))
    assert not list(sculpt.finish_variants(options["splayed tips"], "Splay the wingtips"))
    assert "splayed tips" in dict(sculpt.finish_variants(options["fan elevation"], "Separate the fins"))
    for choice in ("True", "False"):
        fixed = code[:-1] + f",spread={choice})"
        assert not list(sculpt.profiles(fixed))
        assert not list(sculpt.finish_variants(fixed, "Improve the feathers"))
    with pytest.raises(ValueError, match="at least three"):
        Solid(None).fan(0, 0, 12, 0, [8, 6], 1, 15, 19, spread=True)


@pytest.mark.parametrize("a,glint", [(0, None), (90, 15), (180, 14), (270, None)])
def test_colored_pupils_and_nested_highlights_replay_at_correct_depth(real_studio, a, glint):
    from pip_premium.candidate import replay, sculpt

    layout, _ = _wall_assembly("unused")
    x, z = {0: (3, 0), 90: (0, 3), 180: (3, 7), 270: (7, 3)}[a]
    code = f"""def design(f):
    f.box(0,0,0,8,8,14,19)
    f.optic({x},{z},5,{a},4,297,46,0)
"""
    assert "recessed eyes" not in dict(sculpt.finish_variants(code, "Rework the wing"))
    measured = dict(sculpt.finish_variants(code, "Give the eyes depth"))["recessed eyes"]
    assert not list(sculpt.finish_variants(measured, "Eyes"))
    explicit = code.rstrip()[:-1] + f",pupil=0,glint={glint})"
    assert not list(sculpt.finish_variants(explicit, "Pupil"))
    task = build.proposals(real_studio, [], layout, explicit)[0]
    if glint is None:
        assert poses(build.proposals(real_studio, [], layout, measured)[0].parts) == poses(task.parts)
    lots = {(p.name, p.color) for p in task.parts}
    assert {("18674.dat", 297), ("43898.dat", 46), ("98138.dat", glint or 0)} <= lots
    assert (("4740.dat", 0) in lots) == (glint is not None)
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_optic_pupil_uses_stocked_colors_and_never_replaces_a_print():
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.solid import Solid

    stock = {
        "87087": [0], "4032a": [0, 297], "68325": [297], "67095": [46],
        "43898": [46], "18674": [297], "98138": [0, 15], "4740": [0],
    }
    assert "glint=COLOR" in sculpt._optics(stock)
    assert "glint=COLOR" not in sculpt._optics(dict(stock, **{"4740": [4]}))
    for part in ("43898", "18674", "98138"):
        assert "pupil=COLOR" not in sculpt._optics(dict(stock, **{part: []}))
    solid = Solid(None)
    with pytest.raises(ValueError, match="diameter 4"):
        solid.optic(2, 0, 4, 0, 2, 0, 15, pupil=0)
    with pytest.raises(ValueError, match="requires a pupil"):
        solid.optic(2, 0, 4, 0, 4, 0, 15, glint=15)
    with pytest.raises(ValueError, match="unprinted"):
        solid.optic(2, 0, 4, 0, 4, 0, 15, mark="clock", pupil=0)


@pytest.mark.parametrize("angle,edge", [(0, (3, 2)), (90, (2, 3)), (180, (3, 4)), (270, (4, 3))])
def test_curved_grips_and_plant_studs_hold_every_part_in_each_direction(real_studio, angle, edge):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,16,6,2,70)
    f.box(2,2,2,3,3,9,70)
    f.claw({edge[0]},{edge[1]},11,{angle},297,0)
    f.sprig(11,3,2,{angle},70,2,10,(4,14))
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    neighbors = contacts(task.parts, real_studio.profiles)

    def attached(name):
        idx = next(i for i, p in enumerate(task.parts) if p.name == name)
        return {task.parts[j].name for j in neighbors[idx]}

    assert {"3062b.dat", "6255.dat", "4728.dat"} <= attached("2423.dat")
    assert "98138.dat" in attached("4728.dat")
    assert "50950.dat" in attached("15070.dat")
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


@pytest.mark.parametrize("pid,height", [(49668, 1), (2417, 1), (30176, 3), (4727, 3), (3565, 1)])
def test_overhanging_details_keep_the_socket_plane(real_studio, pid, height):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = f"""def design(f):
    f.box(0,0,0,6,6,2,72)
    f.box(2,2,2,2,2,9,70)
    f.part({pid},2,2,11,2)
    f.part(98138,2,2,{11+height},15)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    part = next(p for p in task.parts if p.name == f"{pid}.dat")
    assert part.xyz.tolist() == pytest.approx([50, -8 * (11 + height), 50])
    src, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, src, guide) == guide.count("0 STEP")


def test_above_socket_and_behind_tip_must_clear_the_molded_plastic(real_studio):
    from pip_premium.candidate.solid import Solid

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,6,6,2,72)
    f.box(2,2,2,2,2,9,70)
    f.part(6255,2,2,11,2)
    f.part(98138,2,2,13,15)
"""
    with pytest.raises(ValueError, match="plastic conflicts"):
        build.proposals(real_studio, [], layout, code)
    with pytest.raises(ValueError, match="quarter turn"):
        Solid(None).claw(2, 0, 4, 40, 4, 0)
    with pytest.raises(ValueError, match="quarter turn"):
        Solid(None).sprig(2, 0, 4, 30, 70, 2)
    with pytest.raises(ValueError, match="bloom"):
        Solid(None).sprig(2, 0, 4, 0, 70, 2, bloom=4)


def test_sample_showing_foliage_and_a_claw_requires_material_and_relevance(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    layout, _ = _wall_assembly("unused")
    topics = ["garden leaves", "gripping claw", "large eye"]
    refs = Studies(real_studio, [{"feature": k, "parts": ""} for k in topics])
    user = plan.Reference([text("illustrated")], "birds")
    content, examples = sculpt.context(user, refs, layout)
    for call in ("f.sprig(", "f.claw(", "f.optic("):
        assert call in content[-1]["text"] and call in examples[-2]["text"]
    assert "pupil=0" in examples[-2]["text"]
    for pid in ("4728", "15070"):
        refs.stock.pop(pid)
    tools = sculpt.context(user, refs, layout)[0][-1]["text"]
    assert "f.sprig(" in tools and "bloom=" not in tools and "f.claw(" not in tools
    lines = []
    assert not sculpt._natural_parts("radio", refs.stock, lines)
    assert not lines


@pytest.mark.parametrize(
    "pid,colors,points",
    [
        ("32803", [25, 25], [(0, 0.5), (1, 1.6), (2, 2)]),
        ("24201", [14, 25], [(0, 0.5), (1, 1.6), (2, 2)]),
        ("13547", [25, 25], [(0, 0.5), (1, 2), (3, 3), (4, 2)]),
        ("42023", [25, 25], [(0, 0.5), (2, 2.25), (4, 3), (6, 3)]),
        ("11203", [25, 25], [(0, 1), (2, 1)]),
        ("35459", [14, 25], [(0, 1), (3, 1)]),
    ],
)
@pytest.mark.parametrize("axis", ["x", "z"])
def test_inverted_skin_mates_every_measured_stud_and_replays(real_studio, pid, colors, points, axis):
    from pip_premium.assembly.fit import contacts
    from pip_premium.candidate import replay, sculpt

    n = points[-1][0]
    if axis == "x":
        points = [(n - i, drop) for i, drop in reversed(points)]
    dx, dz = (1, 0) if axis == "x" else (0, 1)
    w, d = (6, 2) if dx else (2, 6)
    code = f"""def design(f):
    f.box(0,0,0,{w + n * dx},{d + n * dz},2,72)
    f.box({n * dx},{n * dz},2,{w},{d},10,70)
    f.box(0,0,12,{w + (n - 1) * dx},{d + (n - 1) * dz},2,0)
    f.skin(0,0,12,{colors},{points},axis='{axis}',under=True)
"""
    groups = sections(systems.run_guest(real_studio, build.SOURCE + sculpt.wrap(code, 3)))
    task = assembly.check_task(real_studio, [], groups, "underside")
    stations = {}
    graph = contacts(task.parts, real_studio.profiles, stations)
    indices = [i for i, part in enumerate(task.parts) if part.name == pid + ".dat"]
    assert {task.parts[i].color for i in indices} == set(colors)
    for i in indices:
        p = task.parts[i]
        expected = {
            tuple(p.xyz + p.rotation @ port.point)
            for port in real_studio.profiles.get(p.name).ports
            if port.kind == "stud"
        }
        actual = set().union(*(stations[tuple(sorted((i, j)))] for j in graph[i]))
        assert expected and expected == actual
    source, guide = assembly.final(real_studio, [task])
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")


def test_underside_excludes_upright_parts_and_honors_repeated_lots():
    from pip_premium.candidate.skin import fit_skin

    points = [(0, 0.5), (4, 3), (8, 3), (12, 0.5)]
    stock = {"42023": [25], "61678": [25], "3069b": [25]}
    choices = fit_skin([25, 25], points, stock, {("42023", 25): 4}, under=True)
    assert [(j, reverse) for j, _, reverse, _ in choices] == [(0, False), (6, True)]
    with pytest.raises(ValueError, match="No stocked skin"):
        fit_skin([25, 25], points, stock, {("42023", 25): 3}, under=True)
    with pytest.raises(ValueError, match="No stocked skin"):
        fit_skin([25, 25], points, {"61678": [25], "3069b": [25]}, under=True)


def test_underside_example_needs_clearance_and_deck(real_studio):
    from pip_premium.candidate import samples, sculpt
    from pip_premium.candidate.studies import Studies

    layout, _ = _wall_assembly("unused")
    refs = Studies(real_studio, [{"feature": "curved underside for a keel", "parts": ""}])
    ref = plan.Reference([text("cantilever")], "overhang")
    content, examples = sculpt.context(ref, refs, layout)
    assert "under=True" in content[-1]["text"] and "under=True" in examples[-2]["text"]
    code = next(sample.program for sample in samples.SAMPLES if "under=True" in sample.call)
    for level, message in ((8, "Paint the deck"), (6, "plates free")):
        with pytest.raises(ValueError, match=message):
            build.proposals(real_studio, [], layout, code + f"\n    f.box(0,2,{level},1,1,1,None)\n")
    with pytest.raises(ValueError, match="under=True"):
        build.proposals(real_studio, [], layout, code.replace("under=True", "under=2"))


def test_grid_redirect_requires_exact_geometry_and_an_unrestricted_stocked_destination(tmp_path):
    from pip_premium.candidate.stock import grid_redirects

    src = tmp_path / "3023.dat"
    stock = {"3023b": [71]}
    ws = SimpleNamespace(references={}, read=lambda _: json.dumps(stock))
    studio = SimpleNamespace(ws=ws, lib=SimpleNamespace(files={"3023.dat": src}))
    code = "f.part(3023,0,0,0,71)"
    header = "0 ~Moved to 3023b\n"
    original = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3023b.dat\n"
    for altered in (
        original.replace("1 16", "1 71"),
        original.replace("16 0", "16 1"),
        original.replace("0 1 3023b", "0 -1 3023b"),
        original.replace("3023b", "3023a"),
        original * 2,
        original + "3 16 0 0 0 0 1 0 0 0 1\n",
    ):
        src.write_text(header + altered)
        assert not grid_redirects(studio, code)
    src.write_text(header + original)
    assert grid_redirects(studio, code) == {"3023": "3023b"}
    assert not grid_redirects(studio, code.replace("3023", "3023a"))
    stock["3023"] = [4]
    assert not grid_redirects(studio, code)
    stock.clear()
    assert not grid_redirects(studio, code)
    stock["3023b"] = [71]
    ws.references["refs/inventory.csv"] = "allowed"
    assert not grid_redirects(studio, code)


def test_grid_redirect_replays_current_ids_and_charges_one_combined_lot(real_studio, monkeypatch):
    from pip_premium.candidate import replay

    layout, _ = _wall_assembly("unused")
    code = """def design(f):
    f.box(0,0,0,4,4,2,0)
    f.part(3023,0,0,2,71)
    f.part('3023b',2,0,2,71)
    f.part('4032',1,2,2,4)
"""
    task = build.proposals(real_studio, [], layout, code)[0]
    source, guide = assembly.final(real_studio, [task])
    assert all(name not in source + guide for name in ("3023.dat", "4032.dat"))
    assert "4032a.dat" in guide
    assert replay.verify(real_studio.profiles, source, guide) == guide.count("0 STEP")
    original = real_studio.validate_parts

    def restricted(parts):
        original(parts)
        if sum(p.name == "3023b.dat" and p.color == 71 for p in parts) > 1:
            raise ValueError("Only one plate left.")

    monkeypatch.setattr(real_studio, "validate_parts", restricted)
    with pytest.raises(ValueError, match="Only one plate"):
        build.proposals(real_studio, [], layout, code)
    with pytest.raises(ValueError, match="unavailable"):
        build.proposals(real_studio, [], layout, code.replace("3023,0,0,2,71", "3023,0,0,2,80"))


def test_measured_scale_cues_use_distinct_functions_and_verified_hardware(real_studio):
    from pip_premium.candidate import samples, stock

    brief = "Yellow curved panels with clear cockpit, side lights, a propeller and a chair"
    names = stock.scale_suggestions(real_studio, brief, samples.scale_queries(brief))
    assert {"6041.dat", "41530.dat"} & names.keys()
    assert sum(title.startswith("Windscreen") for title in names.values()) == 1
    assert any("Seat" in title for title in names.values())
    assert any("Curved" in title for title in names.values())
    assert not any("Tyre" in title for title in names.values())
    for name in names:
        if name in {"6041.dat", "41530.dat"}:
            assert name in real_studio.profiles.wheels.names
        else:
            assert real_studio.profiles.get(name).ports, name
    assert list(stock.scale_suggestions(real_studio, "Use (2417.dat).", ["windscreen"], 1)) == ["2417.dat"]


def test_scale_cues_avoid_irrelevant_tires_and_repeated_part_queries(monkeypatch):
    from pip_premium.candidate import samples, stock

    assert not samples.road_wheels("a mechanical clock with a brass gear and a winding wheel")
    assert not samples.road_wheels("a rolling steam locomotive with driving wheels")
    assert not samples.road_wheels("a propeller shaft through a landing skid")
    assert samples.road_wheels("a two-door coupe")
    assert samples.road_wheels("a small van with a roof rack")
    seen = []

    def choices(studio, terms, limit):
        seen.append(terms)
        return {"3823.dat": "Windscreen"} if terms == "windscreen" else {}

    monkeypatch.setattr(stock, "suggestions", choices)
    assert stock.scale_suggestions(None, "brief", ["windscreen", "windscreen", "lamp"])
    assert seen == ["windscreen", "lamp"]
    assert not stock.scale_suggestions(None, "unusual", [])
    assert seen[-1] == "unusual"


def test_scale_probes_interleave_features_and_preserve_size_and_color_limits(monkeypatch):
    import numpy as np
    from pip_premium.candidate import studies

    parts = {"screen": ["3823", "92583", "62360"], "teeth": ["15070", "49668"], "other": ["3823", "2417"]}
    names = {pid + ".dat": pid for ids in parts.values() for pid in ids}
    mock = SimpleNamespace(
        features=[{"parts": name} for name in parts],
        stock={pid: [15] for pid in names.values()},
        studio=SimpleNamespace(
            lib=SimpleNamespace(titles=names, bounds=lambda name: (np.zeros(3), np.array([40, 24, 20])))
        ),
    )
    monkeypatch.setattr(studies, "suggestions", lambda studio, q, limit: [pid + ".dat" for pid in parts[q]])
    probes = studies.Studies.scale_options(mock, [(1, 1, 3), (2, 1, 3), (3, 2, 2)])
    assert [row[0] for row in probes] == ["3823", "15070", "92583", "49668", "2417", "62360"]
    assert all(row[3:] == ([1], [15]) for row in probes)


def test_blueprint_keeps_measurements_for_features_examples_and_restricted_lots():
    from pip_premium.candidate import sculpt

    source = [text("At most 120 parts."), {"type": "image", "source": "original"}]
    header = "Clear cabin on pylons\nWhole model maximum span 220 LDU.\nMeasured construction tools\n"
    instructions = """f.canopy(...) clear enclosure
f.propeller(...) reserve 5 studs
f.drivers(...) coupled wheels
f.fan(...) layered fins
f.sweep(...) two grips
f.sprig(...) measured leaves
f.gears(...) clearance
Restricted inventory. First lots [('11477', 1, 3)]
11477 curved slope 1x2x2 1,4
15068 curved slope 2x2x2 same colors as 11477"""
    context = [*source, text(header + instructions)]
    examples = [text("example f.fan(0,0)"), {"type": "image", "source": "illustration"}]
    features = [{"feature": term} for term in ("propeller", "bubble canopy", "seaweed")]
    result = sculpt.blueprint_context(context, examples, features)
    assert result[:-1] == source
    assert result[-1]["text"].startswith(header)
    for line in instructions.splitlines():
        assert (line in result[-1]["text"]) == (not line.startswith(("f.gears", "f.drivers")))
    assert context[-1]["text"] == header + instructions


def test_propeller_example_reaches_first_builder_only_with_available_hardware(real_studio):
    from pip_premium.candidate import sculpt
    from pip_premium.candidate.studies import Studies

    layout, _ = _wall_assembly("unused")
    refs = Studies(real_studio, [{"feature": "keyed propeller", "parts": "6041 axle"}])
    ref = plan.Reference([text("An experiment with a fan")], "propulsion")
    content, examples = sculpt.context(ref, refs, layout)
    assert "f.propeller(" in examples[-2]["text"]
    packet = sculpt.drawing_context(content, examples)
    assert "f.propeller(" in packet[-1]["text"]
    refs.stock.pop("4519")
    reduced, examples = sculpt.context(ref, refs, layout)
    assert "f.propeller(" not in reduced[-1]["text"]
    assert all("f.propeller(" not in e.get("text", "") for e in examples)
