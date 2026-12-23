"""Premium can grow a model against its real host without publishing an unfinished stage."""
import pytest

from pip_agent.app import Options, Workbench, start_build
from pip_agent.premium_sections import SectionPlan
from pip_agent.session import Session
from pip_agent.tools import ToolError
from pip_agent_support import FakeClient, FakeRenderer, InlineRunner, World, reply, tool_use

BASE = 'module("plinth")\nplace("3001", "Red", 0, 0, 0)'
TOP = 'module("roof")\nplace("3001", "Red", 0, 3, 0)'
LOOSE = TOP.replace(", 3,", ", 9,")
STACK = BASE + "\n# Pip section 2\n" + TOP
PLAN = reply(tool_use("plan_sections", design="Two courses", sections=["Plinth", "Roof"]))
FIRST = reply(tool_use("assemble", code=BASE, notes="Studs at height three"))
READY = reply({"type": "text", "text": "READY"})
FINISH = reply(tool_use("finish", title="Tower", summary="Stacked courses."))


def run(tmp_path, replies, *, premium=True):
    world = World(tmp_path / "world", assembly=True)
    bench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    options = Options(premium=premium, model="claude-opus-5-6", method="lean-v2", pip_recovery=True,
                      max_parts=None, examples=False)
    client = FakeClient(replies)
    result = start_build("Two red courses", tmp_path / "run", options, workbench=bench, client=client)
    return result, Session.load(tmp_path / "run"), client.requests


def names(request):
    return {tool["name"] for tool in request["tools"]}


def test_plan_uses_mounted_checks_and_saves_handoff_through_research(tmp_path):
    result, session, requests = run(tmp_path, [
        PLAN, FIRST, reply(tool_use("look_up", parts=["3001"], notes="Facts")),
        reply(tool_use("assemble", code=LOOSE, notes="fix the roof")),
        reply(tool_use("patch", edits=[{"old": ", 9,", "new": ", 3,"}], notes="done")), READY, FINISH,
    ])
    assert result.status == "published"
    assert {r["revision"] for r in session.meta["section_plan"]["accepted"]} == {1, 3}
    assert session.script.strip() == STACK
    assert "plan_sections" in names(requests[0]) and "assemble" not in names(requests[0])
    assert {"find_refs", "extract_ref", "assemble"} <= names(requests[1])
    assert not ({"finish", "patch", "build"} & names(requests[2]))
    assert "Studs at height three" in str(requests[3]["messages"])
    assert "[active] Roof" in str(requests[4]["messages"])
    assert {"patch", "assemble"} <= names(requests[4])
    assert not requests[5]["tools"] and "Two red courses" in str(requests[5]["messages"])
    assert "finish" in names(requests[6]) and "assemble" not in names(requests[6])


def test_retry_discards_failed_mount_edits_and_rejects_early_finish(tmp_path):
    result, session, requests = run(tmp_path, [
        PLAN, FIRST, FINISH, reply(tool_use("assemble", code=LOOSE)),
        reply(tool_use("patch", edits=[{"old": "Red", "new": "Blue", "replace_all": True}])),
        reply(tool_use("assemble", code="# no parts")), reply(tool_use("assemble", code=TOP)), READY, FINISH,
    ])
    assert result.status == "published"
    assert "Complete the active" in str(requests[3]["messages"])
    assert "Blue" in str(requests[5]["messages"])
    assert "added no pieces" in str(requests[6]["messages"])
    assert session.script.strip() == STACK
    assert len(session.meta["published"]) == 1


def test_patch_can_recover_a_script_error_without_overwriting_the_checked_host(tmp_path):
    broken = 'height = None\nresult = height[0]\n' + TOP
    result, session, requests = run(tmp_path, [
        PLAN, FIRST, reply(tool_use("assemble", code=broken)),
        reply(tool_use("patch", edits=[{"old": "height = None", "new": "height = []"}])),
        reply(tool_use("patch", edits=[{"old": "height = []", "new": "height = [3]"}])),
        READY, FINISH,
    ])
    assert result.status == "published"
    for i, expression in [(3, "height = None"), (4, "height = []")]:
        assert expression in str(requests[i]["messages"])
        assert {"patch", "assemble"} <= names(requests[i])
        assert "finish" not in names(requests[i])
    assert "unbuilt" not in session.meta["section_plan"]
    assert session.path("scripts/001.py").read_text().strip() == BASE
    assert "height = [3]" in session.script and session.script.strip().endswith(TOP)
    assert [a["revision"] for a in session.meta["section_plan"]["accepted"]] == [1, 2]


