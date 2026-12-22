import base64
import io
import json
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from pip_agent.app import METHODS, Options, Workbench, continue_build, start_build
from pip_agent.lean import LEAN_TOOLS
from pip_agent.catalog import PartEntry
from pip_agent.prompts import lean_system_prompt, part_facts, system_prompt
from pip_agent.recipes import RECIPE_GUIDANCE, recipe_search
from pip_agent.provider import AnthropicClient, Budget, BudgetExhausted, ModelReply
from pip_agent.session import Session
from PIL import Image

from pip_agent_support import CABIN, FakeClient, FakeRenderer, InlineRunner, World, reply, tool_use

LEAN = Options(max_parts=500, method="lean")


@pytest.fixture(autouse=True)
def private_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PIP_AGENT_CACHE", str(tmp_path / "cache"))


def bench(world):
    return Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())


def run(tmp_path, replies, *, options=LEAN, reference=None):
    world = World(tmp_path / "world")
    client = FakeClient(replies)
    result = start_build("A small cabin", tmp_path / "run", options, client=client, workbench=bench(world),
                         reference=reference)
    return result, client, Session.load(tmp_path / "run"), world


def state_text(request) -> str:
    return next(block["text"] for block in reversed(request["messages"][0]["content"]) if block["type"] == "text")


def pictures(request) -> list:
    return [block for block in request["messages"][0]["content"] if block["type"] == "image"]


def three_rounds():
    return [
        reply(tool_use("build", "c1", code=CABIN, notes="Walls are two courses; add a third.")),
        reply(tool_use("patch", "c2", notes="Third course added.", views=["front", "top"],
                       edits=[{"old": "range(2)", "new": "range(3)"}])),
        reply(tool_use("finish", "c3", title="Lake cabin", summary="A small blue cabin.")),
    ]


def test_a_lean_build_is_built_patched_and_published_in_three_rounds(tmp_path):
    result, client, session, _ = run(tmp_path, three_rounds())
    assert result.status == "published" and result.steps == 3 and result.published["title"] == "Lake cabin"
    assert session.meta["settings"]["method"] == "lean" and session.meta["tools"] == LEAN_TOOLS
    assert "range(3)" in (tmp_path / "run" / "published" / "001" / "build.py").read_text()
    assert json.loads((tmp_path / "run" / "published" / "001" / "report.json").read_text())["ok"] is True
    assert len(session.meta["usage"]) == 3


def test_every_round_is_one_fresh_message_that_carries_only_the_current_state(tmp_path):
    _, client, session, _ = run(tmp_path, three_rounds())
    first, second, third = client.requests
    assert all(len(request["messages"]) == 1 and request["messages"][0]["role"] == "user"
               for request in client.requests)
    assert first["system"] == third["system"] == session.meta["system"]

    assert "There is no build script yet" in state_text(first) and "Round 1." in state_text(first)
    assert not pictures(first)

    # Round two opens on the result of round one: its script, report, pictures and the note.
    text = state_text(second)
    assert "Current build script (revision 1)" in text and "range(2)" in text
    assert "BUILD OK" in text and "Walls are two courses; add a third." in text
    assert len(pictures(second)) == 3 and pictures(second)[0]["source"]["type"] == "base64"

    # Round three shows the patched script and the two views it asked for; nothing of round one remains.
    text = state_text(third)
    assert "revision 2" in text and "range(3)" in text and "range(2)" not in text
    assert "Third course added." in text and "Walls are two courses" not in text
    assert "front, top" in text and len(pictures(third)) == 2
    sizes = [len(json.dumps(request["messages"])) for request in client.requests]
    assert sizes[2] < sizes[1] * 1.2  # the request does not grow with the number of rounds

    # The stored transcript is a record with file references, not a conversation to replay.
    assert "base64" not in json.dumps(session.messages) and len(session.messages) == 6


def test_the_brief_is_the_cached_prefix_and_keeps_the_reference_picture(tmp_path):
    photo = tmp_path / "photo.png"
    Image.new("RGB", (64, 48), (90, 120, 160)).save(photo)
    _, client, _, _ = run(tmp_path, three_rounds(), reference=photo)
    for request in client.requests:
        content = request["messages"][0]["content"]
        assert content[0]["type"] == "image" and "Request: A small cabin" in content[1]["text"]
        assert content[1]["cache_control"] == {"type": "ephemeral"}
        assert [index for index, block in enumerate(content) if "cache_control" in block] == [1]
    assert client.requests[0]["messages"][0]["content"][:2] == client.requests[2]["messages"][0]["content"][:2]


def test_finish_needs_a_clean_build_that_the_model_is_looking_at(tmp_path):
    broken = "place('3001', 'Red', 0, 0, 0)\nplace('3001', 'Red', 0, 9, 0)\n"
    result, client, _, _ = run(tmp_path, [
        reply(tool_use("finish", "c0", title="x", summary="y")),
        reply(tool_use("build", "c1", code=broken, notes="first try")),
        reply(tool_use("finish", "c2", title="x", summary="y")),
        reply(tool_use("build", "c3", code="this is not python", notes="oops")),
        reply(tool_use("build", "c4", code=CABIN, notes="clean now")),
        reply(tool_use("finish", "c5", title="Cabin", summary="Done.")),
    ])
    assert result.status == "published" and result.steps == 6
    told = [state_text(request) for request in client.requests]
    assert "no build to look at yet" in told[1]
    assert "BUILD HAS ERRORS" in told[2] and len(pictures(client.requests[2])) == 3  # errors are still shown
    assert "still has errors" in told[3]
    assert "SCRIPT FAILED" in told[4] and not pictures(client.requests[4])


def test_a_patch_is_all_or_nothing_and_says_which_edit_failed(tmp_path):
    result, client, session, _ = run(tmp_path, [
        reply(tool_use("patch", "c0", notes="", edits=[{"old": "a", "new": "b"}])),
        reply(tool_use("build", "c1", code=CABIN, notes="built")),
        reply(tool_use("patch", "c2", notes="n", edits=[{"old": "range(2)", "new": "range(3)"},
                                                       {"old": "not in the script", "new": "x"}])),
        reply(tool_use("patch", "c3", notes="n", edits=[{"old": "fill(", "new": "fill ("}])),
        reply(tool_use("patch", "c4", notes="n", edits=[{"old": "fill(", "new": "fill (", "replace_all": True}])),
        reply(tool_use("patch", "c5", notes="n", edits="everything")),
        reply(tool_use("finish", "c6", title="Cabin", summary="Done.")),
    ])
    told = [state_text(request) for request in client.requests]
    assert "use build first" in told[1]
    assert "Edit 2: 'old' was not found" in told[3] and "range(2)" in told[3]  # edit 1 was not applied either
    assert len(pictures(client.requests[3])) == 3  # the last good pictures are still the current revision's
    assert "Edit 1: 'old' matches 2 places" in told[4]
    assert "fill (" in told[5] and "'edits' must list" in told[6]
    assert result.status == "published" and session.meta["revision"] == 2


def test_looked_up_facts_stay_in_view_and_notes_are_replaced(tmp_path):
    result, client, session, _ = run(tmp_path, [
        reply(tool_use("look_up", "c0", parts=["3039", "nope"], search="plate 2 x 4", notes="Roof uses 3039.")),
        reply(tool_use("look_up", "c1")),
        reply(tool_use("build", "c2", code=CABIN, notes="")),
        reply(tool_use("finish", "c3", title="Cabin", summary="Done.")),
    ])
    second, third, fourth = (state_text(request) for request in client.requests[1:])
    assert "Parts you looked up:" in second and "3039: Slope Brick 45 2 x 2" in second
    assert "low or open side points to the front" in second and "Search 'plate 2 x 4'" in second
    assert "3020" in second and "Roof uses 3039." in second
    assert "Give up to 12 part ids" in third
    assert "3039: Slope Brick 45" in fourth and "Roof uses 3039." in fourth  # an empty note keeps the old one
    assert result.status == "published"


def test_a_run_that_reaches_its_round_limit_keeps_the_last_clean_build_as_a_draft(tmp_path):
    result, client, session, _ = run(tmp_path, [
        reply(tool_use("build", "c1", code=CABIN, notes="a")),
        reply({"type": "text", "text": "Looks good to me."}),
        reply(tool_use("build", "c2", code="x = (", notes="b"), stop_reason="max_tokens"),
    ], options=Options(max_parts=500, method="lean", max_steps=3))
    assert result.status == "draft" and result.reason == "round limit reached" and result.steps == 3
    assert "Round 3. This is the last round" in state_text(client.requests[2])
    assert "took no action" in state_text(client.requests[2])
    assert "1 more round after this one" in state_text(client.requests[1])
    assert session.meta["revision"] == 1  # the cut-off script was never run
    assert (tmp_path / "run" / "published" / "001" / "build.py").read_text() == CABIN


def test_a_refusal_ends_the_run_and_a_spent_budget_stops_before_the_next_call(tmp_path):
    result, _, session, _ = run(tmp_path, [reply(stop_reason="refusal")])
    assert result.status == "refused" and session.messages == []

    costly = {"input_tokens": 1000, "output_tokens": 20_000}  # $0.81 a round on claude-fable-5-2
    result, client, _, _ = run(tmp_path / "second", [
        reply(tool_use("build", "c1", code=CABIN, notes="a"), usage=costly),
        reply(tool_use("patch", "c2", notes="b", edits=[{"old": "range(2)", "new": "range(3)"}]), usage=costly),
    ], options=Options(max_parts=500, method="lean", budget_usd=1.7))
    assert result.status == "draft" and result.reason == "AI budget used up" and len(client.requests) == 2


def test_a_follow_up_edit_adds_to_the_brief_and_starts_from_the_published_script(tmp_path):
    result, client, session, world = run(tmp_path, three_rounds())
    later = FakeClient([
        reply(tool_use("patch", "c4", notes="red now", edits=[{"old": '"Sand_Blue"', "new": '"Red"'}])),
        reply(tool_use("finish", "c5", title="Red cabin", summary="Now red.")),
    ])
    # The session decides the method: the options passed for an edit cannot switch it.
    again = continue_build("Make it red", tmp_path / "run", Options(method="thorough"), client=later,
                           workbench=bench(world))
    assert again.status == "published" and again.published["title"] == "Red cabin" and again.steps == 2
    content = later.requests[0]["messages"][0]["content"]
    assert content[0]["text"].startswith("Request: A small cabin")
    assert content[1]["text"] == "Change request: Make it red" and "cache_control" in content[1]
    assert "A new request was added" in state_text(later.requests[0]) and "range(3)" in state_text(later.requests[0])
    assert len(pictures(later.requests[0])) == 2  # the pictures of the revision being changed
    assert later.requests[0]["tools"] == LEAN_TOOLS
    assert Session.load(tmp_path / "run").meta["published"][-1]["number"] == 2


def test_the_lean_prompt_carries_measured_part_facts_and_names_only_its_own_tools(tmp_path):
    world = World(tmp_path)
    prompt = lean_system_prompt(world.finder, world.shapes, "test parts")
    assert "3001 2 x 4 (6) {4x2x3}" in prompt and "3070b 1 x 1 with Groove (6) {1x1x1 smooth}" in prompt
    assert part_facts(world.shapes)(world.finder.entry("3039")) == " {2x2x3 low:front}"
    assert part_facts(world.shapes)(PartEntry("no-such-part", "", "", 1)) == ""
    for theirs in ("inspect_part", "search_parts", "write_script", "edit_script", "read_script", "`render`"):
        assert theirs not in prompt
    for ours in ("`build`", "`patch`", "`look_up`", "`finish`", "# The kit", "# What holds together", "Sand_Blue"):
        assert ours in prompt
    # The thorough method's prompt is untouched by the lean one.
    thorough = system_prompt(world.finder, "test parts")
    assert "inspect_part" in thorough and "{2x2x3" not in thorough and "`patch`" not in thorough


