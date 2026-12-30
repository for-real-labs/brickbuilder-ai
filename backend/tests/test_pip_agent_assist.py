"""What the v2 methods add to a build: ready-made trees, automatic repair and the publication rules."""

import json

import pytest
from pip_agent.app import ASSISTED, LEAN, METHODS, Options, Workbench, continue_build, start_build
from pip_agent.checks import world_boxes
from pip_agent.kit import Build, rect
from pip_agent.lean import LEAN_TOOLS
from pip_agent.palette import nearest_color
from pip_agent.prompts import lean_system_prompt, lean_v2_system_prompt, system_prompt, thorough_v2_system_prompt
from pip_agent.repair import BuildRepairer
from pip_agent.session import Session

from pip_agent_support import (CABIN, TREE_PARTS, FakeClient, FakeRenderer, InlineRunner, World, reply,
                                 tool_use)

GROUND = "fill(rect(-6, -6, 8, 8), 0, 'Green', kind='plate')\n"
# The second fill claims four cells the first already holds, as a script does when two sections meet.
CLASH = GROUND + "fill(rect(0, 0, 4, 2), 1, 'Red')\nfill(rect(2, 0, 6, 2), 1, 'White')\n"


@pytest.fixture(autouse=True)
def private_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PIP_AGENT_CACHE", str(tmp_path / "cache"))


def repairer(world) -> BuildRepairer:
    return BuildRepairer(world.library, world.shapes, world.palette, world.finder)


def cells(world, placement) -> set:
    return {(x, z) for box in world_boxes(world.shapes.get(placement.part), placement)
            for x in range(round(box[0] / 20), round(box[3] / 20)) for z in range(round(box[2] / 20), round(box[5] / 20))}


# ----- helpers in a script ------------------------------------------------------


def test_a_script_can_plant_a_tree(tmp_path):
    world = World(tmp_path, extra=TREE_PARTS)
    outcome = InlineRunner(world).run(GROUND + "ids = tree(0, 1, 0, height=24, width=6, style='pine', trunk='Black')\n"
                                               "print(len(ids))\n")
    assert outcome.build is not None and world.checker.check(outcome.build).ok
    ground = len(InlineRunner(world).run(GROUND).build.placements)
    assert int(outcome.output) == len(outcome.build.placements) - ground > 10


def test_the_closest_color_is_one_the_part_comes_in(tmp_path):
    world = World(tmp_path, skip={("3001", 4), ("3001", 15)})
    assert nearest_color(world.library, world.palette, "3001", 2) == 2  # stocked: unchanged
    closest = nearest_color(world.library, world.palette, "3001", 4)
    assert closest in world.palette.colors_for("3001") and closest not in (4, 15)
    assert nearest_color(world.library, world.palette, "no-such-part", 4) is None
    assert world.kit().stocked_color("3001", "Red") == closest
    assert world.kit().plain_part("brick", 4, 2, "Red") == ("3001", closest)
    assert world.kit().plain_part("plate", 9, 9, "Red") is None


# ----- repair ----------------------------------------------------------------


def unstocked(*parts):
    """Catalog rows to leave out so these parts are sold in no color."""
    from pip_agent_support import COLORS
    return {(part, color) for part in parts for color in COLORS}


def test_repair_swaps_an_unstocked_part_for_its_twin_its_new_number_or_a_part_that_measures_the_same(tmp_path):
    from pip_agent.kit import Placement
    from pip_agent_support import PARTS
    identity = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
    extra = {
        "3001a": PARTS["3001"].replace("Brick  2 x  4", "Brick  2 x  4 Old Mould"),  # an older variant of 3001
        "9944": PARTS["3020"].replace("Plate  2 x  4", "Plate  2 x  4 Retired"),  # the same shape, another number
        "9955": "\n".join(["0 Wedge  9 x  9 Odd"] + PARTS["3001"].splitlines()[1:3]) + "\n",  # like nothing stocked
    }
    world = World(tmp_path, extra=extra, skip=unstocked("3001a", "9944", "9955"))
    build = Build([Placement("3001a", 4, (0.0, -24.0, 0.0), identity), Placement("3660", 4, (100.0, -24.0, 0.0), identity),
                   Placement("9944", 4, (200.0, -8.0, 0.0), identity), Placement("9944", 4, (300.0, -8.0, 0.0), identity),
                   Placement("9955", 4, (400.0, -24.0, 0.0), identity)], [(0, 1, "kept")])
    build.credits.add("Example author")
    fixed, repairs = repairer(world).repair(build)
    assert fixed.credits == build.credits
    assert [p.part for p in fixed.placements] == ["3001", "3039", "3020", "3020", "9955"]
    assert [p.position for p in fixed.placements] == [p.position for p in build.placements]  # nothing is moved
    assert fixed.links == build.links
    assert repairs.restocked == {("3001a", "3001"): 1, ("3660", "3039"): 1, ("9944", "3020"): 2}
    assert any("2 part(s) 9944 are not stocked and were replaced by 3020" in note for note in repairs.notes({}))
    # The part with no safe stand-in stays, and the report still refuses it.
    report = world.checker.check(fixed)
    assert [issue.kind for issue in report.errors if "9955" in issue.message] == ["palette"]