def test_replacement_after_script_failure_starts_from_the_clean_checkpoint(tmp_path):
    result, session, _ = run(tmp_path, [
        PLAN, FIRST, reply(tool_use("assemble", code="failed = 1 / 0")),
        reply(tool_use("assemble", code=TOP)), READY, FINISH,
    ])
    assert result.status == "published"
    assert session.script.strip() == STACK
    assert "unbuilt" not in session.meta["section_plan"]


def test_mount_only_repair_can_move_last_support_but_not_earlier_sections(tmp_path):
    plan = reply(tool_use("plan_sections", design="Stairs", sections=["Plinth", "Step", "Roof"]))
    step = TOP.replace("roof", "step")
    overhang = TOP.replace("0, 3, 0", "4, 6, 0")
    result, session, requests = run(tmp_path, [
        plan, FIRST, reply(tool_use("assemble", code=step)),
        reply(tool_use("assemble", code=overhang)),
        reply(tool_use("patch", edits=[{"old": "plinth", "new": "unrelated"}])),
        reply(tool_use("patch", edits=[{"old": "# Pip section 3", "new": ""}])),
        reply(tool_use("patch", edits=[{"old": "0, 3, 0", "new": "1, 3, 0"}])),
        READY, FINISH,
    ])
    assert result.status == "published"
    assert "preceding mount" in str(requests[5]["messages"])
    assert "section marker" in str(requests[6]["messages"])
    assert session.script.startswith(BASE)
    assert "1, 3, 0" in session.script
    assert "0, 3, 0" in session.path("scripts/002.py").read_text()


def test_section_and_nonadjacent_support_can_be_repaired_together(tmp_path):
    plan = reply(tool_use("plan_sections", design="Steps", sections=["Base", "Left", "Right"]))
    left = 'module("left")\nplace("3001", "Red", -2, 3, 0)'
    right = 'module("right")\nplace("3001", "Red", 5, 3, 0)'
    result, session, _ = run(tmp_path, [
        plan, FIRST, reply(tool_use("assemble", code=left)), reply(tool_use("assemble", code=right)),
        reply(tool_use("patch", edits=[{"old": "0, 0, 0", "new": "1, 0, 0"},
                                       {"old": "5, 3, 0", "new": "4, 3, 0"}])),
        READY, FINISH,
    ])
    assert result.status == "published"
    assert left in session.script and "4, 3, 0" in session.script
    assert session.path("scripts/001.py").read_text().strip() == BASE


def test_incomplete_plan_never_publishes_just_the_support(tmp_path):
    result, session, _ = run(tmp_path, [PLAN, FIRST] + [FINISH] * 14)
    assert result.status == "failed" and "incomplete" in result.reason
    assert not session.meta["published"] and session.meta["section_plan"]["accepted"][0]["parts"] == 1


def test_larger_plans_reserve_a_construction_and_repair_turn_per_extra_section(tmp_path):
    plan = reply(tool_use("plan_sections", design="Stairs", sections=list("abcde")))
    result, _, requests = run(tmp_path, [plan, FIRST] + [FINISH] * 18)
    assert result.status == "failed" and result.steps == 20
    assert "18 more rounds" in str(requests[1]["messages"])


def test_late_third_section_unlocks_one_bounded_extension_for_the_other_mounts(tmp_path):
    plan = reply(tool_use("plan_sections", design="Six levels", sections=list("abcdef")))
    roof = reply(tool_use("assemble", code=TOP))
    third = reply(tool_use("assemble", code=TOP.replace(", 3,", ", 6,")))
    result, session, requests = run(tmp_path, [plan, FIRST, roof, *([FINISH] * 14), third, *([FINISH] * 14)])
    assert "13 more rounds" in str(requests[18]["messages"])
    assert session.meta["section_plan"]["extra_rounds"] == 10
    assert result.status == "failed" and result.steps == 32
    assert len(session.meta["section_plan"]["accepted"]) == 3
    assert not session.meta["published"]