def test_each_method_has_its_own_limits_unless_the_caller_sets_them():
    assert METHODS["lean"]["budget_usd"] < METHODS["thorough"]["budget_usd"]
    lean, thorough = Options(method="lean").resolved("lean"), Options().resolved("thorough")
    assert (lean.effort, lean.budget_usd, lean.max_steps) == ("medium", 2.0, 8)
    assert (thorough.effort, thorough.budget_usd, thorough.max_steps) == ("high", 8.0, 60)
    custom = Options(effort="low", budget_usd=0.5, max_steps=3).resolved("lean")
    assert (custom.effort, custom.budget_usd, custom.max_steps, custom.method) == ("low", 0.5, 3, "lean")
    with pytest.raises(ValueError, match="Unknown method"):
        Options().resolved("fast")


def test_a_stateless_round_reserves_only_its_own_request():
    budget = Budget("1.00", "claude-fable-5-2")
    budget.record(ModelReply([], "end_turn", {"input_tokens": 50_000, "output_tokens": 5_000}, "claude-fable-5-2"))
    assert budget.spent == Decimal("0.6")
    with pytest.raises(BudgetExhausted):  # a growing conversation would send those 55K tokens again
        budget.output_allowance(1000, 32_000)
    assert budget.output_allowance(1000, 32_000, carried_context=False) == 9_750  # ($0.40 - $0.01) / $40 per M


def test_claude_requests_can_leave_the_cache_point_to_the_caller():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(500, json={"error": {"type": "api_error", "message": "x"}})

    for auto in (True, False):
        client = AnthropicClient("k", http=httpx.Client(transport=httpx.MockTransport(handler)),
                                 sleep=lambda s: None, max_retries=0, auto_cache=auto)
        with pytest.raises(Exception):
            client.send("s", [], [{"role": "user", "content": "hi"}], max_tokens=100)
    assert "cache_control" in bodies[0] and "cache_control" not in bodies[1]
    assert bodies[1]["system"][0]["cache_control"] == {"type": "ephemeral"}


@pytest.mark.parametrize("method", ["thorough", "lean"])
def test_a_build_can_start_from_an_existing_script_to_change_it(tmp_path, method):
    world = World(tmp_path / "world")
    recolor = {"old": '"Sand_Blue"', "new": '"Red"'}
    replies = {
        "thorough": [reply(tool_use("edit_script", "c1", **recolor)), reply(tool_use("render", "c2")),
                     reply(tool_use("finish", "c3", title="Red cabin", summary="Now red."))],
        "lean": [reply(tool_use("patch", "c1", notes="recolored", edits=[recolor])),
                 reply(tool_use("finish", "c2", title="Red cabin", summary="Now red."))],
    }[method]
    client = FakeClient(replies)
    result = start_build("Make it red", tmp_path / "run", Options(max_parts=500, method=method), client=client,
                         workbench=bench(world), script=CABIN)
    assert result.status == "published" and result.published["title"] == "Red cabin"
    assert '"Red"' in (tmp_path / "run" / "published" / "001" / "build.py").read_text()

    opening = client.requests[0]["messages"][0]["content"]
    brief = next(block["text"] for block in opening if block["type"] == "text")
    assert "Change request: Make it red" in brief and "This model already exists" in brief
    assert "Build report of the existing model" in brief and "BUILD OK" in brief
    assert "Request: Make it red" not in brief
    if method == "lean":
        # The first round already shows the model as it stands: script, report and pictures.
        assert "Current build script (revision 1)" in state_text(client.requests[0])
        assert "before your change" in state_text(client.requests[0]) and len(pictures(client.requests[0])) == 3
    assert Session.load(tmp_path / "run").meta["revision"] == 2


def run_edit(tmp_path, prompt, replies, rounds, script=CABIN):
    world = World(tmp_path / "world")
    client = FakeClient(replies)
    opts = Options(max_parts=500, method="lean-v2", verify_edit=True, max_steps=rounds)
    result = start_build(prompt, tmp_path / "run", opts, client=client,
                         workbench=bench(world), script=script)
    return result, client


def test_identical_edit_is_saved_only_as_unverified(tmp_path):
    rebuilt = reply(tool_use("build", code="# renamed only\n" + CABIN, notes="Edited"))
    finish = reply(tool_use("finish", title="Renamed", summary="Done"))
    result, client = run_edit(tmp_path, "Make the walls taller", [rebuilt, finish], 2)
    assert result.status == "failed" and result.published is None
    assert "matches the starting model" in result.reason
    assert len(client.requests) == 2 and result.rejected == "rejected"


def test_pip_accepts_a_clean_changed_edit_without_a_model_reviewer(tmp_path):
    recolor = reply(tool_use("build", code=CABIN.replace("Sand_Blue", "Red"), notes="Red walls"))
    finish = reply(tool_use("finish", title="Cabin", summary="Changed the wall color"))
    result, client = run_edit(tmp_path, "Make the walls taller", [recolor, finish], 2)

    assert result.status == "published"
    assert result.published["summary"] == "Changed the wall color"
    assert len(client.requests) == 2


def test_pip_delivers_a_clean_changed_edit_at_the_round_limit(tmp_path):
    taller = reply(tool_use("build", code=CABIN.replace("range(2)", "range(3)"), notes="Taller walls"))
    result, client = run_edit(tmp_path, "Make the walls taller", [taller], 1)

    assert result.status == "published"
    assert result.reason == "passed build checks at round limit"
    assert len(client.requests) == 1


def test_pip_still_blocks_a_changed_edit_with_a_physical_error(tmp_path):
    broken = reply(tool_use("build", code=CABIN + '\nplace("3005", 4, 0, 99, 0)', notes="Edited"))
    finish = reply(tool_use("finish", title="Cabin", summary="Edited"))
    result, client = run_edit(tmp_path, "Change the cabin", [broken, finish], 2)

    assert result.status == "failed"
    assert result.published is None and result.rejected == "rejected"
    report = json.loads((tmp_path / "run" / result.rejected / "verification.json").read_text())
    assert "floating" in {error["kind"] for error in report["errors"]}
    assert len(client.requests) == 2


def test_pip_can_deliver_a_clean_edit_when_preview_rendering_fails(tmp_path, monkeypatch):
    from pip_agent.render import RenderError

    def fail_render(*args, **kwargs):
        raise RenderError("preview unavailable")

    monkeypatch.setattr(FakeRenderer, "render", fail_render)
    recolor = reply(tool_use("build", code=CABIN.replace("Sand_Blue", "Red"), notes="Red walls"))
    finish = reply(tool_use("finish", title="Cabin", summary="Changed the wall color"))
    result, client = run_edit(tmp_path, "Make the walls red", [recolor, finish], 2)

    assert result.status == "published"
    assert len(client.requests) == 2


def test_edit_comparison_ignores_export_order_metadata_and_number_format(tmp_path):
    from pip_agent.edit_review import EditDelta, placements

    part = "1 4 10 0 20 1 0 0 0 1 0 0 0 1 3005.dat"
    second = part.replace("3005.dat", "3024.dat")
    before, after = tmp_path / "before.ldr", tmp_path / "after.ldr"
    before.write_text(f"0 Roof\n{part}\n{second}\n{part}")
    after.write_text(f"0 New title\n{part}\n0 STEP\n{part.replace('10 ', '10.0 ')}\n{second}")
    original = placements(before)
    assert original == placements(after)
    after.write_text(f"{part}\n{second}")
    change = EditDelta.compare(original, placements(after))
    assert change.geometry_changed() and change.removed.total() == 1


def test_edit_cannot_publish_a_return_to_the_visible_source(tmp_path):
    world = World(tmp_path / "world")
    one_part = "place_ldu('3005', 4, (0,0,0), (1,0,0,0,1,0,0,0,1))"
    client = FakeClient([reply(tool_use("build", code=one_part, notes="Red"))])
    baseline = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat"
    result = start_build("Change the color", tmp_path / "run",
                         Options(method="lean-v2", max_steps=1, verify_edit=True), client=client,
                         workbench=bench(world), script=one_part.replace(", 4,", ", 2,"), edit_source=baseline)
    assert result.status == "failed" and result.published is None
    assert "matches the starting model" in result.reason


def test_two_lookups_require_a_model_action_even_early_and_alert_at_real_exhaustion(tmp_path):
    world = World(tmp_path / "world")
    lookup = reply(tool_use("look_up", search="plate"))
    client = FakeClient([lookup, lookup, reply(tool_use("build", code=CABIN)), lookup])
    events = []
    result = start_build("Build a tower", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=4),
                         workbench=bench(world), client=client, on_event=lambda kind, data: events.append((kind, data)))
    assert result.reason == "round limit reached"
    assert "consecutive rounds" not in state_text(client.requests[1])
    assert "consecutive rounds" in state_text(client.requests[2])
    assert ["look_up" in {tool["name"] for tool in request["tools"]} for request in client.requests] == [
        True, True, False, True]
    alerts = [data for kind, data in events if kind == "round_limit"]
    assert len(alerts) == 1 and alerts[0]["rounds"] == 4 and alerts[0]["actions"] == {"look_up": 3, "build": 1}


def test_section_rebuild_nudge_keeps_the_original_measured_attachments():
    from unittest.mock import Mock
    from pip_agent.recovery import PipRecovery

    tools = Mock()
    tools.section_anchors.return_value = "Measured stud between the roof and wall at the corner"
    tools.stock_repair_issue.return_value = ""
    recovery = PipRecovery(tools)
    tools.repair_progress.return_value = ("floating", 3, "roof")
    recovery.record("patch")
    tools.repair_progress.return_value = ("floating", 2, "roof")
    recovery.record("patch")
    assert recovery.guidance() == []
    recovery.record("finish")
    assert recovery.guidance() == []
    recovery.record("patch")
    assert "insertion direction" in recovery.guidance()[0]
    assert recovery.guidance()[1] == tools.section_anchors.return_value
    tools.repair_progress.return_value = ("sequence", 1, "roof")
    recovery.record("patch")
    assert recovery.guidance() == [tools.section_anchors.return_value]
    tools.repair_progress.return_value = ("", 0, "")
    recovery.record("patch")
    assert recovery.guidance() == []


def test_pip_focuses_on_both_colliding_sections_and_changes_strategy_before_round_five(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    script = ('module("Base")\nplace("3020", 4, 0, 0, 0)\n'
              'module("Trim")\nplace("3039", 4, 0, 0, 0)\n')
    # A valid Python patch which changes no geometry should trigger an early rebuild hint.
    cosmetic = reply(tool_use("patch", edits=[{"old": 'module("Trim")', "new": 'module("Trim") # unchanged'}]))
    fixed = reply(tool_use("patch", edits=[{"old": 'place("3039", 4, 0, 0, 0)',
                                           "new": 'place("3005", 4, 0, 1, 0)'}]))
    finish = reply(tool_use("finish", title="Base with trim", summary="Trim fitted onto the base."))
    client = FakeClient([reply(tool_use("build", code=script)), cosmetic, fixed, finish])

    result = start_build("Build a base with trim", tmp_path / "run",
                         Options(method="lean-v2", pip_recovery=True),
                         workbench=bench(world), client=client)

    assert result.status == "published"
    assert [tool["name"] for tool in client.requests[1]["tools"]] == ["patch"]
    assert "Clear the collision between these two pieces" in state_text(client.requests[1])
    assert "3020 in Base at" in state_text(client.requests[1])
    assert "3039 in Trim at" in state_text(client.requests[1])
    assert "Repeated repairs have stalled" in state_text(client.requests[2])
    assert "Repeated repairs have stalled" not in state_text(client.requests[3])


def test_pip_can_research_an_unavailable_part_before_repairing_attachments(tmp_path, monkeypatch):
    from pip_agent.checks import Issue

    world = World(tmp_path / "world")
    workbench = bench(world)
    check = workbench.checker.check

    def check_stock(build):
        report = check(build)
        report.errors.insert(0, Issue("palette", "The red brick is unavailable.", (0,)))
        return report

    monkeypatch.setattr(workbench.checker, "check", check_stock)
    script = 'place("3005", 4, 0, 0, 0)\nmodule("Hanger")\nplace("3005", 4, 0, 9, 0)'
    lookup = reply(tool_use("look_up", parts=["3005"], search="stocked red 1 x 1 brick"))
    client = FakeClient([lookup, lookup, reply(tool_use("patch", edits=[{"old": ", 9, 0)", "new": ", 3, 0)"}]))])
    start_build("Repair the hanger", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=3),
                workbench=workbench, script=script, client=client)

    for request in client.requests:
        assert "Resolve the unavailable part or color first: The red brick is unavailable." in state_text(request)
        assert "Use this round only to repair" not in state_text(request)
    assert all(any(tool["name"] == "look_up" for tool in request["tools"]) for request in client.requests[:2])
    assert all(tool["name"] != "look_up" for tool in client.requests[2]["tools"])
    assert "single lookup" not in state_text(client.requests[2])