def test_a_renamed_part_stays_where_its_file_draws_it(tmp_path):
    """Some "~Moved to" files shift or turn the new part. The swap has to do the same."""
    import numpy as np
    from pip_agent.kit import Placement
    from pip_agent_support import COLORS
    extra = {
        "9001": "0 ~Moved to 3020\n1 16 10 0 -20 0 0 1 0 1 0 -1 0 0 3020.dat\n",  # shifted and turned
        "9002": "0 ~Moved to 9001\n1 16 0 8 0 1 0 0 0 1 0 0 0 1 9001.dat\n",  # renamed twice
        "3010old": "0 ~Moved to 3010\n1 16 0 5 0 0 0 1 0 1 0 -1 0 0 3010.dat\n",  # stocked under its old number
    }
    skip = unstocked("9001", "9002") | {("3010", color) for color in COLORS}
    world = World(tmp_path, extra=extra, skip=skip)
    half = 0.5 ** 0.5
    tilted = (half, -half, 0.0, half, half, 0.0, 0.0, 0.0, 1.0)
    build = Build([Placement(part, 4, (100.0 * i, -200.0, 30.0), tilted)
                   for i, part in enumerate(("9001", "9002", "3010"))])
    fixed, _ = repairer(world).repair(build)
    assert [p.part for p in fixed.placements] == ["3020", "3020", "3010old"]

    def corners(placement):
        points = world.library.surface(placement.part).reshape(-1, 3)
        points = points @ np.array(placement.matrix).reshape(3, 3).T + placement.position
        return np.unique(np.round(points, 3), axis=0)

    for before, after in zip(build.placements, fixed.placements):
        assert np.allclose(corners(before), corners(after), atol=0.01), before.part


def test_a_stand_in_must_fill_the_same_space_with_the_same_studs_and_a_like_named_part_is_preferred(tmp_path):
    from pip_agent.stock import StockedParts
    from pip_agent_support import PARTS
    extra = {
        "8801": PARTS["3022"].replace("Plate  2 x  2", "Brick  2 x  2 Thin"),  # measures like 3022, named a brick
        "8802": PARTS["3022"].replace("Plate  2 x  2", "Plate  2 x  2 Reissue"),  # measures like 3022, a plate
        "8803": PARTS["3022"].replace("Plate  2 x  2", "Plate  2 x  2 Gone"),  # the unstocked part
        "8804": PARTS["3070b"].replace("Tile  1 x  1 with Groove", "Plate  1 x  1 Smooth Gone"),  # no studs: a tile
    }
    world = World(tmp_path, extra=extra, skip=unstocked("8803", "8804"))
    stock = StockedParts(world.library, world.shapes, world.palette)
    assert stock.similar("8803") in ("3022", "8802")  # a plate, never the brick-named 8801
    assert stock.similar("8804") == "3070b"  # the tile it measures like, not a studded 1 x 1
    assert stock.similar("3659") is None and stock.similar("no-such-part") is None



def built(world, script: str) -> Build:
    outcome = InlineRunner(world).run(script)
    assert outcome.build is not None, outcome.error
    return outcome.build