def test_research_requested_alongside_plan_and_assembly_runs_in_either_order(tmp_path):
    result, session, requests = run(tmp_path, [
        reply(PLAN.content[0], tool_use("look_up", "parts", parts=["3001"]),
              tool_use("test_component", "joint", fixture=BASE, code=TOP)),
        reply(tool_use("find_refs", "refs", queries=["suspension bridge cables"]), FIRST.content[0]),
        reply(tool_use("assemble", code=TOP)), READY, FINISH,
    ])
    assert result.status == "published" and result.steps == 4
    assert session.meta["research"]["trials"][0]["ok"]
    assert "Looked up 1 item" in str(requests[1]["messages"])
    assert "suspension span recipe" in str(requests[2]["messages"])
    assert "Studs at height three" in str(requests[2]["messages"])


@pytest.mark.parametrize("stages", [[], ["a"], ["a", " a "], ["a", ""], ["a", 1], ["a", "x" * 601], list("abcdefg")])
def test_bad_plan_never_starts(tmp_path, stages):
    session = Session.create(tmp_path, system="", tools=[], model="test", settings={})
    plan = SectionPlan(session)
    with pytest.raises(ToolError):
        plan.start({"design": "A", "sections": stages})
    assert not plan.pending


def test_no_section_tools_in_regular_generation(tmp_path):
    result, session, requests = run(tmp_path, [reply(tool_use("build", code=BASE)), FINISH], premium=False)
    assert result.status == "published" and "section_plan" not in session.meta
    assert all(not names(r) & {"plan_sections", "assemble"} for r in requests)


def test_extracted_technique_survives_plan_and_short_reply_does_not_advance(tmp_path):
    result, session, requests = run(tmp_path, [
        reply(tool_use("find_refs", queries=["suspension bridge cables"])),
        reply(tool_use("extract_ref", ids=["suspension span recipe"])), PLAN, FIRST,
        reply(tool_use("assemble", code=TOP), stop_reason="max_tokens"),
        reply(tool_use("assemble", code=TOP)), READY, FINISH,
    ])
    assert result.status == "published"
    first_section = requests[3]["messages"][0]["content"]
    assert "suspension span recipe is now available" in str(first_section)
    assert sum(block["type"] == "image" for block in first_section) == 2
    assert "No code ran" in str(requests[5]["messages"])
    assert [r["revision"] for r in session.meta["section_plan"]["accepted"]] == [1, 2]


def test_render_failure_cannot_advance_or_publish_a_section(tmp_path):
    session = Session.create(tmp_path, system="", tools=[], model="test", settings={})
    plan = SectionPlan(session)
    plan.start({"design": "Two courses", "sections": ["Plinth", "Roof"]})
    session.write_script(BASE)
    session.meta["built"] = {"ok": True, "parts": 1, "revision": 1}
    assert "render" in plan.accept(0, "needs a render")
    assert not plan.plan["accepted"]
    session.meta["rendered_revision"] = 1
    assert not plan.accept(0, "ready")
    session.save()
    restored = SectionPlan(Session.load(tmp_path))
    assert restored.pending and restored.checkpoint["notes"] == "ready"
    assert restored.candidate("assemble", {"code": TOP}) == STACK


def test_last_round_mount_still_gets_visual_refinement_and_delivery(tmp_path):
    critique = reply({"type": "text", "text": "Use a white roof."})
    revision = reply(tool_use("patch", edits=[{"old": TOP, "new": TOP.replace("Red", "White")}]))
    attempts = [reply(tool_use("assemble", code=LOOSE))] * 13
    result, session, requests = run(tmp_path, [
        PLAN, FIRST, *attempts, reply(tool_use("assemble", code=TOP)), critique, revision, FINISH,
    ])
    assert result.status == "published" and result.steps == 18
    assert not requests[16]["tools"] and "Use a white roof." in str(requests[17]["messages"])
    assert 'White' in session.script and len(session.meta["section_plan"]["accepted"]) == 2