def test_pip_oversized_part_lookup_keeps_the_first_batch(tmp_path):
    client = FakeClient([reply(tool_use("look_up", parts=["3005"] * 13)), reply(tool_use("build", code=CABIN))])
    world = World(tmp_path / "world")
    start_build("Build a cabin", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=2),
                client=client, workbench=bench(world))
    assert "Inspected the first 12" in state_text(client.requests[1])


@pytest.mark.parametrize("load_source", [False, True])
def test_pip_sends_a_floating_group_directly_to_a_local_patch(tmp_path, load_source):
    world = World(tmp_path / "world")
    source = 'module("deck")\nplace("3005", 4, 0, 0, 0)\nmodule("cable")\nplace("3005", 4, 0, 9, 0)'

    def move(height, new):
        return reply(tool_use("patch", edits=[{"old": f", {height}, 0)", "new": f", {new}, 0)"}]))

    replies = [] if load_source else [reply(tool_use("build", code=source))]
    client = FakeClient([*replies, move(8, 7), reply(tool_use("look_up", parts=["3005"])),
                         move(9, 3), reply(tool_use("finish", title="Bridge", summary="Mounted the cable"))])
    result = start_build("Connect the cable", tmp_path / "run", Options(method="lean-v2", pip_recovery=True),
                         workbench=bench(world), script=source if load_source else None, client=client)
    assert result.status == "published"
    first, retry, second, clean = client.requests[len(replies):]
    for request in (first, second):
        assert [tool["name"] for tool in request["tools"]] == ["patch"]
        assert "#1 3005 in cable at" in state_text(request)
    assert any(tool["name"] == "look_up" for tool in retry["tools"])
    assert any(tool["name"] == "finish" for tool in clean["tools"])
    assert "Use this round only to repair" not in state_text(clean)


def test_pip_patches_a_shared_support_for_multiple_floating_groups_in_one_round(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    source = ('module("Base")\nplace("3020", 4, 0, 0, 0)\n'
              'module("Loading platform")\n'
              'for x in (0, 3): place("3024", 4, x, 7, 0)\n')
    supports = ('module("Platform supports")\n'
                'for x in (0, 3):\n'
                '    place("3005", 4, x, 1, 0)\n'
                '    place("3005", 4, x, 4, 0)\n')
    corrected = reply(tool_use("patch", edits=[{"old": 'module("Loading platform")',
                                               "new": supports + 'module("Loading platform")'}]))
    client = FakeClient([corrected, reply(tool_use("finish", title="Loading platform", summary="Supported deck"))])

    result = start_build("Support both platform segments", tmp_path / "run",
                         Options(method="lean-v2", pip_recovery=True),
                         workbench=bench(world), script=source, client=client)

    request = state_text(client.requests[0])
    assert "Loading platform has 2 unattached groups" in request
    assert "#1 above stud" in request and "#2 above stud" in request
    assert request.count("gap 6 plates") == 2
    assert "Repair the common support in one patch" in request
    assert "#1 3024 at" in request and "#2 3024 at" in request
    assert result.status == "published" and result.steps == 2


def test_pip_reports_the_full_floating_group_count_after_the_report_caps_examples(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    source = ('place("3020", 4, 0, 0, 0)\nmodule("Platform")\n'
              'for x in range(12): place("3024", 4, x * 2, 7, 0)\n')
    client = FakeClient([reply(tool_use("patch", edits=[{"old": "missing", "new": "no effect"}]))])
    events = []
    start_build("Support the whole platform", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=1),
                workbench=bench(world), script=source, client=client,
                on_event=lambda kind, data: events.append((kind, data)))

    assert "Platform has 12 unattached groups" in state_text(client.requests[0])
    limit = next(data for kind, data in events if kind == "round_limit")
    assert limit["check"] == "12 unattached groups, leading issue floating in Platform."


def test_pip_lists_related_collisions_in_the_next_patch(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    source = ('module("Base")\nplace("3020", 4, 0, 0, 0)\n'
              'module("Ramp")\nfor x in (0, 2): place("3039", 4, x, 0, 0)\n')
    patch = reply(tool_use("patch", edits=[{"old": 'place("3039", 4, x, 0, 0)',
                                          "new": 'place("3005", 4, x, 1, 0)'}]))
    client = FakeClient([patch, reply(tool_use("finish", title="Ramp base", summary="Cleared the base"))])

    result = start_build("Clear both mounting points", tmp_path / "run",
                         Options(method="lean-v2", pip_recovery=True),
                         workbench=bench(world), script=source, client=client)
    assert "Other collisions in the same section:" in state_text(client.requests[0])
    assert result.status == "published"


def test_piece_limit_does_not_hide_disconnected_section(tmp_path):
    world = World(tmp_path / "world")
    bench = Workbench.open({**world.settings(), "max_parts": 1}, runner=InlineRunner(world), renderer=FakeRenderer())
    source = 'place("3005", 4, 0, 0, 0)\nmodule("hanger")\nplace("3005", 4, 0, 12, 0)'
    client = FakeClient([reply(tool_use("patch", edits=[{"old": ", 12, 0)", "new": ", 3, 0)"}]))])
    start_build("Repair the bridge", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=1),
                workbench=bench, script=source, client=client)
    request = client.requests[0]
    assert "exceeds the limit" in state_text(request)
    assert "#1 3005 in hanger at" in state_text(request)
    assert [tool["name"] for tool in request["tools"]] == ["patch"]


def test_assembly_order_finding_gives_pip_the_unplaced_part(tmp_path, monkeypatch):
    from pip_agent.sequence import NoSequence, SequencePlanner

    def blocked(*args, **kwargs):
        raise NoSequence("No connected order seats the remaining studded faces", (1,))

    monkeypatch.setattr(SequencePlanner, "plan", blocked)
    world = World(tmp_path / "world", assembly=True)
    script = 'place("3005", 4, 0, 0, 0)\nmodule("clip")\nplace("3005", 4, 0, 3, 0)'
    client = FakeClient([reply(tool_use("patch", edits=[{"old": '"clip"', "new": '"cable clip"'}]))])
    start_build("Repair the mounting order", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=1),
                workbench=bench(world), script=script, client=client)
    request = client.requests[0]
    assert [tool["name"] for tool in request["tools"]] == ["patch"]
    assert "Check insertion direction" in state_text(request)
    assert "#1 3005 in clip at" in state_text(request)



def test_failed_last_patch_keeps_the_last_viewable_edit_in_the_draft(tmp_path):
    taller = reply(tool_use("patch", edits=[{"old": "range(2)", "new": "range(3)"}]))
    invalid = reply(tool_use("build", code="this is invalid python ("))
    result, _ = run_edit(tmp_path, "Add a course", [taller, invalid], 2)
    assert result.status == "failed" and result.rejected and result.published is None
    archive = tmp_path / "run" / result.rejected
    report = json.loads((archive / "verification.json").read_text())
    assert report["passed"] is False and "revision 2" in report["stopped"]
    assert sum(line.startswith("1 ") for line in (archive / "model.ldr").read_text().splitlines()) == report["parts"]
    assert report["parts"] > 0


def test_first_changed_section_has_one_matched_detail_before_the_next_action(tmp_path):
    taller = reply(tool_use("patch", edits=[{"old": "range(2)", "new": "range(3)"}]))
    lookup = reply(tool_use("look_up", parts=["3005"]))
    finish = reply(tool_use("finish", title="Cabin", summary="Raised the walls"))
    result, client = run_edit(tmp_path, "Redesign the repeated wall sections", [taller, lookup, finish], 3)
    assert result.status == "published"
    first, trial, following = client.requests
    assert "trial one representative unit" in state_text(first)
    assert "require_joints(*chain)" in state_text(first)
    assert "counts by region" in state_text(first)
    assert "tested fit, measured result" in state_text(first)
    assert [len(pictures(request)) for request in (first, trial, following)] == [3, 5, 3]
    assert "before and after detail" in state_text(trial)
    assert "before and after detail" not in state_text(following)


def test_measured_connectors_reach_part_lookup_and_the_next_local_repair(tmp_path):
    from unittest.mock import Mock

    world = World(tmp_path / "world")
    workbench = bench(world)
    facts = "3005 connector locations (part-local LDU): clip at (0, 8, 0), axis (0, 0, 1)"
    workbench.connectors = Mock()
    workbench.connectors.seat_description.return_value = facts
    source = 'place("3005", 4, 0, 0, 0)\nplace("3005", 4, 0, 9, 0)'
    client = FakeClient([reply(tool_use("look_up", parts=["3005"])), reply(tool_use("build", code=source)),
                         reply(tool_use("patch", edits=[{"old": ", 9, 0)", "new": ", 3, 0)"}]))])
    start_build("Build a mounted part", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=3),
                workbench=workbench, client=client)
    assert facts in state_text(client.requests[1])
    assert facts in state_text(client.requests[2]).split("Parts you looked up:")[0]


def routed_clients(monkeypatch, sol_replies, astra_replies):
    from dataclasses import replace
    from pip_agent import app as agent_app
    from pip_agent.pip_routing import ASTRA, SOL

    sol = FakeClient([replace(r, model=SOL) for r in sol_replies])
    astra = FakeClient([replace(r, model=ASTRA) for r in astra_replies])
    sol.model, astra.model = SOL, ASTRA
    monkeypatch.setattr(agent_app, "_client", lambda options, model, effort: {SOL: sol, ASTRA: astra}[model])
    return sol, astra


def move_joint(action, old, new):
    return reply(tool_use(action, edits=[{"old": f", {old}, 0)", "new": f", {new}, 0)"}],
                          notes="Mount the hanger on the open deck stud, then mirror it."))


@pytest.mark.parametrize("mode", ["handoff", "finish"])
def test_same_joint_after_two_targeted_sol_patches_escalates_and_passes_the_build_checks(tmp_path, monkeypatch, mode):
    from pip_agent.pip_routing import ASTRA, SOL
    source = 'module("deck")\nplace("3005", 4, 0, 0, 0)\nmodule("hanger")\nplace("3005", 4, 0, 10, 0)'
    finish = reply(tool_use("finish", title="Bridge", summary="Installed hanger"))
    sol_actions = [reply(tool_use("build", code=source)), move_joint("patch", 10, 11), move_joint("patch", 11, 10)]
    if mode == "handoff":
        sol, astra = routed_clients(monkeypatch, [*sol_actions, finish], [move_joint("install_section", 10, 3)])
    else:
        sol, astra = routed_clients(monkeypatch, sol_actions, [move_joint("patch", 10, 3), finish])
    result = start_build("A bridge with a hanger", tmp_path / "run",
                         Options(model=SOL, method="lean-v2", pip_recovery=True, pip_routing=mode),
                         workbench=bench(World(tmp_path / "world")))
    assert result.status == "published" and result.steps == 5
    assert [tool["name"] for tool in sol.requests[1]["tools"]] == ["patch"]
    assert "#1 3005 in hanger at" in state_text(astra.requests[0])
    if mode == "handoff":
        assert "Installed section and instructions from Astra" in state_text(sol.requests[-1])
    usage = Session.load(tmp_path / "run").meta["usage"]
    assert [u["model"] for u in usage] == [SOL, SOL, SOL, ASTRA, SOL if mode == "handoff" else ASTRA]
    assert result.spent_usd == sum(Decimal(u["estimated_cost_usd"]) for u in usage)