def test_a_plain_part_that_runs_into_another_is_cut_back_to_its_free_cells(tmp_path):
    world = World(tmp_path)
    build = built(world, CLASH)
    assert not world.checker.check(build).ok
    fixed, repairs = repairer(world).repair(build)
    assert world.checker.check(fixed).ok
    assert repairs and sum(repairs.trimmed.values()) == 1 and not repairs.removed and not repairs.recolored
    red = set().union(*(cells(world, p) for p in fixed.placements if p.color == 4))
    white = set().union(*(cells(world, p) for p in fixed.placements if p.color == 15))
    assert red == rect(0, 0, 4, 2) and white == rect(4, 0, 6, 2)  # the earlier part keeps its cells
    assert "1 plain part(s) overlapped another part" in repairs.notes({})[0]


def test_a_shaped_part_is_never_cut_and_two_shaped_parts_are_left_to_the_model(tmp_path):
    world = World(tmp_path)
    # A slope placed first, then a brick laid through it: the brick gives way although it came later or earlier.
    for script in (GROUND + "place('3039', 'Red', 0, 1, 0)\nfill(rect(0, 0, 4, 2), 1, 'White')\n",
                   GROUND + "fill(rect(0, 0, 4, 2), 1, 'White')\nplace('3039', 'Red', 0, 1, 0)\n"):
        fixed, repairs = repairer(world).repair(built(world, script))
        assert world.checker.check(fixed).ok and sum(repairs.trimmed.values()) == 1
        assert [p.part for p in fixed.placements if p.color == 4] == ["3039"]
        assert set().union(*(cells(world, p) for p in fixed.placements if p.color == 15)) == rect(2, 0, 4, 2)
    slopes = built(world, GROUND + "place('3039', 'Red', 0, 1, 0)\nplace('3039', 'White', 1, 1, 0)\n")
    fixed, repairs = repairer(world).repair(slopes)
    assert not repairs and fixed.placements == slopes.placements
    assert [issue.kind for issue in world.checker.check(fixed).errors] == ["overlap"]


def test_repair_removes_a_buried_part_keeps_declared_overlaps_and_leaves_loose_parts(tmp_path):
    world = World(tmp_path)
    buried = built(world, GROUND + "a = place('3001', 'Red', 0, 1, 0)\nplace('3005', 'White', 1, 1, 0)\n"
                                    "b = place('3005', 'Black', 5, 1, 0)\nconnect(a, b, 'clip')\n")
    fixed, repairs = repairer(world).repair(buried)
    assert sum(repairs.removed.values()) == 1 and not repairs.trimmed
    last = len(fixed.placements) - 1  # the link follows its two parts to their new positions
    assert [p.color for p in fixed.placements[-2:]] == [4, 0] and fixed.links == [(last - 1, last, "clip")]
    assert len(fixed.placements) == len(buried.placements) - 1
    declared = built(world, GROUND + "place('3001', 'Red', 0, 1, 0)\n"
                                      "place('3005', 'White', 1, 1, 0, allow_overlap=True)\n")
    assert not repairer(world).repair(declared)[1]
    # A plain brick laid on its side through another: sideways building is deliberate, so it is not cut.
    sideways = built(world, GROUND + "place('3039', 'Red', 0, 1, 0)\n"
                                      "place_ldu('3001', 'White', (20, -44, 20), ((1, 0, 0), (0, 0, -1), (0, 1, 0)))\n")
    assert "overlap" in [issue.kind for issue in world.checker.check(sideways).errors]
    fixed, repairs = repairer(world).repair(sideways)
    assert not repairs and fixed.placements == sideways.placements
    loose = built(world, GROUND + "place('3001', 'Red', 0, 9, 0)\n")
    fixed, repairs = repairer(world).repair(loose)
    assert not repairs and [issue.kind for issue in world.checker.check(fixed).errors] == ["floating"]


def test_a_part_in_a_color_it_does_not_come_in_gets_the_closest_one(tmp_path):
    world = World(tmp_path, skip={("3039", 4)})
    build = built(world, GROUND + "place('3039', 'Red', 0, 1, 0)\nplace('3001', 'Red', 2, 1, 0)\n")
    assert [issue.kind for issue in world.checker.check(build).errors] == ["palette"]
    fixed, repairs = repairer(world).repair(build)
    closest = nearest_color(world.library, world.palette, "3039", 4)
    assert world.checker.check(fixed).ok and dict(repairs.recolored) == {("3039", 4, closest): 1}
    assert [p.color for p in fixed.placements[-2:]] == [closest, 4]  # the stocked red brick is untouched
    names = {color.code: color.name for color in world.library.colors().values()}
    assert f"3039 does not come in Red; 1 placed in {names[closest]} instead." in repairs.notes(names)[0]


