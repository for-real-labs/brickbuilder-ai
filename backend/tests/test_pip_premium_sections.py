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
    assert session.script.strip() == BASE + "\n" + TOP
    assert "plan_sections" in names(requests[0]) and "assemble" not in names(requests[0])
    assert {"find_refs", "extract_ref", "assemble"} <= names(requests[1])
    assert not ({"finish", "patch", "build"} & names(requests[2]))
    assert "Studs at height three" in str(requests[3]["messages"])
    assert "[active] Roof" in str(requests[4]["messages"])
    assert {"patch", "assemble"} <= names(requests[4])
    assert not requests[5]["tools"] and "Two red courses" in str(requests[5]["messages"])
    assert "finish" in names(requests[6]) and "assemble" not in names(requests[6])


def test_retry_replaces_failed_candidate_and_rejects_host_edits_and_early_finish(tmp_path):
    result, session, requests = run(tmp_path, [
        PLAN, FIRST, FINISH, reply(tool_use("assemble", code=LOOSE)),
        reply(tool_use("patch", edits=[{"old": "plinth", "new": "bad"}])),
        reply(tool_use("assemble", code="# no parts")), reply(tool_use("assemble", code=TOP)), READY, FINISH,
    ])
    assert result.status == "published"
    assert "Complete the active" in str(requests[3]["messages"])
    assert "was not found" in str(requests[5]["messages"])
    assert "added no pieces" in str(requests[6]["messages"])
    assert session.script.strip() == BASE + "\n" + TOP
    assert len(session.meta["published"]) == 1


def test_incomplete_plan_never_publishes_just_the_support(tmp_path):
    result, session, _ = run(tmp_path, [PLAN, FIRST] + [FINISH] * 14)
    assert result.status == "failed" and "incomplete" in result.reason
    assert not session.meta["published"] and session.meta["section_plan"]["accepted"][0]["parts"] == 1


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
    assert restored.candidate("assemble", {"code": TOP}) == BASE + "\n" + TOP