def test_sol_only_retries_the_same_joint_and_finishes_an_edit(tmp_path, monkeypatch):
    from pip_agent.pip_routing import SOL

    source = 'module("deck")\nplace("3005", 4, 0, 0, 0)\nmodule("hanger")\nplace("3005", 4, 0, 10, 0)'
    sol, astra = routed_clients(monkeypatch, [
        move_joint("patch", 10, 11), move_joint("patch", 11, 10), move_joint("patch", 10, 3),
        reply(tool_use("finish", title="Bridge", summary="Mounted the hanger")),
    ], [])
    result = start_build("Use a different hanger construction", tmp_path / "run",
                         Options(model=SOL, method="lean-v2", pip_recovery=True, verify_edit=True, jev_key=""),
                         script=source, workbench=bench(World(tmp_path / "world")))
    assert result.status == "published" and len(sol.requests) == 4 and not astra.requests
    assert all(tool["name"] not in {"install_section", "request_redesign"}
               for request in sol.requests for tool in request["tools"])


def test_easy_joint_repair_uses_only_sol(tmp_path, monkeypatch):
    from pip_agent.pip_routing import SOL
    source = 'place("3005", 4, 0, 0, 0)\nplace("3005", 4, 0, 10, 0)'
    sol, astra = routed_clients(monkeypatch, [reply(tool_use("build", code=source)), move_joint("patch", 10, 3),
                                              reply(tool_use("finish", title="Bridge", summary="Connected"))], [])
    result = start_build("Build a bridge", tmp_path / "run",
                         Options(model=SOL, method="lean-v2", pip_recovery=True, pip_routing="handoff"),
                         workbench=bench(World(tmp_path / "world")))
    assert result.status == "published" and len(sol.requests) == 3 and not astra.requests


def test_user_rejection_requires_astra_to_install_changed_geometry_before_handoff(tmp_path, monkeypatch):
    from pip_agent.pip_routing import SOL
    source = 'place("3005", 4, 0, 0, 0)\nplace("3005", 4, 0, 3, 0)'
    ask = reply(tool_use("request_redesign", section="Replace the tower on the existing stud"))
    remove = reply(tool_use("install_section", edits=[{"old": '\nplace("3005", 4, 0, 3, 0)', "new": ""}],
                            notes="Ready"))
    install = reply(tool_use("install_section", edits=[{"old": source.splitlines()[0],
                            "new": source + '\nplace("3005", 4, 0, 6, 0)'}], notes="New three-course tower"))
    finish = reply(tool_use("finish", title="Tower", summary="Rebuilt"))
    sol, astra = routed_clients(monkeypatch, [ask, finish], [remove, install])
    result = start_build("I dislike the tower. Use a different construction.", tmp_path / "run",
                         Options(model=SOL, method="lean-v2", pip_recovery=True, pip_routing="handoff", verify_edit=True),
                         workbench=bench(World(tmp_path / "world")), script=source)
    assert result.status == "published" and len(astra.requests) == 2
    assert "Astra still owns" in state_text(astra.requests[1])
    assert "New three-course tower" in state_text(sol.requests[1])


def test_followup_routes_rejected_section_against_the_selected_revision(tmp_path, monkeypatch):
    from pip_agent.pip_routing import SOL
    source = 'place("3005", 4, 0, 0, 0)'
    taller = source + '\nplace("3005", 4, 0, 3, 0)'
    finish = reply(tool_use("finish", title="Tower", summary="Finished"))
    sol, astra = routed_clients(monkeypatch, [
        reply(tool_use("build", code=source)), finish, reply(tool_use("request_redesign", section="Tower")),
        finish,
    ], [reply(tool_use("install_section", edits=[{"old": source, "new": taller}], notes="Second course on top"))])
    options = Options(model=SOL, method="lean-v2", pip_recovery=True, pip_routing="handoff")
    folder = tmp_path / "run"
    workbench = bench(World(tmp_path / "world"))
    assert start_build("A tower", folder, options, workbench=workbench).status == "published"
    selected = (folder / "model.ldr").read_bytes()
    result = continue_build("I dislike the short tower. Rebuild it.", folder, options, workbench=workbench)
    assert result.status == "published" and len(astra.requests) == 1
    assert (folder / "edit-source.ldr").read_bytes() == selected != (folder / "model.ldr").read_bytes()


def test_pip_can_retrieve_the_pinned_hanger_recipe(tmp_path):
    lookup = reply(tool_use("look_up", search="pinned hanger recipe"))
    build = reply(tool_use("build", code=CABIN))
    options = Options(method="lean-v2", pip_recovery=True, max_steps=2)
    world = World(tmp_path / "world")
    workbench = bench(world)
    client = FakeClient([lookup, build])
    directory = tmp_path / "run"
    start_build("Attach the bridge rods to the cables.", directory, options, client=client, workbench=workbench)
    assert RECIPE_GUIDANCE in client.requests[0]["system"]
    assert "pinned hanger recipe" not in client.requests[0]["system"]
    assert "def pinned_hanger(" in state_text(client.requests[0])
    assert "def pinned_hanger(" in state_text(client.requests[1])
    assert "require_joints(*chain)" in state_text(client.requests[1])

    targeted = FakeClient([reply(tool_use("finish", title="Bridge", summary="Edited the requested part."))])
    change = "Repair the bridge hangers, but keep my custom deck anchors."
    continue_build(change, directory, options, client=targeted, workbench=workbench)
    assert "def pinned_hanger(" in state_text(targeted.requests[0])
    assert "current user request takes priority" in state_text(targeted.requests[0])
    assert any(change in block.get("text", "") for block in targeted.requests[0]["messages"][0]["content"])

    edit = FakeClient([reply(tool_use("finish", title="Bridge", summary="Changed color."))])
    continue_build("Paint the bridge towers blue.", directory, options, client=edit, workbench=workbench)
    assert "Suggested recipe" not in state_text(edit.requests[0])
    assert "def pinned_hanger(" not in state_text(edit.requests[0])


@pytest.mark.parametrize(("query", "source", "matches"), [
    ("The rods stop short of the cables.", "0 // Main suspension cables", True),
    ("Build a suspension bridge.", "", True),
    ("The rods are loose.", "0 Crane", False),
    ("Paint the vertical rods yellow.", "0 Suspension bridge", False),
    ("Paint the loose rods red.", "0 Suspension bridge", False),
    ("Paint the deck red and connect the loose rods.", "0 Suspension bridge", True),
    ("Change the towers.", "0 Suspension bridge", False),
])
def test_hanger_recipe_matches_current_work(query, source, matches):
    assert bool(recipe_search(query, source, "")[0]) == matches


def test_straight_cables_and_hangers_retrieve_both_bridge_recipes(monkeypatch):
    from pip_agent import recipes

    source = "0 // Upper cables"
    prompt = "Make the upper cables straight and continuous, with a hanger down to the deck from each joint."
    expected = [recipes.CABLE_SPLICE, recipes.PINNED_HANGER]
    assert recipe_search(prompt, source, "", model_name="Suspension bridge")[0] == expected
    assert recipe_search(prompt, source, "", model_name="Crane")[0] == []
    assert recipe_search("Paint the straight cables red.", source, "", model_name="Suspension bridge")[0] == []
    monkeypatch.setattr(recipes, "jev_scores", lambda *args, **kwargs: ([0] * len(recipes.CATALOG), 1))
    assert recipe_search(prompt, source, "test", model_name="Suspension bridge")[0] == expected


def test_semantic_recipe_search_includes_all_relevant_code_and_charges_once(tmp_path, monkeypatch):
    from pip_agent import recipes

    directory = tmp_path / "recipes"
    directory.mkdir()
    for stem, description in [("upright", "Support a vertical rod."),
                              ("second_fitting", "Join a rod to a cable."),
                              ("canopy", "Build a leafy treetop.")]:
        (directory / f"{stem}.py").write_text(f'"""{description}"""\n# {stem} construction\n')
    # These would fail discovery if imported or treated as public recipes.
    (directory / "__init__.py").write_text("raise RuntimeError()")
    (directory / "_utility.py").write_text("raise RuntimeError()")
    monkeypatch.setattr(recipes, "CATALOG", recipes.discover_recipes(directory))

    def score(query, questions, key, *, timeout):
        assert "Reconnect the uprights" in query and "Existing model: Golden Gate Bridge" in query and key == "test"
        scores = {"Support a vertical rod.": 0.8, "Join a rod to a cable.": 0.9, "Build a leafy treetop.": 0.1}
        assert len(questions) == len(scores)
        return [scores[q["instructions"][-1]] for q in questions.values()], 200

    monkeypatch.setattr(recipes, "jev_scores", score)
    workbench = bench(World(tmp_path / "world"))
    client = FakeClient([reply(tool_use("build", code=CABIN)), reply(tool_use("finish", title="Test", summary="Test"))])
    result = start_build("Reconnect the uprights", tmp_path / "run", Options(
        method="lean-v2", pip_recovery=True, max_steps=2, jev_key="test", recipe_model_name="Golden Gate Bridge"),
        client=client, workbench=workbench)
    meta = Session.load(tmp_path / "run").meta
    assert meta["recipe_search"]["recipes"] == ["second fitting recipe", "upright recipe"]
    prompt = state_text(client.requests[0])
    assert "# second_fitting construction" in prompt and "# upright construction" in prompt
    assert "# canopy construction" not in prompt
    assert len([u for u in meta["usage"] if u.get("purpose") == "recipe search"]) == 1
    assert result.spent_usd == sum(Decimal(u["estimated_cost_usd"]) for u in meta["usage"])


def test_semantic_recipe_search_falls_back_on_service_failure(monkeypatch):
    from pip_agent import recipes

    def unavailable(*args, **kwargs):
        raise recipes.JevUnavailable("timeout")

    monkeypatch.setattr(recipes, "jev_scores", unavailable)
    assert recipe_search("Connect the rods", "0 Suspension bridge", "test") == (["pinned hanger recipe"], "local", 0)


def test_recipe_search_uses_local_match_at_zero_budget(monkeypatch):
    from pip_agent import recipes

    def unexpected(*args, **kwargs):
        pytest.fail("Search dispatched with an exhausted budget")

    monkeypatch.setattr(recipes, "jev_scores", unexpected)
    assert recipe_search("Connect the rods", "0 Suspension bridge", "test", remaining=Decimal(0)) == (
        ["pinned hanger recipe"], "local", 0)


@pytest.mark.parametrize("content", ["# A comment alone", '"""   """'])
def test_recipe_missing_description_names_the_file(tmp_path, content):
    from pip_agent import recipes

    (tmp_path / "hinged_jaw.py").write_text(content)
    with pytest.raises(ValueError, match=r"hinged_jaw\.py needs a module docstring"):
        recipes.discover_recipes(tmp_path)


def test_discovery_reads_worked_code_without_executing_it(tmp_path):
    from pip_agent import recipes

    code = '''"""Support a hinged jaw."""\nraise RuntimeError("recipe code ran during discovery")'''
    (tmp_path / "hinged_jaw.py").write_text(code)
    recipe = recipes.discover_recipes(tmp_path)["hinged jaw recipe"]
    assert recipe.description == "Support a hinged jaw."
    assert recipe.code == code


def _brace_model(arch_heights=(-96, -96)):
    # Each independent brace is two stacked bricks, attached to its base at the bottom.
    sections = {"Base": [(0, 0), (80, 0)],
                "Links": [(x, y) for x in (0, 80) for y in (-24, -48)],
                "Arch": list(zip((0, 80), arch_heights))}
    lines = []
    for name, points in sections.items():
        lines.append(f"0 // {name}")
        lines.extend(f"1 4 {x} {y} 0 1 0 0 0 1 0 0 0 1 3005.dat" for x, y in points)
    return "\n".join(lines)


@pytest.fixture
def brace_catalog(tmp_path, monkeypatch):
    from pip_agent import recipes

    (tmp_path / "brace.py").write_text('"""Repair display-stand braces."""')
    rule = {"aliases": ["braces"], "members": ["links"], "first_anchor": ["base"],
            "second_anchor": ["arch"], "instruction": "Refit the links from the base to the arch."}
    (tmp_path / "brace.target.json").write_text(json.dumps(rule))
    monkeypatch.setattr(recipes, "CATALOG", recipes.discover_recipes(tmp_path))
    return recipes