# ----- the methods -------------------------------------------------------------


def bench(world):
    return Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())


def results(session) -> list[str]:
    return [block["content"][0]["text"] for message in session.messages if message["role"] == "user"
            for block in message["content"] if block.get("type") == "tool_result"]


@pytest.mark.parametrize(("method", "repaired"), [("thorough", False), ("thorough-v2", True)])
def test_only_the_second_thorough_version_repairs_what_it_builds(tmp_path, method, repaired):
    world = World(tmp_path / "world")
    result = start_build("A wall", tmp_path / "run", Options(max_parts=500, method=method), workbench=bench(world),
                         client=FakeClient([reply(tool_use("write_script", "c1", code=CLASH), tool_use("render", "c2")),
                                            reply(tool_use("finish", "c3", title="Wall", summary="A wall.")),
                                            reply({"type": "text", "text": "Stopping."}),
                                            reply({"type": "text", "text": "Stopping."})]))
    session = Session.load(tmp_path / "run")
    first = results(session)[0]
    assert session.meta["settings"]["repair"] is repaired
    if not repaired:
        assert "BUILD HAS ERRORS" in first and "Automatic repair" not in first and result.status == "failed"
        return
    assert "BUILD OK" in first and "Note: Automatic repair: 1 plain part(s) overlapped another part" in first
    assert result.status == "published"
    published = tmp_path / "run" / "published" / "001"
    assert (published / "build.py").read_text() == CLASH  # the script is kept as written
    model = (published / "model.ldr").read_text()
    assert model.count("3001.dat") == 1 and model.count("3004.dat") == 2  # the white brick was cut to 2 x 2


def test_lean_v2_repairs_and_offers_trees_while_lean_stays_as_it_was(tmp_path):
    def run(method):
        world = World(tmp_path / method / "world")
        client = FakeClient([reply(tool_use("build", "c1", code=CLASH, notes="Two bricks.")),
                             reply(tool_use("finish", "c2", title="Wall", summary="A wall.")),
                             reply(tool_use("finish", "c3", title="Wall", summary="A wall."))])
        result = start_build("A wall", tmp_path / method / "run", Options(max_parts=500, method=method, max_steps=3),
                             client=client, workbench=bench(world))
        return result, client, Session.load(tmp_path / method / "run"), world

    result, client, session, world = run("lean-v2")
    assert result.status == "published" and result.steps == 2 and session.meta["tools"] == LEAN_TOOLS
    assert session.meta["settings"] == {**session.meta["settings"], "method": "lean-v2", "repair": True}
    assert "Automatic repair: 1 plain part(s)" in client.requests[1]["messages"][0]["content"][-4]["text"]
    prompt = client.requests[0]["system"]
    assert prompt == lean_v2_system_prompt(world.finder, world.shapes, prompt.split("# Catalog: ")[1].splitlines()[0])
    assert "`tree(x, y, z" in prompt and "Automatic repair runs on your build" in prompt

    result, client, session, world = run("lean")
    assert result.status == "failed" and session.meta["settings"]["repair"] is False
    first = lean_system_prompt(world.finder, world.shapes, "x")
    assert client.requests[0]["system"].split("# Catalog: ")[0] == first.split("# Catalog: ")[0]
    for prompt in (first, system_prompt(world.finder, "x")):
        assert "tree(" not in prompt and "Automatic repair" not in prompt
    second = thorough_v2_system_prompt(world.finder, world.shapes, "x")
    assert "`tree(x, y, z" in second and "`roof(x, y, z" in second and "`wheels(x, y, z" in second
    assert second.index("# Helpers") < second.index("# Automatic repair") < second.index("# What holds together")
    # What a helper cannot make is still built by hand, as before.
    assert "build that piece by hand" in second


def test_a_repaired_session_is_rebuilt_the_same_way_when_it_continues(tmp_path):
    world = World(tmp_path / "world")
    v2 = Options(max_parts=500, method="lean-v2")
    start_build("A wall", tmp_path / "run", v2, workbench=bench(world), client=FakeClient([
        reply(tool_use("build", "c1", code=CLASH, notes="Two bricks.")),
        reply(tool_use("finish", "c2", title="Wall", summary="A wall."))]))
    # A new process has only the saved script: finishing again must repair it again, not fail on the overlap.
    later = continue_build("Keep it", tmp_path / "run", Options(), workbench=bench(world), client=FakeClient([
        reply(tool_use("finish", "c3", title="Wall", summary="The same wall."))]))
    assert later.status == "published" and later.published["number"] == 2
    assert (tmp_path / "run" / "published" / "002" / "model.ldr").read_text().count("3004.dat") == 2