def test_discovered_rule_counts_connected_assemblies_and_requires_a_majority(tmp_path, brace_catalog, monkeypatch):
    recipes = brace_catalog
    checker = World(tmp_path / "world", assembly=True).checker
    query = "Fix the braces"
    source = _brace_model()
    names, engine, _ = recipes.recipe_search(query, source, "")
    assert (names, engine) == (["brace recipe"], "local")
    monkeypatch.setattr(recipes, "jev_scores", lambda *args, **kw: ([0.0], 23))
    assert recipes.recipe_search(query, source, "test") == (names, "jev", 23)
    target = recipes.edit_target(names, query, source, checker)
    assert "2 of those have no measured contact with Arch" in target["target"]
    assert "Refit the links" in target["target"]
    for heights in [(-72, -96), (-72, -72)]:
        assert recipes.edit_target(names, query, _brace_model(heights), checker) is None
    assert recipes.edit_target(names, query, source.replace("0 // Base", "0 // Other"), checker) is None
    assert recipes.edit_target(names, query, source.replace("1 4 0 0", "1 4 nan 0", 1), checker) is None
    monkeypatch.setitem(recipes.CATALOG, "other method recipe", recipes.CATALOG["brace recipe"])
    assert recipes.edit_target(list(recipes.CATALOG), query, source, checker) is None


def test_measured_target_in_builder_rounds_resets_on_next_edit(tmp_path, brace_catalog):
    workbench = bench(World(tmp_path / "world", assembly=True))
    directory = tmp_path / "run"
    client = FakeClient([reply(tool_use("build", code=CABIN)),
                         reply(tool_use("finish", title="Stand", summary="Updated."))])
    options = Options(method="lean-v2", pip_recovery=True, jev_key="")
    start_build("Make the braces more realistic", directory, options, client=client,
                workbench=workbench, script=CABIN, edit_source=_brace_model())
    first, second = map(state_text, client.requests)
    assert "Round 1. 5 more rounds" in first
    assert "Starting model, measured connections" in first and "Starting model, measured connections" not in second
    assert all("Edit target for this request: Links" in text for text in (first, second))
    followup = FakeClient([reply(tool_use("finish", title="Stand", summary="Updated."))])
    continue_build("Paint the base blue.", directory, Options(jev_key=""), client=followup, workbench=workbench)
    text = state_text(followup.requests[0])
    assert "Round 1. 5 more rounds" in text and "Edit target for this request" not in text


@pytest.mark.parametrize("request_text", [
    "Fix the girders under the roadway.", "Make the tower crossbeams more realistic.", "Make the beams blue.",
    "Fix the beams but leave the hangers alone.", "Fix the beams and repaint the roadway.",
])
def test_specific_requests_bypass_the_hanger_target(request_text):
    from pip_agent import recipes

    assert not recipes.CATALOG["pinned hanger recipe"].target.matches_request(request_text)


def test_six_round_default_applies_to_pip_builds_and_edits():
    assert Options(pip_recovery=True).resolved("lean-v2", edit=True).max_steps == 6
    assert Options(pip_recovery=True).resolved("lean-v2").max_steps == 6
    assert Options().resolved("lean-v2", edit=True).max_steps == 12
    assert Options(pip_recovery=True, max_steps=12).resolved("lean-v2").max_steps == 6
    assert Options(pip_recovery=True, max_steps=4).resolved("lean-v2", edit=True).max_steps == 4


def test_invalid_target_names_its_file(tmp_path):
    from pip_agent import recipes

    (tmp_path / "braces.py").write_text('"""Join upper and lower supports."""')
    (tmp_path / "braces.target.json").write_text('{"aliases": "supports"}')
    with pytest.raises(ValueError, match=r"braces\.target\.json"):
        recipes.discover_recipes(tmp_path)


def test_new_pip_sol_budget_preserves_smaller_limits_and_edit_budget():
    from pip_agent.pip_routing import SOL

    options = Options(model=SOL, pip_recovery=True)
    assert options.resolved("lean-v2").budget_usd == 0.40
    modern = Options(model=SOL, pip_recovery=True, budget_usd=float("inf"), example_query="green 2025 Mustang")
    assert modern.resolved("lean-v2").budget_usd == 0.40
    assert Options(model=SOL, pip_recovery=True, budget_usd=0.18).resolved("lean-v2").budget_usd == 0.18
    assert options.resolved("lean-v2", edit=True).budget_usd == METHODS["lean-v2"]["budget_usd"]
    assert Options(model=SOL).resolved("lean-v2").budget_usd == METHODS["lean-v2"]["budget_usd"]
    routed = Options(model=SOL, pip_recovery=True, pip_routing="handoff").resolved("lean-v2")
    assert routed.budget_usd == METHODS["lean-v2"]["budget_usd"]


@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("query, limit", [
    ("Add a display base with lettering", 500),
    ("Add a display base with lettering under 200 pieces", 199),
])
def test_pip_detail_guidance_and_short_examples_apply_to_new_builds(tmp_path, monkeypatch, editing, query, limit):
    from pip_agent import app
    from pip_agent.examples.retrieval import Retrieval
    from pip_agent.prompts import PIP_NEW_BUILD_DETAIL

    searches = []

    class Finder:
        def __init__(self, cache, *, api_key, budget, piece_limit):
            self.budget = budget
            self.piece_limit = piece_limit

        def find(self, words):
            searches.append((words, self.budget, self.piece_limit))
            return Retrieval()

    monkeypatch.setattr(app, "ExampleFinder", Finder)
    client = FakeClient([reply(stop_reason="refusal")])
    options = Options(method="lean-v2", pip_recovery=True, examples=True, jev_key="", max_parts=500)
    start_build(query, tmp_path / "run", options, script=CABIN if editing else None,
                client=client, workbench=bench(World(tmp_path / "world")))
    brief = Session.load(tmp_path / "run").meta["lean"]["brief"]
    assert any(block.get("text") == PIP_NEW_BUILD_DETAIL for block in brief) == (not editing)
    assert query in brief[-1]["text"]
    assert searches == [(query, app.PROMPT_BUDGET if editing else app.PIP_EXAMPLE_CHARS, limit)]


def test_new_waterline_model_gets_construction_example_without_ranker():
    prompt = "USCGC Polar Star (WAGB-10) waterline display model"
    assert set(recipe_search(prompt, "", "")[0]) == {"polar class cutter recipe", "waterline bow recipe"}
    assert recipe_search("Change the name on my waterline model", "0 Existing boat", "")[0] == []
    assert recipe_search("A display model of a cabin", "", "")[0] == []


def test_new_pip_adds_a_highlighted_closeup_and_preserves_reference_for_a_local_patch(tmp_path):
    from pip_agent.pip_routing import SOL
    from pip_agent.prompts import PIP_PATCH_SYSTEM

    photo = tmp_path / "reference.png"
    Image.new("RGB", (64, 48)).save(photo)
    broken = "place('3001', 'Red', 0, 0, 0)\nplace('3001', 'Red', 0, 9, 0)"
    client = FakeClient([
        reply(tool_use("build", "c1", code=broken, notes="Keep the red cabin.")),
        reply(tool_use("patch", "c2", edits=[{"old": "0, 9, 0", "new": "0, 3, 0"}], notes="Seated.")),
        reply({"type": "text", "text": "READY"}),
        reply(tool_use("finish", "c3", title="Cabin", summary="A red cabin.")),
    ])
    client.model = SOL
    result = start_build("A small red cabin", tmp_path / "run", Options(
        method="lean-v2", model=SOL, pip_recovery=True, examples=False, jev_key=""),
        client=client, reference=photo, workbench=bench(World(tmp_path / "world")))
    assert result.status == "published"
    first, patch, review, final = client.requests
    assert not review["tools"] and len(pictures(review)) == 2
    assert first["system"] == final["system"] != patch["system"] == PIP_PATCH_SYSTEM
    assert [tool["name"] for tool in patch["tools"]] == ["patch"]
    assert len(pictures(patch)) == 3 and pictures(patch)[0] == pictures(first)[0]
    assert "magenta" in state_text(patch)
    with Image.open(io.BytesIO(base64.b64decode(pictures(patch)[-1]["source"]["data"]))) as image:
        assert any(r > 150 and g < 100 and b > 100 for r, g, b in image.getdata())
    assert len(pictures(final)) == 4
    assert "Part origins in LDU" in state_text(patch) and broken in state_text(patch)


def test_pip_actually_patches_a_clean_model_after_visual_review(tmp_path):
    from pip_agent.pip_routing import SOL

    code = "place('3001', 'Red', 0, 0, 0)"
    client = FakeClient([
        reply(tool_use("build", "c1", code=code, notes="Base.")),
        reply({"type": "text", "text": "Add the raised upper course shown on the tower."}),
        reply(tool_use("patch", "c2", edits=[{"old": code, "new": code+"\nplace('3001', 'Red', 0, 3, 0)"}],
                       notes="Added the upper course.")),
        reply(tool_use("finish", "c3", title="Tower", summary="Two courses.")),
    ])
    client.model = SOL
    out = start_build("A two-course red tower", tmp_path / "run",
                      Options(method="lean-v2", model=SOL, pip_recovery=True, examples=False, jev_key=""),
                      client=client, workbench=bench(World(tmp_path / "world")))
    assert out.status == "published" and out.published["parts"] == 2
    _, review, patch, _ = client.requests
    assert not review["tools"] and len(pictures(review)) == 1
    assert [t["name"] for t in patch["tools"]] == ["patch"]
    assert "raised upper course" in state_text(patch)
    session = Session.load(tmp_path / "run")
    assert session.meta["design_review"]["revision"] == 1
    assert len([row for row in session.meta["usage"] if row.get("purpose") == "visual design review"]) == 1


@pytest.mark.parametrize(("brief", "source", "expected"), [
    ("Build a character diorama with detailed costumes", "", "sculpted diorama figures recipe"),
    ("The figures are too simplified", "0 // Swept silver hair", "sculpted diorama figures recipe"),
    ("слишком упрощенно", "0 // Swept silver hair", "sculpted diorama figures recipe"),
    ("Repair the floating feather tips", "0 // Character wing", "attached diorama details recipe"),
    ("Paint the floating hair yellow", "0 // Character figure", None),
    ("Repair the floating river banks", "0 // Bridge landscape", None),
])
def test_diorama_recipe_local_lookup(brief, source, expected):
    names, engine, _ = recipe_search(brief, source, "")
    assert engine == "local"
    assert names == ([expected] if expected else [])


def test_validation_uses_findings_for_recipe_lookup_and_reseats_loose_details(tmp_path, monkeypatch):
    from pip_agent import recipes
    world = World(tmp_path / "world")
    workbench = Workbench.open({**world.settings(), "assembly_rules": True},
                                runner=InlineRunner(world), renderer=FakeRenderer())
    script = """module("Plinth")
place("3020", 0, 0, 0, 0)
module("Decorative feathers")
place("3024", 4, 1, 2, 0)
"""
    source = "0 Diorama\n0 // Plinth\n0 // Decorative feathers"
    findings = "Repair the selected draft.\n- floating: Feather detail sits one plate above its mount."

    def rank(query, questions, key, *, timeout):
        assert "floating" in query and "Decorative feathers" in query
        assert "Validate and repair this model" not in query
        return [float("floating decorative groups" in item["instructions"][-1])
                for item in questions.values()], 100

    monkeypatch.setattr(recipes, "jev_scores", rank)
    client = FakeClient([])
    directory = tmp_path / "validation"
    options = Options(method="lean-v2", pip_recovery=True, jev_key="test",
                      example_query="Validate and repair this model", recipe_query=findings,
                      validation_sections=frozenset({"Plinth"}))
    result = start_build(findings, directory, options, client=client, workbench=workbench,
                         script=script, edit_source=source)
    assert result.status == "published"
    session = Session.load(directory)
    assert session.meta["recipe_search"]["recipes"] == ["attached diorama details recipe"]
    assert session.meta["reseated_draft_parts"] == 1
    assert not client.requests and result.steps == 0
    assert len(session.meta["lean"]["views"]) == 1
    repaired = workbench.runner.run(session.script).build
    original = workbench.runner.run(script).build
    assert repaired.placements[0] == original.placements[0]
    assert repaired.placements[1].position[1] == -16


def test_draft_refit_does_not_move_preserved_parts(tmp_path):
    from pip_agent.draft_repair import DraftRepair
    world = World(tmp_path / "world")
    workbench = Workbench.open({**world.settings(), "assembly_rules": True},
                                runner=InlineRunner(world), renderer=FakeRenderer())
    build = workbench.runner.run('module("Base")\nplace("3020", 0, 0, 0, 0)\n'
                                  'module("Feathers")\nplace("3024", 4, 1, 2, 0)').build
    report = workbench.checker.check(build)
    assert [issue.kind for issue in report.errors] == ["floating"]
    repair = DraftRepair(workbench.checker, workbench.shapes, workbench.finder, workbench.palette)
    assert repair.repair(build, report, {"Feathers"}) is None


@pytest.mark.parametrize(("prompt", "with_photo", "limit", "choice", "expected"), [
    ("", True, 500, "8302-1-brickwith", "8302-1-brickwith"),
    ("Build a hot rod with fewer pieces", False, 500, "8302-1-brickwith", "8302-1-brickwith"),
    ("Use more pieces", True, 500, "10151-1-brickwith", "10151-1-brickwith"),
    ("Use fewer pieces", True, 100, "10151-1-brickwith", None),
    ("", True, 500, "invented", None),
    ("", True, 500, None, None),
])
def test_photo_vehicle_selection_uses_descriptions_and_eligible_counts(tmp_path, monkeypatch,
                                                                       prompt, with_photo, limit, choice, expected):
    from pip_agent import app

    picture = tmp_path / "photo.jpg"
    Image.new("RGB", (12, 12)).save(picture)
    caption = "Hot rod coupe with a chopped cab and exposed front engine"
    client = FakeClient([reply({"type": "text", "text": json.dumps({"description": caption, "set_id": choice})})])
    client.model = app.SOL
    monkeypatch.setattr(app, "run_vehicle_edit", lambda donor, *args, **kwargs: donor.set_id)

    class NoFullVehicle(Exception):
        pass

    def fallback(query, *args):
        assert caption in query
        raise NoFullVehicle

    monkeypatch.setattr(app, "_vehicle_start", fallback)
    options = Options(method="lean-v2", model=app.SOL, pip_recovery=True, examples=True, max_parts=limit,
                      example_query=prompt, image_example_query=True)
    def detect():
        return start_build(prompt or "Build from the photo", tmp_path / "run", options, reference=picture if with_photo else None,
                           client=client, workbench=bench(World(tmp_path / "world")))

    if expected:
        assert detect() == expected
    else:
        with pytest.raises(NoFullVehicle):
            detect()
    request, = client.requests
    assert "47 pieces | Compact four-wheel hot rod" in request["system"]
    assert ("415 pieces" in request["system"]) == (limit >= 415)
    blocks = request["messages"][0]["content"]
    assert any(b["type"] == "image" for b in blocks) == with_photo
    assert [b["text"] for b in blocks if b["type"] == "text"] == ([f"Build request: {prompt}"] if prompt else [])


def test_photo_only_build_searches_recipe_catalogue_with_caption(tmp_path):
    picture = tmp_path / "photo.png"
    Image.new("RGB", (12, 12)).save(picture)
    client = FakeClient([
        reply({"type": "text", "text": "Two brick-built figures in a diorama with sculpted hair"}),
        reply(tool_use("build", code=CABIN)),
        reply(tool_use("finish", title="Figures", summary="A diorama.")),
    ])
    directory = tmp_path / "build"
    options = Options(method="lean-v2", pip_recovery=True, example_query="", image_example_query=True, jev_key="")
    result = start_build("Build from the reference image", directory, options, reference=picture,
                         client=client, workbench=bench(World(tmp_path / "world")))
    assert result.status == "published"
    assert len(client.requests) == 3
    assert Session.load(directory).meta["recipe_search"]["recipes"] == ["sculpted diorama figures recipe"]
    assert "def front_face_detail" in state_text(client.requests[1])


@pytest.mark.parametrize("changed", [True, False])
def test_edit_budget_stop_uses_same_finish_checks_as_round_limit(tmp_path, changed):
    client = FakeClient([reply(
        tool_use("build", code=CABIN.replace("range(2)", "range(3)") if changed else CABIN),
        usage={"input_tokens": 1000, "output_tokens": 20_000})])
    result = start_build("Make the walls taller", tmp_path / "run",
                         Options(method="lean-v2", verify_edit=True, budget_usd=0.95),
                         client=client, workbench=bench(World(tmp_path / "world")), script=CABIN)
    assert len(client.requests) == 1
    if changed:
        assert result.status == "published"
        assert result.reason == "passed build checks at AI budget limit"
    else:
        assert result.status == "failed"
        assert "matches the starting model" in result.reason


def test_semantic_search_offers_named_example_and_its_include_only_for_matching_new_build(monkeypatch):
    from pip_agent import recipes

    named = "polar class cutter recipe"
    description = recipes.CATALOG[named].description
    seen = []
    def rank(query, questions, key, *, timeout):
        choices = [q["instructions"][-1] for q in questions.values()]
        seen.append(description in choices)
        return [float(d == description) for d in choices], 23

    monkeypatch.setattr(recipes, "jev_scores", rank)
    assert recipes.recipe_search("A model of the WAGB 10", "", "test")[0] == [named, "waterline bow recipe"]
    assert named not in recipes.recipe_search("A polar research ship", "", "test")[0]
    assert named not in recipes.recipe_search("Polar Starfish", "", "test")[0]
    assert named not in recipes.recipe_search("Repaint Polar Star", "0 Existing ship", "test")[0]
    assert seen == [True, False, False, False]


def test_recipe_rejects_a_worked_example_with_an_unavailable_include(tmp_path):
    from pip_agent import recipes

    (tmp_path / "layout.py").write_text('# include: missing recipe\n"""A checked arrangement."""\n')
    with pytest.raises(ValueError, match="definitions-only recipe named missing recipe"):
        recipes.discover_recipes(tmp_path)


def test_large_recipe_catalogue_caps_suggestions_and_keeps_an_exact_blueprint(monkeypatch):
    from pip_agent import recipes

    named = "polar class cutter recipe"
    library = {name: recipes.CATALOG[name] for name in (named, "waterline bow recipe")}
    for i in range(200):
        library[f"detail {i}"] = recipes.Recipe(f"Detail number {i}", "")
    monkeypatch.setattr(recipes, "CATALOG", library)
    def rank(query, questions, key, *, timeout):
        return [0.9 if q["instructions"][-1].startswith("Detail number") else 0.0
                for q in questions.values()], 2000
    monkeypatch.setattr(recipes, "jev_scores", rank)
    assert recipes.recipe_search("USCGC Polar Star", "", "test")[0] == [
        named, "detail 0", "detail 1", "detail 2", "waterline bow recipe"]
    assert recipes.recipe_search("Ocean-going freighter", "", "test")[0] == ["detail 0", "detail 1", "detail 2"]


def test_named_blueprint_reaches_builder_as_one_callable_interface(tmp_path):
    from pip_agent import recipes

    client = FakeClient([reply(stop_reason="refusal")])
    start_build("USCGC Polar Star in sea ice", tmp_path / "run",
                Options(method="lean-v2", pip_recovery=True, examples=False, jev_key=""),
                client=client, workbench=bench(World(tmp_path / "world")))
    first = state_text(client.requests[0])
    assert "# include: polar class cutter recipe" in first
    assert "# include: polar class cutter recipe\npolar_class_display(0, 0, 0," in first
    assert recipes.CATALOG["polar class cutter recipe"].interface in first
    assert recipes.CATALOG["waterline bow recipe"].interface not in first
    assert "number = (" not in first


@pytest.mark.parametrize("text,photo", [("", False), ("Keep the trim red.\nCheck the joint.", False),
                                        ("", True), ("Use this angle.", True)])
def test_pip_validates_mixed_geometry_without_a_recipe_and_keeps_the_base(tmp_path, text, photo):
    from pip_agent.kit import to_ldraw
    from src.utils.pip_source_model import read_source_build

    world = World(tmp_path / "world", assembly=True)
    workbench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    script = """module("Base")
place("3020", 0, 0, 0, 0)
module("Trim")
place("3005", 4, 0, 0, 0)
place("3024", 4, 2, 2, 0)"""
    original = workbench.runner.run(script).build
    report = workbench.checker.check(original)
    assert report.overlap_pairs and report.floating_groups
    guided = bool(text or photo)
    picture = tmp_path / "trim.png"
    Image.new("RGB", (16, 16), "red").save(picture)
    client = FakeClient([reply(tool_use("finish", title="Trim", summary="Checked"))] if guided else [])
    directory = tmp_path / "run"
    result = start_build("Repair this draft", directory,
                         Options(method="lean-v2", pip_recovery=True, examples=False, jev_key="",
                                 validation_sections=frozenset({"Base"}), validation_guidance=text),
                         references=[picture] if photo else [],
                         client=client, workbench=workbench, script=script, edit_source=to_ldraw(original))
    assert result.status == "published" and len(client.requests) == int(guided)
    if guided:
        content = client.requests[0]["messages"][0]["content"]
        assert text in content[int(photo)]["text"]
        assert (content[0]["type"] == "image") == photo
    session = Session.load(directory)
    assert "attached diorama details recipe" not in session.meta.get("active_recipes", ())
    exported = read_source_build((directory / result.published["path"] / "model.ldr").read_text(), 10)
    assert original.placements[0] in exported.placements
    assert len(exported.placements) == 3 and workbench.checker.check(exported).plan


@pytest.mark.parametrize("stop_reason", ["round limit reached", "time limit reached"])
def test_new_pip_build_checks_a_local_repair_when_it_stops(tmp_path, monkeypatch, stop_reason):
    from pip_agent import lean
    from pip_agent.kit import to_ldraw
    from src.utils.pip_source_model import read_source_build

    world = World(tmp_path / "world", assembly=True)
    workbench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    script = 'place("3020", 0, 0, 0, 0)\nplace("3024", 4, 1, 2, 0)'
    client = FakeClient([reply(tool_use("build", code=script))])
    timed_out = stop_reason == "time limit reached"
    if timed_out:
        clock = SimpleNamespace(monotonic=lambda: float("inf") if client.requests else 0)
        monkeypatch.setattr(lean, "time", clock)
    directory = tmp_path / "run"
    result = start_build("Build a pedestal", directory,
                         Options(method="lean-v2", max_steps=2 if timed_out else 1,
                                 max_seconds=30 if timed_out else None, pip_recovery=True, examples=False, jev_key=""),
                         client=client, workbench=workbench)
    assert result.status == "draft" and result.reason == stop_reason and result.steps == 1
    output = directory / result.published["path"]
    actual = read_source_build((output / "model.ldr").read_text(), 10)
    regenerated = workbench.runner.run((output / "build.py").read_text()).build
    assert to_ldraw(actual) == to_ldraw(regenerated)
    assert workbench.checker.check(actual).plan and len(actual.placements) == 2