def test_the_second_versions_keep_their_effort_and_budget_defaults():
    assert METHODS["lean-v2"] == {**METHODS["lean"], "max_steps": 12}
    assert METHODS["thorough-v2"] == METHODS["thorough"]
    assert LEAN == {"lean", "lean-v2"} and ASSISTED == {"lean-v2", "thorough-v2"}


@pytest.mark.parametrize("idle_rounds, finishes", [(4, True), (6, False)])
def test_pip_can_publish_on_round_six_and_never_starts_round_seven(tmp_path, idle_rounds, finishes):
    world = World(tmp_path / "world", assembly=True)
    client = FakeClient([reply({"type": "text", "text": "Still working."}) for _ in range(idle_rounds)] + [
        reply(tool_use("build", "build", code=CABIN, notes="Walls.")),
        reply(tool_use("finish", "finish", title="Cabin", summary="A cabin.")),
    ])

    events = []
    result = start_build("A cabin", tmp_path / "run", Options(method="lean-v2", pip_recovery=True),
                         client=client, workbench=bench(world), on_event=lambda kind, data: events.append(kind))

    assert ("round_limit" not in events) == finishes
    assert (result.status == "published") == finishes
    assert result.steps == len(client.requests) == 6


def test_the_v2_methods_are_held_to_the_publication_rules_and_the_first_versions_are_not(tmp_path):
    world = World(tmp_path / "world")
    for method in ("lean-v2", "thorough-v2", "lean", "thorough"):
        client = FakeClient([reply({"type": "text", "text": "No."})] * 2)
        start_build("A wall", tmp_path / method, Options(max_parts=500, method=method, max_steps=1),
                    client=client, workbench=bench(world))
        settings = Session.load(tmp_path / method).meta["settings"]
        assert settings["assembly_rules"] is (method in ASSISTED)
        told = "# What the report also requires" in client.requests[0]["system"]
        assert told is (method in ASSISTED)
    prompt = lean_v2_system_prompt(world.finder, world.shapes, "x")
    assert prompt.index("# Automatic repair") < prompt.index("# What the report also requires") \
        < prompt.index("# What holds together")
    assert "`allow_overlap` does not excuse these" in prompt and "at most five connected pieces" in prompt

    # The setting, not the method, decides how a workbench checks: a session is always rechecked its own way.
    kit = world.kit()
    kit.place("3001", "Red", 0, 0, 0)
    kit.place("3001", "White", 8, 0, 0)
    strict = Workbench.open({**world.settings(), "assembly_rules": True}, runner=InlineRunner(world),
                            renderer=FakeRenderer())
    assert [issue.kind for issue in strict.checker.check(kit.build).errors] == ["separate"]
    assert bench(world).checker.check(kit.build).ok