def test_new_pip_build_keeps_its_unverified_draft_after_a_script_failure(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    workbench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    script = 'place("3020", 0, 0, 0, 0)\nplace("3024", 4, 10, 0, 0)'
    client = FakeClient([
        reply(tool_use("build", code=script)),
        reply(tool_use("patch", edits=[{"old": "4, 10, 0, 0", "new": "missing_height, 10, 0, 0"}])),
    ])
    directory = tmp_path / "run"
    result = start_build("Build a pedestal", directory,
                         Options(method="lean-v2", max_steps=2, pip_recovery=True, examples=False, jev_key=""),
                         client=client, workbench=workbench)

    assert result.status == "failed" and result.published is None
    archive = directory / result.rejected
    report = json.loads((archive / "verification.json").read_text())
    assert report["parts"] == 2 and not report["passed"]
    assert report["errors"][0]["kind"] == "separate"
    assert Session.load(directory).script == script
    assert (archive / "model.ldr").is_file()


@pytest.mark.parametrize("invalid", ["place('3020', 0, 0, 0, missing_height)", "pass"])
def test_pip_rejects_a_broken_patch_and_applies_the_next_to_the_previous_model(tmp_path, invalid):
    script = "place('3020', 0, 0, 0, 0)"
    addition = "\nplace('3024', 4, 1, 1, 0)"
    result, client, session, _ = run(tmp_path, [
        reply(tool_use("build", code=script)),
        reply(tool_use("patch", edits=[{"old": script, "new": invalid}])),
        reply(tool_use("patch", edits=[{"old": script, "new": script + addition}])),
    ], options=Options(method="lean-v2", max_steps=3, pip_recovery=True, examples=False, jev_key=""))

    request = client.requests[2]
    assert "Current build script (revision 1)" in state_text(request)
    assert "Retry against the current script" in state_text(request)
    assert len(pictures(request)) == 3
    assert result.status == "draft" and result.published["parts"] == 2
    assert session.meta["revision"] == 2 and session.script == script + addition


def test_pip_repairs_the_retained_geometry_if_the_last_patch_breaks_the_script(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    workbench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    script = 'place("3020", 0, 0, 0, 0)\nplace("3024", 4, 1, 2, 0)'
    client = FakeClient([
        reply(tool_use("build", code=script)),
        reply(tool_use("patch", edits=[{"old": "4, 1, 2, 0", "new": "missing_color, 1, 2, 0"}])),
    ])
    directory = tmp_path / "run"
    result = start_build("Build a pedestal", directory,
                         Options(method="lean-v2", max_steps=2, pip_recovery=True, examples=False, jev_key=""),
                         client=client, workbench=workbench)
    assert result.status == "draft" and result.published["parts"] == 2
    report = json.loads((directory / result.published["path"] / "report.json").read_text())
    assert report["ok"]


def test_validation_publishes_a_passing_patch_on_the_last_round(tmp_path):
    from pip_agent.kit import to_ldraw

    world = World(tmp_path / "world", assembly=True)
    workbench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    script = 'place("3020", 0, 0, 0, 0)\nplace("3024", 4, 9, 0, 0)'
    original = workbench.runner.run(script).build
    assert [issue.kind for issue in workbench.checker.check(original).errors] == ["separate"]
    corrected = script.replace("4, 9, 0, 0", "4, 1, 1, 0")
    client = FakeClient([reply(tool_use("build", code=corrected))])
    result = start_build("Repair the draft", tmp_path / "run",
                         Options(method="lean-v2", pip_recovery=True, max_steps=1, examples=False,
                                 jev_key="", validation_sections=frozenset()), client=client,
                         workbench=workbench, script=script, edit_source=to_ldraw(original))
    assert result.status == "published" and result.steps == 1 and len(client.requests) == 1


def test_named_starter_remains_available_after_a_failed_first_construction(tmp_path):
    from pip_agent import recipes

    broken = "place('3001', 'Red', 0, 0, 0)\nplace('3001', 'Red', 0, 9, 0)"
    client = FakeClient([reply(tool_use("build", code=broken)), reply(stop_reason="refusal")])
    start_build("A grey pigeon driving a supercar", tmp_path / "run",
                Options(method="lean-v2", pip_recovery=True, max_steps=2, jev_key=""),
                client=client, workbench=bench(World(tmp_path / "world")))
    starter = recipes.CATALOG["bird driver recipe"].starter
    assert all(starter in state_text(request) for request in client.requests)
    assert broken in state_text(client.requests[1])


def test_new_pip_checks_the_matching_named_variant_before_its_first_round(tmp_path, monkeypatch):
    from pip_agent import recipes
    world = World(tmp_path / "world")
    name = "test cabin recipe"
    monkeypatch.setattr(recipes, "CATALOG", {name: recipes.Recipe(
        "Build a named cabin", 'def cabin():\n    ' + CABIN.replace('\n', '\n    '),
        interface="cabin()", subjects=("alpine cabin",), starter="cabin()", starter_cues=("red roof",))})
    client = FakeClient([
        reply({"type": "text", "text": "Change the upper course from blue to the requested red."}),
        reply(tool_use("patch", edits=[{"old": '"Sand_Blue"', "new": '"Red"'}])),
        reply(tool_use("finish", title="Alpine cabin", summary="Red roof cabin.")),
    ])
    result = start_build("Alpine cabin with a red roof", tmp_path / "run",
                         Options(method="lean-v2", pip_recovery=True, max_parts=None, max_steps=1, jev_key=""),
                         client=client, workbench=bench(world))
    first, patch, final = client.requests
    assert "Current build script" in state_text(patch) and '"Sand_Blue"' in state_text(patch)
    assert '"Red"' in Session.load(tmp_path / "run").script
    assert "upper course" in state_text(final)
    assert pictures(final) and "Review the rendered" in final["system"]
    assert [tool["name"] for tool in final["tools"]] == ["finish"]
    assert [tool["name"] for tool in patch["tools"]] == ["patch"]
    assert "upper course" in state_text(patch)
    assert result.status == "published" and result.reason == "finished"
    assert recipes.matched_starter([name], "Alpine cabin with a blue roof") is None


def test_inventory_sessions_protect_request_and_reference_colors(tmp_path):
    world = World(tmp_path / "world")
    workbench = bench(world)
    inventory = "part_id,color_id,max_quantity\n3024,4,10\n3024,71,10\n"
    options = Options(method="lean-v2", pip_recovery=True, inventory_csv=inventory, jev_key="")

    def client():
        return FakeClient([reply(stop_reason="refusal")])

    run = tmp_path / "run"
    start_build("A red box", run, options, client=client(), workbench=workbench)
    assert Session.load(run).meta["settings"]["inventory_protected_colors"] == [4]
    continue_build("Give it a gray handle", run, options, client=client(), workbench=workbench)
    assert {4, 71} <= set(Session.load(run).meta["settings"]["inventory_protected_colors"])

    photo = tmp_path / "box.png"
    Image.new("RGB", (8, 8), "red").save(photo)
    start_build("A box like this", tmp_path / "photo", options, reference=photo, client=client(), workbench=workbench)
    protected = Session.load(tmp_path / "photo").meta["settings"]["inventory_protected_colors"]
    assert set(protected) == set(world.library.colors())


def test_new_set_car_cannot_finish_with_just_its_starting_chassis(tmp_path, monkeypatch):
    from pip_agent import app
    from pip_agent.set_vehicle import SetChassis

    monkeypatch.setattr(app, "set_chassis", lambda *_: SetChassis(CABIN, "Complete this chassis.", 25))
    client = FakeClient([reply(tool_use("finish", title="Car", summary="Done."))])
    client.model = app.SOL
    options = Options(model=app.SOL, method="lean-v2", max_steps=1, pip_recovery=True, jev_key="",
                      inventory_csv="part_id,color_id,max_quantity\n3001,4,50\n")
    result = start_build("20 cm wide off road car", tmp_path / "run", options,
                         client=client, workbench=bench(World(tmp_path / "world")))
    assert result.published is None
    assert result.status == "failed"
    session = Session.load(tmp_path / "run")
    assert session.meta["set_chassis_width_studs"] == 25
    assert any("Complete this chassis." in b.get("text", "") for b in session.meta["lean"]["brief"])


def test_set_car_rechecks_last_complete_body_after_failed_polish(tmp_path, monkeypatch):
    from pip_agent import app
    from pip_agent.set_vehicle import SetChassis

    floor = 'place("3001", 4, 0, 0, 0)'
    body = floor + '\nfor y in (3, 6, 9):\n    place("3001", 4, 0, y, 0)'
    monkeypatch.setattr(app, "set_chassis", lambda *_: SetChassis(floor, "Add the car body", 4))
    client = FakeClient([reply(tool_use("build", code=body)), reply({"type": "text", "text": "Add a grille."}),
                         reply(tool_use("patch", edits=[{"old": floor, "new": "bad("}]))])
    client.model = app.SOL
    settings = Options(model=app.SOL, method="lean-v2", max_steps=2, pip_recovery=True, jev_key="",
                       inventory_csv="part_id,color_id,max_quantity\n3001,4,10\n")
    result = start_build("20 cm wide off road car", tmp_path / "run", settings,
                         client=client, workbench=bench(World(tmp_path / "world")))
    assert result.status == "published"
    folder = tmp_path / "run" / result.published["path"]
    assert (folder / "build.py").read_text().strip() == body
    assert json.loads((folder / "report.json").read_text())["parts"] == 4


def test_visual_confirmation_publishes_checked_set_car_and_records_its_cost(tmp_path, monkeypatch):
    from pip_agent import app
    from pip_agent.set_vehicle import SetChassis

    floor = 'place("3001", 4, 0, 0, 0)'
    body = floor + '\nfor y in (3, 6, 9):\n    place("3001", 4, 0, y, 0)'
    monkeypatch.setattr(app, "set_chassis", lambda *_: SetChassis(floor, "Add the body", 4))
    client = FakeClient([reply(tool_use("build", code=body)), reply({"type": "text", "text": "READY"})])
    client.model = app.SOL
    options = Options(model=app.SOL, method="lean-v2", max_steps=3, pip_recovery=True, jev_key="",
                      inventory_csv="part_id,color_id,max_quantity\n3001,4,10\n")
    query = "Build a 20 cm wide rock crawler"
    result = start_build(query, tmp_path / "run", options, client=client, workbench=bench(World(tmp_path / "world")))
    assert result.status == "published"
    assert result.published["set_chassis"]
    session = Session.load(tmp_path / "run")
    assert [u.get("purpose") for u in session.meta["usage"]] == [None, "visual design review"]
    assert session.meta["set_chassis_request"] == query
    assert_vehicle_review(client.requests[1])


def assert_vehicle_review(request):
    assert "sideways-mounted" in request["system"]
    assert len(pictures(request)) == 4
    assert "front (-Z), side (+X), top, perspective" in state_text(request)
    assert all(image["source"]["type"] == "base64" for image in pictures(request))


@pytest.mark.parametrize("fail_angles", [False, True])
def test_vehicle_review_uses_one_call_and_keeps_the_original_when_angles_fail(tmp_path, fail_angles):
    from pip_agent.pip_routing import SOL
    from pip_agent.render import RenderError

    class VehicleRenderer(FakeRenderer):
        def render(self, model, out_dir, views, bounds, **kwargs):
            if kwargs.get("elevation") == 0 and fail_angles:
                raise RenderError("Side view unavailable")
            return super().render(model, out_dir, views, bounds, **kwargs)

    world = World(tmp_path / "world")
    renderer = VehicleRenderer()
    workbench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=renderer)
    client = FakeClient([
        reply(tool_use("build", code="place('3001', 'Red', 0, 0, 0)", notes="Hull.")),
        reply({"type": "text", "text": "READY"}),
        reply(tool_use("finish", title="Boat", summary="Small hull.")),
    ])
    client.model = SOL
    result = start_build("A small red boat", tmp_path / "run",
                         Options(method="lean-v2", model=SOL, pip_recovery=True, examples=False, jev_key=""),
                         client=client, workbench=workbench)
    assert result.status == "published"
    _, review, finish = client.requests
    assert not review["tools"]
    if fail_angles:
        assert pictures(review) == pictures(finish)[:1]
    else:
        assert_vehicle_review(review)
        assert [c["views"] for c in renderer.calls if c["elevation"] == 0] == [["front", "right", "top"]]


@pytest.mark.parametrize("braced", [False, True])
def test_pip_publishes_tipping_risk_without_blocking_delivery(tmp_path, braced):
    code = "place('3005', 'Red', 0, 0, 0)\nplace('3001', 'Red', 0, 3, 0)"
    if braced:
        code += "\nplace('3005', 'Red', 3, 0, 0)"
    result, _, _, _ = run(tmp_path, [
        reply(tool_use("build", code=code, notes="Overhang.")),
        reply(tool_use("finish", title="Overhang", summary="A display.")),
    ], options=Options(method="lean-v2", pip_recovery=True, examples=False, jev_key=""))
    assert result.status == "published"
    published = tmp_path / "run" / result.published["path"]
    report = json.loads((published / "report.json").read_text())
    assert report["ok"] and report["gravity"]["simulated_seconds"] == 5
    assert ("0 !BRICKBUILDER TIPPING_RISK" in (published / "model.ldr").read_text()) == (not braced)


@pytest.mark.parametrize("height, expected", [(2, "published"), (99, "failed")])
def test_pip_rechecks_changed_edit_after_last_round_without_moving_source(tmp_path, height, expected):
    from pip_agent.edit_review import placements
    from pip_agent.kit import to_ldraw
    from src.utils.pip_source_model import read_source_build

    world = World(tmp_path / "world", assembly=True)
    bench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    source = 'place("3020", 0, 0, 0, 0)'
    script = source + f'\nplace("3024", 4, 1, {height}, 0)'
    client = FakeClient([reply(tool_use("build", code=script))])
    directory = tmp_path / "run"
    result = start_build("Add a red plate", directory,
                         Options(method="lean-v2", max_steps=1, verify_edit=True, pip_recovery=True,
                                 examples=False, jev_key=""), client=client, workbench=bench, script=source)
    assert len(client.requests) == 1
    assert result.status == expected
    if expected == "failed":
        assert result.rejected and not result.published
        return
    output = directory / result.published["path"]
    assert placements(directory / "edit-source.ldr") < placements(output / "model.ldr")
    actual = read_source_build((output / "model.ldr").read_text(), 10)
    replay = bench.runner.run((output / "build.py").read_text()).build
    assert to_ldraw(actual) == to_ldraw(replay)
    assert bench.checker.check(actual).plan and len(actual.placements) == 2


def test_unchanged_edit_gets_feedback_before_finish(tmp_path):
    same = reply(tool_use("build", code="# renamed only\n" + CABIN))
    changed = reply(tool_use("build", code=CABIN.replace("Sand_Blue", "Red")))
    result, client = run_edit(tmp_path, "Make the walls red", [same, changed], 2)
    assert "matches the starting model" in state_text(client.requests[1])
    assert "of 500 pieces" in state_text(client.requests[1])
    assert {tool["name"] for tool in client.requests[1]["tools"]} == {"build", "patch"}
    assert result.status == "published"


@pytest.mark.parametrize("limit", [2, 3])
def test_pip_can_only_bridge_a_retained_piece_within_the_part_limit(tmp_path, limit):
    from pip_agent.edit_review import placements

    world = World(tmp_path / "world", assembly=True)
    workbench = Workbench.open({**world.settings(), "max_parts": limit}, runner=InlineRunner(world), renderer=FakeRenderer())
    source = 'place("3024", 4, 1, 2, 0)'
    # Same repairable gap as above, but this time the loose piece belongs to the source.
    script = 'place("3020", 0, 0, 0, 0)\n' + source
    client = FakeClient([reply(tool_use("build", code=script))])
    result = start_build("Add a base", tmp_path / "run",
                         Options(method="lean-v2", max_parts=limit, max_steps=1, verify_edit=True, pip_recovery=True,
                                 examples=False, jev_key=""), client=client, workbench=workbench, script=source)
    if limit == 2:
        assert result.status == "failed" and not result.published
        assert Session.load(tmp_path / "run").script == script
    else:
        assert result.status == "published" and result.published["parts"] == 3
        directory = tmp_path / "run"
        assert placements(directory / "edit-source.ldr") < placements(directory / result.published["path"] / "model.ldr")


def test_sequence_feedback_excludes_unplaced_pieces_as_supports(tmp_path, monkeypatch):
    from pip_agent.checks import Issue

    world = World(tmp_path / "world", assembly=True)
    workbench = bench(world)
    check = workbench.checker.check

    def blocked_floor(build):
        report = check(build)
        report.errors = [Issue("sequence", "No connected order", (1, 2))]
        report.unplaced = (1, 2)
        return report

    monkeypatch.setattr(workbench.checker, "check", blocked_floor)
    source = ('place("3020", 4, 0, 0, 0)\nmodule("Floor")\n'
              'place("3024", 4, 1, 7, 0)\nplace("3024", 4, 1, 13, 0)')
    client = FakeClient([reply(tool_use("patch", edits=[{"old": "missing", "new": "unused"}]))])
    start_build("Support the floor", tmp_path / "run", Options(method="lean-v2", pip_recovery=True, max_steps=1,
                verify_edit=True), workbench=workbench, script=source, client=client)
    request = state_text(client.requests[0])
    assert "2 pieces remain unplaced" in request and "smooth tiles" in request
    assert "#1 above stud" in request and "gap 6 plates" in request
    assert "#2 above stud" not in request


def test_pinned_pylon_rebuild_needs_matching_request_and_source():
    from pip_agent.recipes import PINNED_PYLON, pylon_rebuild

    source = "0 // Yellow mast\n0 // Outer stay\n0 // Horizontal outrigger"
    request = "Rebuild single stadium pylon with mast and pin braces, 5-12-13 and 6-8-10."
    assert PINNED_PYLON in recipe_search(request, source, "")[0]
    assert "pinned_pylon()" in pylon_rebuild(request, source)
    assert pylon_rebuild(request.replace("5-12-13", "3-4-5"), source) is None
    assert pylon_rebuild(request, "0 // Stadium seating") is None
    assert pylon_rebuild("Paint the pylon mast blue", source) is None
    assert PINNED_PYLON not in recipe_search("Paint the pylon mast blue", source, "")[0]


@pytest.mark.parametrize("approved", [True, False])
def test_failed_standalone_pylon_rebuild_requires_delivery_review(tmp_path, monkeypatch, approved):
    from pip_agent import recipes

    source = ('module("Mast")\nplace("3020", 4, 0, 0, 0)\n'
              'module("Outrigger")\nplace("3024", 4, 0, 1, 0)\n'
              'module("Outer stay")\nplace("3024", 4, 0, 25, 0)')
    monkeypatch.setitem(recipes.CATALOG, recipes.PINNED_PYLON, recipes.Recipe(
        "Pinned pylon", 'def truss():\n    place("3004", 4, 0, 0, 0)', interface="truss()", starter="truss()"))
    replies = ([reply(tool_use("finish", title="Pylon", summary="Reviewed."))] if approved else [
        reply({"type": "text", "text": "The outer brace is missing."}),
        reply(tool_use("patch", edits=[{"old": "missing", "new": "unused"}])),
    ])
    client = FakeClient(replies)
    result = start_build("Rebuild single pylon, mast and stays with 5-12-13 and 6-8-10 pin joints.",
                         tmp_path / "run", Options(method="lean-v2", pip_recovery=True, verify_edit=True,
                                                  max_parts=110, max_steps=1, examples=False, jev_key=""),
                         client=client, workbench=bench(World(tmp_path / "world", assembly=True)), script=source)
    assert "Review the rendered" in client.requests[0]["system"]
    assert (result.status == "published") is approved
    assert bool(result.rejected) is not approved


def test_small_inventory_presents_each_lot_and_reviews_actual_parts(tmp_path):
    from pip_agent.pip_routing import SOL

    world = World(tmp_path / "world")
    inventory = "part_id,color_id,max_quantity\n3001,4,3\n3001,15,1\n3039,71,2\n"
    workbench = Workbench.open({**world.settings(), "inventory_csv": inventory},
                               runner=InlineRunner(world), renderer=FakeRenderer())
    client = FakeClient([
        reply(tool_use("build", code="place('3001',4,0,0,0)", notes="Red brick.")),
        reply({"type": "text", "text": "READY"}),
        reply(tool_use("finish", title="Brick", summary="Red brick.")),
    ])
    client.model = SOL
    result = start_build("A red brick", tmp_path / "run",
                         Options(model=SOL, method="lean-v2", pip_recovery=True, inventory_csv=inventory, jev_key=""),
                         client=client, workbench=workbench)
    assert result.status == "published"
    first, review, _ = client.requests
    assert "3001 4 Red x3" in first["system"] and "3001 15 White x1" in first["system"]
    assert "3039 71 Light_Bluish_Grey x2" in first["system"] and "low:" in first["system"]
    assert "# Helpers" not in first["system"] and "80683" not in first["system"]
    assert "7 more rounds" in state_text(first)
    assert "miniature sculpture" in str(first["messages"])
    assert "Actual part counts: {'3001.dat': 1}" in str(review["messages"])


@pytest.mark.parametrize("kind", ["full", "small", "photo", "road"])
def test_inventory_budget_and_round_scope(tmp_path, monkeypatch, kind):
    from pip_agent import app

    world = World(tmp_path / "world")
    inventory = None if kind == "full" else "part_id,color_id,max_quantity\n3001,4,3\n"
    workbench = Workbench.open({**world.settings(), "inventory_csv": inventory},
                               runner=InlineRunner(world), renderer=FakeRenderer())
    captured = []
    original = app._agent

    def capture(options, *args, **kwargs):
        captured.append((options.budget_usd, options.max_steps))
        return original(options, *args, **kwargs)

    monkeypatch.setattr(app, "_agent", capture)
    photo = None
    if kind == "photo":
        photo = tmp_path / "reference.png"
        Image.new("RGB", (8, 8), "red").save(photo)
    for index, budget in enumerate((float("inf"), 0.17)):
        client = FakeClient([reply(stop_reason="refusal")])
        client.model = app.SOL
        start_build("A car" if kind == "road" else "A sculpture", tmp_path / str(index),
                    Options(model=app.SOL, method="lean-v2", pip_recovery=True, inventory_csv=inventory, jev_key="",
                            budget_usd=budget, max_steps=2), reference=photo,
                    client=client, workbench=workbench)
    assert captured == [(0.30 if kind == "small" else float("inf"), 2), (0.17, 2)]


def test_small_inventory_limit_counts_colors_separately():
    from pip_agent.small_inventory import MAX_LOTS, fits

    for count in (MAX_LOTS, MAX_LOTS + 1):
        palette = SimpleNamespace(part_ids=lambda: ["single"], colors_for=lambda part: list(range(count)))
        assert fits(palette) == (count == MAX_LOTS)


def test_premium_reviews_actual_views_and_retrieves_the_set_and_its_components(tmp_path):
    options = Options(premium=True, method="lean-v2", model="claude-opus-5-6", pip_recovery=True,
                      max_parts=None, max_seconds=1, budget_usd=0.01)
    resolved = options.resolved("lean-v2")
    assert (resolved.max_steps, resolved.effort, resolved.max_seconds) == (16, "medium", None)
    assert resolved.budget_usd == float("inf")
    rounds = three_rounds()
    rounds.insert(1, reply({"type": "text", "text": "Raise the walls by one course."}))
    result, client, session, _ = run(tmp_path, rounds, options=options)
    assert result.status == "published"
    assert client.requests[0]["max_tokens"] == 48000
    assert not client.requests[1]["tools"] and pictures(client.requests[1])
    assert session.meta["design_review"]["feedback"] == "Raise the walls by one course."
    assert any("Raise the walls" in block.get("text", "") for block in client.requests[2]["messages"][0]["content"])
    references = session.meta["example_selection"]["presented"]
    assert len(references) >= 2 and all(item["id"].startswith("premium/5766-1/") for item in references)
    assert any(item["id"].endswith("/model") for item in references)


def test_premium_bridge_references_and_cables_respect_customer_limits(tmp_path):
    from pip_agent.app import save_reference
    from pip_agent.premium import add_references, with_cables
    for limit in (None, 100):
        session = Session.create(tmp_path / str(limit), system="", tools=[], model="claude-opus-5-6", settings={})
        blocks = []
        add_references(session, "Golden Gate Bridge", blocks, None, save_reference, limit, tmp_path)
        if limit:
            assert not session.meta["settings"].get("suspension_span")
            assert "mainlines" not in session.meta["system"]
        else:
            assert session.meta["settings"]["suspension_span"]
            assert len(session.meta["example_selection"]["presented"]) == 10
            assert len([block for block in blocks if block["type"] == "image"]) == 5
    code = with_cables("mainlines(44)")
    assert with_cables(code) == code
    assert code.count("def mainlines(") == 1


def test_premium_catalogue_attribution_and_script_sizes():
    from pip_agent.examples import entries, load
    from pip_agent.premium import REFERENCES
    for entry in entries(REFERENCES):
        example = load(entry.id, REFERENCES)
        assert entry.chars == len(example.script)
        assert example.author and example.licence and example.source
        assert entry.parts == len(example.script.strip().splitlines())