def test_a_v2_build_is_published_with_instructions_in_small_connected_steps(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    client = FakeClient([reply(tool_use("build", "c1", code=CABIN, notes="Walls.")),
                         reply(tool_use("finish", "c2", title="Cabin", summary="A cabin."))])
    result = start_build("A cabin", tmp_path / "run", Options(max_parts=500, method="lean-v2", max_steps=3),
                         client=client, workbench=bench(world))
    assert result.status == "published"
    published = tmp_path / "run" / result.published["path"]
    report = json.loads((published / "report.json").read_text())
    steps = (published / "model.ldr").read_text().split("0 STEP")[:-1]
    assert report["instruction_steps"] == len(steps) > 3
    assert max(sum(line.startswith("1 ") for line in step.splitlines()) for step in steps) <= 5
    assert "Instructions: " in client.requests[1]["messages"][0]["content"][-4]["text"]


def test_a_run_with_no_passing_revision_keeps_the_rejected_build_and_its_failed_checks(tmp_path):
    world = World(tmp_path / "world")
    client = FakeClient([reply(tool_use("build", "c1", code=CLASH, notes="Two bricks."))]
                        + [reply(tool_use("finish", f"c{n}", title="Wall", summary="A wall.")) for n in (2, 3)])
    result = start_build("A wall", tmp_path / "run", Options(max_parts=500, method="lean", max_steps=3),
                         client=client, workbench=bench(world))
    assert (result.status, result.published, result.rejected) == ("failed", None, "rejected")
    kept = tmp_path / "run" / "rejected"
    assert sorted(path.name for path in kept.iterdir()) == ["README.txt", "model.ldr", "parts.csv",
                                                            "verification.json"]
    checks = json.loads((kept / "verification.json").read_text())
    assert checks["passed"] is False and checks["ok"] is False and checks["errors"][0]["kind"] == "overlap"
    assert "3001.dat" in (kept / "model.ldr").read_text() and "Unverified draft" in (kept / "README.txt").read_text()
    assert (kept / "parts.csv").read_text().startswith("part_id,color_id")
    session = Session.load(tmp_path / "run")
    assert session.meta["rejected"] == "rejected" and session.meta["published"] == []

    # A run whose script never built has nothing to keep.
    nothing = start_build("A wall", tmp_path / "none", Options(max_parts=500, method="lean", max_steps=1),
                          client=FakeClient([reply({"type": "text", "text": "No."})] * 2), workbench=bench(world))
    assert nothing.status == "failed" and nothing.rejected is None and not (tmp_path / "none" / "rejected").exists()


def test_required_joints_need_direct_seats_even_on_a_connected_build(tmp_path):
    world = World(tmp_path)
    script = """bottom = place('3005', 4, 0, 0, 0)
middle = place('3005', 4, 0, 3, 0)
top = place('3005', 4, 0, 6, 0)
require_joints(top, middle, bottom)
"""
    assert world.checker.check(built(world, script)).ok
    result = built(world, script + "connect(top, bottom)\nrequire_joints(top, bottom)")
    issues = world.checker.check(result).errors
    assert any(issue.kind == "joint" and issue.placements == (0, 2) for issue in issues)


def test_required_joint_survives_repair_and_renumbering(tmp_path):
    world = World(tmp_path)
    result = built(world, """place('3005', 4, 0, 0, 0)
place('3005', 4, 0, 0, 0)
bottom = place('3005', 4, 1, 0, 0)
top = place('3005', 4, 1, 3, 0)
require_joints(top, bottom)
""")
    fixed, repairs = repairer(world).repair(result)
    assert repairs.removed and fixed.required_joints == {(1, 2)}
    assert not any(e.kind == 'joint' for e in world.checker.check(fixed).errors)


def test_pip_only_trims_on_material_evidence(tmp_path, monkeypatch):
    world = World(tmp_path)
    build = built(world, CLASH)
    repair = BuildRepairer(world.library, world.shapes, world.palette, world.finder, require_material=True)
    monkeypatch.setattr(repair._material, "collisions", lambda placements: [])
    fixed, changes = repair.repair(build)
    assert fixed.placements == build.placements and not changes.trimmed and not changes.removed
    monkeypatch.undo()
    fixed, changes = repair.repair(build)
    assert changes.trimmed and world.checker.check(fixed).ok


def test_inventory_repair_reserves_requested_lots_and_preserves_named_colors(tmp_path, monkeypatch):
    from pip_agent.kit import Build, Placement, IDENTITY

    world = World(tmp_path / "world")
    limits = {0: 20, 4: 1, 15: 1, 71: 2}
    monkeypatch.setattr(world.palette, "quantity_limit", lambda part, color: limits.get(color, 0))
    build = Build([Placement("3024", c, (20 * i, 0, 0), IDENTITY) for i, c in enumerate([4, 4, 15, 4, 71])])
    repair = BuildRepairer(world.library, world.shapes, world.palette, world.finder, limited_inventory=True)
    fixed, changes = repair.repair(build)
    assert [p.color for p in fixed.placements] == [4, 4, 15, 71, 71]
    assert changes.inventory_swaps == {("3024", 4, 71): 1}
    assert [p.position for p in fixed.placements] == [p.position for p in build.placements]
    for configured in ({"limited_inventory": False}, {"limited_inventory": True, "protected_colors": {4}},
                       {"limited_inventory": True, "protected_colors": {71}}):
        other = BuildRepairer(world.library, world.shapes, world.palette, world.finder, **configured)
        kept, changes = other.repair(build)
        assert kept.placements == build.placements and not changes.inventory_swaps
