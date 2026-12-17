import asyncio
import io
import json
import threading
import zipfile
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4
from unittest.mock import AsyncMock, Mock

import pytest
import psycopg
from fable_agent import app as fable_app
from fastapi import HTTPException, Response
from pydantic import ValidationError
from fastapi.testclient import TestClient
from src.api import app, building_agents, get_user_with_optional_auth
from src.requests import fableToBricks as fable
from src.requests import getGeneration as model_read
from src.requests import novaToBricks as nova
from src.utils.build_design_guidance import guided_build_prompt
from src.utils.building_agents import (FABLE_AGENTS, OFFERED_AGENTS, PIP_AGENT, PIP_MODELS, RETIRED_AGENTS,
                                       in_process_agent)
from src.utils.generation_budget import GenerationUsage, current_generation_usage
from src.utils.pip_drafts import DRAFT_ERROR

from test_billing_credits import MIGRATION, db, generate, owner, server, wallet
from test_apple_billing_database import migrate as migrate_billing
from fable_agent_support import CABIN, FakeClient, FakeRenderer, InlineRunner, World, reply, tool_use

ORIGINAL_READY = fable._ready
ACCOUNT = {"authenticated": True, "auth_method": "jwt", "user_email": "builder@example.test",
           "user_id": "builder"}
AGENT = "fable-gpt-6.1-sol"


@pytest.fixture(autouse=True)
def configured(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTROLOGY_ALLOWED_EMAILS", ACCOUNT["user_email"])
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-test")
    monkeypatch.setenv("FABLE_AGENT_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(fable, "_ready", lambda _: True)
    monkeypatch.setattr(fable, "handle_auth_and_tracking", Mock())
    monkeypatch.setattr(nova, "generation_storage", object())


def start_recorder(monkeypatch):
    create = AsyncMock(return_value="generation")
    monkeypatch.setattr(fable, "generation_storage", SimpleNamespace(create_generation=create))
    started = []

    def start(generation_id, work):
        started.append(generation_id)
        work.close()

    monkeypatch.setattr(fable, "start_generation_task", start)
    return create, started


def test_the_agents_are_listed_and_usable_only_on_the_shared_allowlist(monkeypatch):
    offered = asyncio.run(building_agents(None, Response(), ACCOUNT))
    assert offered["agents"] == ["nova", *OFFERED_AGENTS] and OFFERED_AGENTS[0] == "astrology"
    assert {"fable-claude-fable-5-2", "fable-gpt-6.2-sol", "fable-thorough-v2-gpt-6.2-sol", "fable-gpt-6.1-sol",
            "fable-lean-claude-fable-5-2", "fable-lean-low-claude-fable-5-2", "fable-lean-gpt-6.2-sol", PIP_AGENT,
            "fable-lean-v2-gpt-6.2-sol", "fable-lean-gpt-6.1-sol"} == set(FABLE_AGENTS)
    # Pip replaced Fable Lean v2: its builds still resolve, but it is not offered for new ones.
    assert PIP_AGENT in offered["agents"] and "fable-lean-v2-gpt-6.2-sol" not in offered["agents"]
    assert in_process_agent("fable-lean-v2-gpt-6.2-sol") == "fable-lean-v2-gpt-6.2-sol"
    assert offered["models"] == {PIP_AGENT: ["gpt-6.2-sol", "gpt-6.2-astra", "claude-opus-5-5", "claude-sonnet-5-5",
                                             "claude-fable-5-2"]}
    assert in_process_agent(AGENT) == AGENT and in_process_agent("nova") is None and in_process_agent(7) is None
    # The v2 agents can read example builds first; Generation settings show the switch only for them.
    assert offered["examples"] == ["fable-thorough-v2-gpt-6.2-sol", PIP_AGENT]

    # Off the allowlist an account cannot choose an agent or a model; it builds with Pip on its default
    # model, and example builds are offered to it.
    outsider = {**ACCOUNT, "user_email": "outsider@example.test"}
    assert asyncio.run(building_agents(None, Response(), outsider)) == {"agents": [PIP_AGENT], "models": {},
                                                                  "examples": [PIP_AGENT]}
    create, _ = start_recorder(monkeypatch)
    for identity in (outsider, {**ACCOUNT, "auth_method": "api_key"}, {**ACCOUNT, "is_anonymous": True}):
        for chosen in (dict(building_agent="nova"), dict(building_agent=AGENT), dict(building_agent="fable-gpt-6.2-sol"),
                       dict(building_agent=PIP_AGENT, agent_model="claude-opus-5-5")):
            with pytest.raises(HTTPException) as denied:
                asyncio.run(nova.nova_to_bricks(nova.NovaToBricksRequest(prompt="A boat", **chosen), identity))
            assert denied.value.status_code == 403, chosen
    create.assert_not_called()
    from src.utils.building_agents import open_to_everyone
    assert open_to_everyone(PIP_AGENT) and open_to_everyone(PIP_AGENT, "gpt-6.2-sol")
    assert not open_to_everyone(PIP_AGENT, "gpt-6.2-astra") and not open_to_everyone("fable-gpt-6.2-sol")
    with pytest.raises(ValidationError, match="Unknown building agent"):
        nova.NovaToBricksRequest(prompt="A boat", building_agent="fable-mystery")


@pytest.mark.parametrize(("enabled", "peer", "origin", "allowed"), [
    ("true", "127.0.0.1", "http://localhost:5173", True),
    ("false", "127.0.0.1", "http://localhost:5173", False),
    ("true", "192.0.2.1", "http://localhost:5173", False),
    ("true", "127.0.0.1", "https://example.test", False),
])
def test_guest_agent_settings_match_generation_access(monkeypatch, enabled, peer, origin, allowed):
    monkeypatch.setenv("BRICKBUILDER_LOCAL_PROVIDERS", enabled)
    monkeypatch.setattr(fable.auth, "LOCAL_DB_ENABLED", True)
    monkeypatch.setattr(fable.auth, "anonymous_window_calls", {})
    create, _ = start_recorder(monkeypatch)
    client = TestClient(app, base_url="http://localhost", client=(peer, 1000),
                        headers={"Origin": origin, "X-Guest-Session": "a" * 64})
    response = client.get("/generation-settings/building-agents")
    assert response.status_code == 200
    expected = asyncio.run(building_agents(None, Response(), ACCOUNT if allowed else {}))
    assert response.json() == expected
    for endpoint, choice in [("/pipModelCall", {"agent_model": "claude-sonnet-5-5"}),
                             ("/novaToBricks", {"building_agent": AGENT})]:
        response = client.post(endpoint, json={"prompt": "Build a boat", **choice})
        assert response.status_code == (200 if allowed else 403), response.text
    if allowed:
        assert create.await_count == 2
        assert create.await_args.kwargs["user_type"] == "anonymous"
    else:
        create.assert_not_called()


@pytest.mark.parametrize(("agent", "effort"), [
    ("fable-lean-low-claude-fable-5-2", "low"), ("fable-lean-claude-fable-5-2", "medium"),
    ("fable-lean-gpt-6.2-sol", "medium"), ("fable-thorough-v2-gpt-6.2-sol", "high"), ("fable-gpt-6.2-sol", "high"),
    ("fable-lean-v2-gpt-6.2-sol", "medium"),
    (AGENT, "high")])
def test_each_option_runs_its_own_model_method_and_effort(monkeypatch, agent, effort):
    seen = []

    def start_build(prompt, run_dir, options, **kwargs):
        seen.append(options.resolved(options.method))
        raise ValueError("stop before any model call")

    monkeypatch.setattr(fable, "start_build", start_build)
    variant = FABLE_AGENTS[agent]
    with pytest.raises(ValueError, match="stop before"):
        fable._run("A boat", variant, 300, None, None, "key", lambda kind, data: None)
    assert (seen[0].model, seen[0].method, seen[0].max_parts) == (variant.model, variant.method, 300)
    assert seen[0].effort == effort  # the option's own effort, or else the method's default
    assert seen[0].api_key == "key"


def test_all_parts_starts_fable_with_existing_billing_and_ownership(monkeypatch):
    create, started = start_recorder(monkeypatch)
    monkeypatch.setattr(nova, "_nova_service", Mock(side_effect=AssertionError("Wrong agent")))
    request = nova.NovaToBricksRequest(building_agent=AGENT, prompt="A boat under 70 pieces")
    response = asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert response.generation_id == "generation" and started == ["generation"]
    fields = create.await_args.kwargs
    assert fields["endpoint"] == "novaToBricks" and fields["model_3d"] == AGENT
    assert fields["user_id"] == ACCOUNT["user_id"] and fields["max_parts"] == 69
    assert fable.handle_auth_and_tracking.call_args.args[1] == "/novaToBricks"

    request = nova.NovaToBricksRequest(building_agent="fable-lean-claude-fable-5-2", prompt="A boat")
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert create.await_args.kwargs["max_parts"] is None


@pytest.mark.parametrize(("change", "status"), [
    ({"auth_mode": "native"}, 422),
    ({"billing_source": "personal"}, 422),
    ({"max_parts": 6000}, 422),
    ({"image_base64": "bm90IGFuIGltYWdl"}, 422),
    ({"parts_inventory": {"name": "My parts", "parts": [{"part_id": "3001", "color_id": 4, "quantity": 2}]}},
     422),
])
def test_requests_fable_cannot_serve_are_refused_before_anything_is_created(monkeypatch, change, status):
    create, _ = start_recorder(monkeypatch)
    request = nova.NovaToBricksRequest(building_agent=AGENT, prompt="A boat", **change)
    with pytest.raises(HTTPException) as refused:
        asyncio.run(fable.fable_to_bricks(request, ACCOUNT))
    assert refused.value.status_code == status
    create.assert_not_called()


def test_the_website_runs_scripts_only_under_a_separate_account(monkeypatch, tmp_path):
    from fable_agent.runner import Account, SandboxError

    (tmp_path / "LDConfig.ldr").write_text("0 colours\n")
    (tmp_path / "parts").mkdir()
    monkeypatch.setattr(fable, "_ready", ORIGINAL_READY)
    monkeypatch.setattr(fable, "find_leocad", lambda: "/usr/bin/leocad")
    monkeypatch.setattr(fable, "default_library_dir", lambda: tmp_path)
    monkeypatch.setattr(fable.auth, "LOCAL_DB_ENABLED", False)

    monkeypatch.setattr(fable, "script_account", lambda: Account("fable-sandbox", 990, 991, True))
    assert fable._ready() is True
    # Sharing the API's own account is refused on a hosted service, whatever else is installed.
    monkeypatch.setattr(fable, "script_account", lambda: Account("caller", 0, 0, False))
    assert fable._ready() is False
    create, _ = start_recorder(monkeypatch)
    with pytest.raises(HTTPException) as unavailable:
        asyncio.run(fable.fable_to_bricks(nova.NovaToBricksRequest(building_agent=AGENT, prompt="A boat"),
                                          ACCOUNT))
    assert unavailable.value.status_code == 503
    create.assert_not_called()

    def broken():
        raise SandboxError("The build-script account 'fable-sandbox' does not exist")

    monkeypatch.setattr(fable, "script_account", broken)
    assert fable._ready() is False
    # An offline local checkout has one user, the developer, and may run scripts as them.
    monkeypatch.setattr(fable, "script_account", lambda: Account("caller", 501, 20, False))
    monkeypatch.setattr(fable.auth, "LOCAL_DB_ENABLED", True)
    assert fable._ready() is True
    monkeypatch.setattr(fable, "find_leocad", lambda: None)
    assert fable._ready() is False
    assert fable._ready(software_rendering=True) is True


def test_a_rush_of_builds_is_refused_instead_of_queued_without_limit(monkeypatch):
    create, _ = start_recorder(monkeypatch)
    monkeypatch.setattr(fable, "_in_flight", fable.MAX_BUILDS + fable.MAX_WAITING)
    with pytest.raises(HTTPException) as busy:
        asyncio.run(fable.fable_to_bricks(nova.NovaToBricksRequest(building_agent=AGENT, prompt="A boat"),
                                          ACCOUNT))
    assert busy.value.status_code == 503 and "busy" in busy.value.detail
    create.assert_not_called()
    monkeypatch.setattr(fable, "_in_flight", fable.MAX_BUILDS + fable.MAX_WAITING - 1)
    asyncio.run(fable.fable_to_bricks(nova.NovaToBricksRequest(building_agent=AGENT, prompt="A boat"), ACCOUNT))
    create.assert_awaited_once()


def test_a_build_far_past_its_time_limit_is_abandoned_with_a_message(monkeypatch):
    storage, _ = web_storage(monkeypatch)
    monkeypatch.setattr(fable, "HARD_STOP_SECONDS", -1)

    def run(prompt, variant, max_parts, reference, script, key, on_event, examples=False, example_query=None, inventory=None, jev_key=None, image_example_query=False, pip_run=False, edit_source=None, pip_routing=None, recipe_model_name=""):
        on_event("thinking", {"text": "."})  # the first step after the limit raises
        raise AssertionError("the build should have been stopped")

    monkeypatch.setattr(fable, "_run", run)
    request = nova.NovaToBricksRequest(prompt="A cabin", building_agent=AGENT)
    before = fable._in_flight
    error = asyncio.run(fable._build("build", request, AGENT, FABLE_AGENTS[AGENT], None, None, "k",
                                     on_progress=AsyncMock()))
    assert error == "Fable ran out of time on this build. Try a simpler request."
    storage.record_failure.assert_awaited_with("build", error, error, validation=False)
    assert fable._in_flight == before  # the slot is released however the build ends


@pytest.mark.parametrize("missing", ["key", "tools"])
def test_fable_is_unavailable_without_its_key_or_its_tools(monkeypatch, missing):
    create, _ = start_recorder(monkeypatch)
    if missing == "key":
        monkeypatch.delenv("OPENAI_API_KEY")
    else:
        monkeypatch.setattr(fable, "_ready", lambda _: False)
    with pytest.raises(HTTPException) as unavailable:
        asyncio.run(fable.fable_to_bricks(nova.NovaToBricksRequest(building_agent=AGENT, prompt="A boat"),
                                          ACCOUNT))
    assert unavailable.value.status_code == 503
    create.assert_not_called()


def test_an_unfinished_revision_is_private(monkeypatch):
    source = {"id": "previous", "status": "failed", "model_used_3d": AGENT, "user_id": "other-owner",
              "user_type": "authenticated"}
    monkeypatch.setattr(nova, "generation_storage",
                        SimpleNamespace(get_generation=AsyncMock(return_value=source)))
    monkeypatch.setattr(fable, "generation_storage", object())
    request = nova.NovaToBricksRequest(prompt="Paint it blue", source_generation_id="previous")
    with pytest.raises(HTTPException) as denied:
        asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert denied.value.status_code == 404


def test_a_revision_starts_from_the_saved_script_of_a_completed_fable_build(monkeypatch):
    saved = json.dumps({"agent": AGENT, "script": CABIN, "requests": ["A cabin"]}).encode()
    bucket = Mock(download=Mock(return_value=saved))
    storage = SimpleNamespace(client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket)))
    monkeypatch.setattr(fable, "generation_storage", storage)
    source = {"id": "previous", "status": "completed", "model_used_3d": AGENT, "user_id": "builder",
              "user_type": "authenticated", "restored_from_id": "original"}
    design = asyncio.run(fable._source_design(source, ACCOUNT))
    assert design == fable.Design(CABIN, ("A cabin",))
    bucket.download.assert_called_once_with(f"original/{fable.DESIGN_FILE}")
    assert "Paint it blue" in fable._change_request("Paint it blue", design)
    assert "- A cabin" in fable._change_request("Paint it blue", design)
    assert fable._change_request("A boat", None) == "A boat"

    for broken in (b"not json", json.dumps({"script": "", "requests": []}).encode(),
                   json.dumps({"script": CABIN}).encode()):
        bucket.download.return_value = broken
        with pytest.raises(HTTPException) as unavailable:
            asyncio.run(fable._source_design(source, ACCOUNT))
        assert unavailable.value.status_code == 409
    for unfinished in ({**source, "status": "failed"}, {**source, "model_used_3d": "astrology"}):
        with pytest.raises(HTTPException) as refused:
            asyncio.run(fable._source_design(unfinished, ACCOUNT))
        assert refused.value.status_code == 409


def web_storage(monkeypatch):
    bucket = Mock()
    storage = SimpleNamespace(
        client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket)),
        update_status=AsyncMock(), record_failure=AsyncMock(), store_model_file=AsyncMock(), store_parts_list_csv=AsyncMock(),
        store_preview_image=AsyncMock(), store_images=AsyncMock(), heartbeat=AsyncMock())
    monkeypatch.setattr(fable, "generation_storage", storage)
    publish = AsyncMock()
    monkeypatch.setattr(fable, "upload_artifact", publish)
    return storage, publish


def test_a_completed_job_exports_the_model_instructions_usage_and_owner_design(tmp_path, monkeypatch):
    world = World(tmp_path / "world")
    client = FakeClient([
        reply(tool_use("write_script", "c1", code=CABIN)),
        reply(tool_use("render", "c2", views=["front-right"])),
        reply(tool_use("finish", "c3", title="Cabin", summary="A small cabin.")),
    ])
    real_start = fable_app.start_build
    options_seen = []

    def start_build(prompt, run_dir, options, **kwargs):
        options_seen.append((prompt, options, kwargs.get("script")))
        bench = fable_app.Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
        return real_start(prompt, run_dir, options, client=client, workbench=bench, **kwargs)

    monkeypatch.setattr(fable, "start_build", start_build)
    storage, publish = web_storage(monkeypatch)
    progress = AsyncMock()
    request = nova.NovaToBricksRequest(prompt="A small cabin", max_parts=400, building_agent=AGENT)

    async def job():
        ledger = GenerationUsage("build")
        token = current_generation_usage.set(ledger)
        try:
            error = await fable._build("build", request, AGENT, FABLE_AGENTS[AGENT], None, None, "openai-test",
                                       on_progress=progress)
        finally:
            current_generation_usage.reset(token)
        return error, ledger

    error, ledger = asyncio.run(job())
    assert error is None
    prompt, options, script = options_seen[0]
    # The request carries the product's 3D default, as Nova's does; the saved design keeps the customer's words.
    assert prompt == guided_build_prompt("A small cabin") and prompt.endswith("User request:\nA small cabin")
    assert (options.model, options.method, options.max_parts, script) == ("gpt-6.1-sol", "thorough", 400, None)
    assert options.max_seconds == fable.BUILD_SECONDS  # every website build has a time limit

    saved = {call.kwargs["path"]: call.kwargs["file"] for call in publish.await_args_list}
    design = json.loads(saved[f"build/{fable.DESIGN_FILE}"])
    assert design == {"agent": AGENT, "model": "gpt-6.1-sol", "script": CABIN, "requests": ["A small cabin"]}
    ldraw = saved[f"build/{fable.INSTRUCTIONS_FILE}"].decode()
    assert ldraw.startswith("0 Cabin") and "0 STEP" in ldraw and "3020.dat" in ldraw
    storage.store_model_file.assert_awaited_once_with("build", ldraw, "ldr", raise_on_error=True)
    storage.store_parts_list_csv.assert_awaited_once_with("build", ldraw, raise_on_error=True, supplier_parts=False)
    assert storage.store_preview_image.await_args.args[1].startswith(b"\x89PNG")
    storage.store_images.assert_not_awaited()
    storage.update_status.assert_awaited_with("build", "completed")
    # Every model call is reported to the generation's usage ledger, as the other engines do.
    assert len(ledger.calls) == 3 and {call["model"] for call in ledger.calls} == {"claude-fable-5-2"}
    said = [call.args[0] for call in progress.await_args_list]
    assert said[0] == "Designing your model" and "Building the model" in said
    assert said[-1] == "Saving your model and building instructions"


def test_a_build_that_never_passes_its_checks_fails_with_a_message_for_the_customer(tmp_path, monkeypatch):
    world = World(tmp_path / "world")
    client = FakeClient([reply({"type": "text", "text": "I give up."}), reply({"type": "text", "text": "Still."})])
    real_start = fable_app.start_build

    def start_build(prompt, run_dir, options, **kwargs):
        bench = fable_app.Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
        return real_start(prompt, run_dir, options, client=client, workbench=bench, **kwargs)

    monkeypatch.setattr(fable, "start_build", start_build)
    storage, publish = web_storage(monkeypatch)
    request = nova.NovaToBricksRequest(prompt="A cabin", max_parts=400, building_agent=AGENT)
    error = asyncio.run(fable._build("build", request, AGENT, FABLE_AGENTS[AGENT], None, None, "k",
                                     on_progress=AsyncMock()))
    assert "could not finish a model" in error
    assert "Agent stopped:" in storage.record_failure.await_args.args[2]
    storage.store_model_file.assert_not_awaited()
    publish.assert_not_awaited()

    # Unexpected failures are logged, and the customer sees a generic message.
    monkeypatch.setattr(fable, "start_build", Mock(side_effect=RuntimeError("secret detail")))
    error = asyncio.run(fable._build("build", request, AGENT, FABLE_AGENTS[AGENT], None, None, "k",
                                     on_progress=AsyncMock()))
    assert error == "Fable could not complete this build."


def test_a_build_that_fails_its_checks_leaves_an_unverified_draft_to_download(tmp_path, monkeypatch):
    world = World(tmp_path / "world")
    clash = "place('3001', 'Red', 0, 0, 0)\nplace('3001', 'White', 1, 0, 0)\n"
    real_start = fable_app.start_build

    def start_build(prompt, run_dir, options, **kwargs):
        client = FakeClient([reply(tool_use("write_script", "c1", code=clash)),
                             reply({"type": "text", "text": "I give up."}), reply({"type": "text", "text": "Still."})])
        bench = fable_app.Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
        return real_start(prompt, run_dir, options, client=client, workbench=bench, **kwargs)

    monkeypatch.setattr(fable, "start_build", start_build)
    storage, publish = web_storage(monkeypatch)
    request = nova.NovaToBricksRequest(prompt="A wall", max_parts=400, building_agent=AGENT)

    def build():
        return asyncio.run(fable._build("build", request, AGENT, FABLE_AGENTS[AGENT], None, None, "k",
                                        on_progress=AsyncMock()))

    error = build()
    # The words the website looks for before it offers the draft download.
    assert "Download the unverified draft" in error
    assert "overlap:" in storage.record_failure.await_args.args[2]
    storage.store_model_file.assert_not_awaited()
    saved = publish.await_args.kwargs
    assert (saved["path"], saved["content_type"]) == ("build/nova-draft.zip", "application/zip")
    with zipfile.ZipFile(io.BytesIO(saved["file"])) as archive:
        assert sorted(archive.namelist()) == ["README.txt", "model.ldr", "parts.csv", "verification.json"]
        checks = json.loads(archive.read("verification.json"))
        assert checks["passed"] is False and checks["errors"][0]["kind"] == "overlap"
        assert b"3001.dat" in archive.read("model.ldr")

    # If the draft cannot be stored, the customer is not promised one.
    publish.side_effect = RuntimeError("storage is down")
    error = build()
    assert "Download" not in error and "could not finish a model" in error
    assert "draft upload also failed" in storage.record_failure.await_args.args[2]


def test_a_rejected_draft_of_an_in_process_agent_is_served_but_never_a_nova_source(monkeypatch):
    download = Mock(return_value=b"draft")
    generation = {"user_id": "builder", "user_type": "authenticated", "endpoint": "novaToBricks",
                  "model_used_3d": PIP_AGENT, "status": "failed"}
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=generation),
                              client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: SimpleNamespace(
                                  download=download))))
    monkeypatch.setattr(nova, "generation_storage", storage)
    owner = {"user_id": "builder", "authenticated": True}
    response = asyncio.run(nova.get_nova_source("generation", owner))
    assert response.body == b"draft" and "nova-draft.zip" in response.headers["content-disposition"]
    download.assert_called_once_with("generation/nova-draft.zip")
    with pytest.raises(HTTPException):
        asyncio.run(nova.get_nova_source("generation", {"user_id": "someone-else", "authenticated": True}))
    generation["status"] = "completed"
    with pytest.raises(HTTPException) as refused:
        asyncio.run(nova.get_nova_source("generation", owner))
    assert refused.value.status_code == 404 and download.call_count == 1


@pytest.mark.parametrize("personal_billing", [False, True])
def test_failed_pip_draft_is_viewable_and_editable_as_a_separate_copy(tmp_path, monkeypatch, personal_billing):
    model = "0 Draft\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    (tmp_path / "model.ldr").write_text(model)
    row = {"id": "draft", "generation_id": "model", "status": "failed", "endpoint": "pipModelCall",
           "model_used_3d": PIP_AGENT, "user_id": ACCOUNT["user_id"], "user_type": "authenticated",
           "error_message": DRAFT_ERROR, "personal_billing": personal_billing,
           "prompt": "Private prompt", "name": "Private title", "reference_images": {"front": "private-reference.jpg"},
           "version": 2}
    bucket = Mock()
    bucket.download.return_value = fable._draft_archive(tmp_path)
    storage = SimpleNamespace(
        get_generation=AsyncMock(return_value=row), create_generation=AsyncMock(return_value="next"),
        get_previous_completed_generation=AsyncMock(return_value={"id": "private-revision"}),
        client=SimpleNamespace(storage=SimpleNamespace(from_=Mock(return_value=bucket)), table=Mock()),
    )
    for module in (model_read, fable, nova):
        monkeypatch.setattr(module, "generation_storage", storage)
    refund = AsyncMock(return_value=not personal_billing)
    monkeypatch.setattr(model_read, "draft_credit_refunded", refund)
    monkeypatch.setattr(model_read, "validation_attempt", AsyncMock(return_value=None))
    request = model_read.GetGenerationRequest(generation_id="draft")
    edit = nova.PipModelCallRequest(prompt="Repair the draft", generation_id="draft")
    outsider = {**ACCOUNT, "user_id": "another-builder"}

    for visitor in (outsider, {"is_anonymous": True}):
        shared = asyncio.run(model_read.get_generation(request, visitor))
        assert shared.status == "failed" and shared.is_unverified_draft and shared.is_shared_draft
        assert shared.ldr_content == model and shared.orderable
        assert not shared.prompt and not shared.reference_images and not shared.credits_returned
        assert shared.previous_completed_generation_id is None and shared.error_message is None
    refund.assert_not_awaited()
    storage.get_previous_completed_generation.assert_not_awaited()

    viewed = asyncio.run(model_read.get_generation(request, ACCOUNT))
    assert viewed.status == "failed" and viewed.is_unverified_draft and viewed.orderable
    assert not viewed.is_shared_draft
    assert viewed.ldr_content == model
    assert viewed.previous_completed_generation_id is None
    storage.get_previous_completed_generation.assert_not_awaited()
    assert viewed.credits_returned == (not personal_billing)
    refund.assert_awaited_once()

    jobs = []

    async def no_work():
        pass

    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or no_work())
    monkeypatch.setattr(fable, "start_generation_task", lambda generation_id, work: work.close())
    result = asyncio.run(nova.nova_to_bricks(edit, ACCOUNT))
    assert result.generation_id == "next"
    assert storage.create_generation.await_args.kwargs["edit_generation_id"] == "draft"
    assert "place_ldu('3001', 4" in jobs[0][5].script

    # Editing the failed validation is an ordinary edit on a separate copy.
    row["validation_source_id"] = "original-draft"
    assert asyncio.run(nova.nova_to_bricks(edit, outsider)).generation_id == "next"
    fields = storage.create_generation.await_args.kwargs
    assert fields["user_id"] == outsider["user_id"] and fields["edit_generation_id"] == "draft"
    assert not fields.get("validation_source_id")
    shared_design = jobs[-1][5]
    assert "place_ldu('3001', 4" in shared_design.script
    assert not shared_design.name and not shared_design.requests and not shared_design.validation_prompt

    (tmp_path / "model.ldr").unlink()
    bucket.download.return_value = fable._draft_archive(tmp_path)
    no_model = asyncio.run(model_read.get_generation(request, ACCOUNT))
    assert no_model.status == "failed" and not no_model.is_unverified_draft and not no_model.orderable and no_model.ldr_content is None
    shared_failure = asyncio.run(model_read.get_generation(request, outsider))
    assert shared_failure.status == "failed" and shared_failure.ldr_content is None
    assert shared_failure.error_message == "This build failed and has no viewable model."

    with pytest.raises(HTTPException) as unviewable:
        asyncio.run(nova.nova_to_bricks(edit, outsider))
    assert unviewable.value.status_code == 404

    (tmp_path / "model.ldr").write_text(model)
    bucket.download.return_value = fable._draft_archive(tmp_path)
    row["deleted_at"] = "2026-12-05T00:00:00Z"
    bucket.download.reset_mock()
    with pytest.raises(HTTPException) as refused:
        asyncio.run(model_read.get_generation(request, outsider))
    assert refused.value.status_code == 404
    bucket.download.assert_not_called()
    paid = asyncio.run(model_read.get_generation(request, outsider, instruction_access=True))
    assert paid.ldr_content == model and not paid.orderable and not paid.prompt
    bucket.download.reset_mock()

    row["deleted_at"] = None
    row.pop("validation_source_id")
    row["error_message"] = "Generation interrupted"
    recovered = asyncio.run(model_read.get_generation(request, outsider))
    assert recovered.ldr_content == model and recovered.is_shared_draft and not recovered.orderable
    bucket.download.assert_called_once_with("draft/nova-draft.zip")


def test_cancelling_a_generation_stops_the_agent_at_its_next_step(monkeypatch):
    storage, _ = web_storage(monkeypatch)
    entered, stopped = threading.Event(), threading.Event()

    def run(prompt, variant, max_parts, reference, script, key, on_event, examples=False, example_query=None, inventory=None, jev_key=None, image_example_query=False, pip_run=False, edit_source=None, pip_routing=None, recipe_model_name=""):
        entered.set()
        try:
            while True:
                on_event("thinking", {"text": "."})
        except fable.BuildCancelled:
            stopped.set()
            raise

    monkeypatch.setattr(fable, "_run", run)
    request = nova.NovaToBricksRequest(prompt="A cabin", building_agent=AGENT)

    async def job():
        task = asyncio.create_task(fable._build("build", request, AGENT, FABLE_AGENTS[AGENT], None, None, "k", on_progress=AsyncMock()))
        await asyncio.to_thread(entered.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.to_thread(stopped.wait, 5)

    asyncio.run(job())
    assert stopped.is_set()
    assert all(call.args[1] != "completed" for call in storage.update_status.await_args_list)


# ----- the Pip agent ---------------------------------------------------------------


def test_the_pip_agent_is_lean_v2_with_a_choice_of_model():
    pip = FABLE_AGENTS[PIP_AGENT]
    assert (pip.model, pip.method, pip.key_env) == ("gpt-6.2-sol", "lean-v2", "OPENAI_API_KEY")
    assert set(PIP_MODELS) == {"gpt-6.2-sol", "gpt-6.2-astra", "claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}
    assert pip.using(None) is pip and pip.using("gpt-6.2-sol") is pip
    opus = pip.using("claude-opus-5-5")
    assert (opus.model, opus.method, opus.key_env, opus.models) == ("claude-opus-5-5", "lean-v2", "ANTHROPIC_API_KEY",
                                                                     PIP_MODELS)
    assert pip.using("gpt-6.2-astra").key_env == "OPENAI_API_KEY"
    for refused in ("gpt-6.1-sol", "claude-opus-5", ""):
        with pytest.raises(ValueError):
            pip.using(refused)
    with pytest.raises(ValueError):
        FABLE_AGENTS[AGENT].using("claude-opus-5-5")  # options without a choice keep their model
    # Every model it offers has a price, or its spending limit could not be enforced.
    from fable_agent.provider import PRICES
    assert set(PIP_MODELS) <= set(PRICES)


@pytest.mark.parametrize("model", PIP_MODELS)
def test_a_pip_build_runs_on_the_chosen_model_and_its_own_key(monkeypatch, model):
    create, _ = start_recorder(monkeypatch)
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    request = nova.NovaToBricksRequest(building_agent=PIP_AGENT, agent_model=model, prompt="A boat")
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    _, _, _, agent, variant, design, reference, key, jev_key = jobs[0]
    assert (agent, variant.model, variant.method, design) == (PIP_AGENT, model, "lean-v2", None)
    assert key == ("openai-test" if model.startswith("gpt-") else "anthropic-test")
    assert jev_key is None
    assert create.await_args.kwargs["model_3d"] == PIP_AGENT
    assert create.await_args.kwargs["endpoint"] == "pipModelCall"
    assert fable.handle_auth_and_tracking.call_args.args[1] == "/pipModelCall"
    assert fable.handle_auth_and_tracking.call_args.args[2]["agent_model"] == model


def test_pip_model_call_defaults_to_sol_and_only_runs_pip(monkeypatch):
    create, _ = start_recorder(monkeypatch)
    monkeypatch.setitem(app.dependency_overrides, get_user_with_optional_auth, lambda: ACCOUNT)
    client = TestClient(app)
    assert client.post("/pipModelCall", json={"prompt": "Build a boat"}).status_code == 200
    assert create.await_args.kwargs["endpoint"] == "pipModelCall"
    assert fable.handle_auth_and_tracking.call_args.args[2]["agent_model"] == "gpt-6.2-sol"
    assert client.post("/pipModelCall", json={"prompt": "A boat", "building_agent": "nova"}).status_code == 422
    monkeypatch.setattr(nova, "generation_storage", SimpleNamespace(get_generation=AsyncMock(
        return_value={"model_used_3d": AGENT, "status": "completed", "user_id": ACCOUNT["user_id"],
                      "user_type": "authenticated"})))
    assert client.post("/pipModelCall", json={"prompt": "Add sails", "source_generation_id": "old"}).status_code == 409
    create.assert_awaited_once()

    outsider = {**ACCOUNT, "user_email": "other@example.test"}
    monkeypatch.setitem(app.dependency_overrides, get_user_with_optional_auth, lambda: outsider)
    assert client.post("/pipModelCall", json={"prompt": "Boat", "model": "claude-opus-5-5"}).status_code == 403
    assert client.post("/pipModelCall", json={"prompt": "Boat", "model": "gpt-6.2-sol",
                                              "agent_model": "claude-opus-5-5"}).status_code == 422
    create.assert_awaited_once()


@pytest.mark.parametrize("jev_key", ["", "personal-jev"])
def test_pip_personal_admission_uses_only_the_owner_keys(monkeypatch, jev_key):
    create, _ = start_recorder(monkeypatch)
    jobs = []
    monkeypatch.setattr(fable, "pip_keys", AsyncMock(return_value=("personal-openai", jev_key)))
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    request = nova.NovaToBricksRequest(building_agent=PIP_AGENT, prompt="A boat", billing_source="personal")
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    fable.pip_keys.assert_awaited_once_with(ACCOUNT)
    assert jobs[0][-2:] == ("personal-openai", jev_key)
    assert create.await_args.kwargs["personal_billing"] is True


@pytest.mark.parametrize(("agent", "asked", "given"), [
    (PIP_AGENT, True, True), (PIP_AGENT, False, False),
    (AGENT, True, False),  # a first-version agent has no examples to read, whatever is sent
])
def test_example_builds_are_off_unless_asked_for_and_only_for_the_v2_agents(tmp_path, monkeypatch, agent, asked, given):
    seen = []

    def start_build(prompt, run_dir, options, **kwargs):
        seen.append(options)
        return SimpleNamespace(published=None, status="refused", rejected=None)

    monkeypatch.setattr(fable, "start_build", start_build)
    web_storage(monkeypatch)
    request = nova.NovaToBricksRequest(prompt="A boat", building_agent=agent, **({"use_examples": True} if asked else {}))
    assert request.use_examples is asked
    asyncio.run(fable._build("build", request, agent, FABLE_AGENTS[agent], None, None, "k", on_progress=AsyncMock()))
    assert seen[0].examples is given
    with pytest.raises(ValidationError):
        nova.NovaToBricksRequest(prompt="A boat", building_agent=PIP_AGENT, use_examples="sometimes")


def test_a_pip_build_without_a_choice_uses_its_default_model(monkeypatch):
    start_recorder(monkeypatch)
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    asyncio.run(nova.nova_to_bricks(nova.NovaToBricksRequest(building_agent=PIP_AGENT, prompt="A boat"), ACCOUNT))
    assert jobs[0][4].model == "gpt-6.2-sol"


@pytest.mark.parametrize(("model", "provider"), [(None, "OpenAI"), ("claude-sonnet-5-5", "Anthropic")])
def test_local_pip_explains_the_missing_model_key(monkeypatch, model, provider):
    create, _ = start_recorder(monkeypatch)
    monkeypatch.setattr(fable.auth, "LOCAL_DB_ENABLED", True)
    monkeypatch.delenv(f"{provider.upper()}_API_KEY")
    with pytest.raises(HTTPException) as rejected:
        asyncio.run(fable.fable_to_bricks(nova.NovaToBricksRequest(building_agent=PIP_AGENT, agent_model=model, prompt="A boat"), ACCOUNT))
    assert rejected.value.status_code == 400
    assert f"need an {provider} API key" in rejected.value.detail
    assert "TypeSafe (Jev) API key is optional" in rejected.value.detail
    create.assert_not_awaited()


@pytest.mark.parametrize(("fields", "message"), [
    ({"building_agent": PIP_AGENT, "agent_model": "gpt-6.1-sol"}, "does not offer that model"),
    ({"building_agent": PIP_AGENT, "agent_model": "x" * 65}, "at most 64"),
    ({"building_agent": AGENT, "agent_model": "claude-opus-5-5"}, "does not offer that model"),
    ({"building_agent": "nova", "agent_model": "claude-opus-5-5"}, "does not offer that model"),
    ({"building_agent": "fable-lean-v2-gpt-6.2-sol"}, "has been replaced"),
])
def test_a_model_or_agent_that_is_not_offered_is_refused(fields, message):
    with pytest.raises(ValidationError, match=message):
        nova.NovaToBricksRequest(prompt="A boat", **fields)
    assert RETIRED_AGENTS == {"fable-lean-v2-gpt-6.2-sol"}


def test_a_pip_change_is_built_with_the_model_that_built_the_original(monkeypatch):
    start_recorder(monkeypatch)
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    source = {"id": "previous", "status": "completed", "model_used_3d": PIP_AGENT, "user_id": "builder",
              "user_type": "authenticated", "max_parts": 400}

    async def saved(design_model):
        return fable.Design(CABIN, ("A cabin",), design_model)

    for design_model, expected in (("claude-sonnet-5-5", "claude-sonnet-5-5"), (None, "gpt-6.2-sol"),
                                   ("model-no-longer-offered", "gpt-6.2-sol")):
        monkeypatch.setattr(fable, "_source_design", lambda source, auth, m=design_model: saved(m))
        request = nova.NovaToBricksRequest(prompt="Paint it blue", generation_id="previous", use_examples=True)
        asyncio.run(fable.fable_to_bricks(request, ACCOUNT, source))
        assert jobs[-1][4].model == expected
        assert jobs[-1][2].use_examples is False
    # Earlier builds of the retired option can still be changed.
    request = nova.NovaToBricksRequest(prompt="Paint it blue", generation_id="previous",
                                       building_agent="fable-lean-v2-gpt-6.2-sol")
    retired = {**source, "model_used_3d": "fable-lean-v2-gpt-6.2-sol"}
    asyncio.run(fable.fable_to_bricks(request, ACCOUNT, retired))
    assert jobs[-1][3] == "fable-lean-v2-gpt-6.2-sol"


def test_a_saved_design_remembers_its_model(monkeypatch):
    saved = json.dumps({"agent": PIP_AGENT, "model": "claude-opus-5-5", "script": CABIN, "requests": ["A cabin"]})
    bucket = Mock(download=Mock(return_value=saved.encode()))
    storage = SimpleNamespace(client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket)))
    monkeypatch.setattr(fable, "generation_storage", storage)
    source = {"id": "previous", "status": "completed", "model_used_3d": PIP_AGENT, "user_id": "builder",
              "user_type": "authenticated"}
    assert asyncio.run(fable._source_design(source, ACCOUNT)).model == "claude-opus-5-5"
    bucket.download.return_value = json.dumps({"script": CABIN, "requests": [], "model": 7}).encode()
    assert asyncio.run(fable._source_design(source, ACCOUNT)).model is None


def test_an_explicit_connector_edit_model_obeys_the_account_allowlist(monkeypatch):
    start_recorder(monkeypatch)
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    monkeypatch.setattr(fable, "_source_design", AsyncMock(return_value=fable.Design(CABIN, (), "gpt-6.2-sol")))
    source = {"id": "previous", "status": "completed", "model_used_3d": PIP_AGENT, "user_id": "builder",
              "user_type": "authenticated"}
    request = nova.PipModelCallRequest(prompt="Paint it blue", generation_id="previous", model="gpt-6.2-astra")
    identity = {**ACCOUNT, "auth_method": "mcp_oauth"}
    monkeypatch.setattr(fable, "can_choose_building_agent", lambda *_args: False)
    with pytest.raises(HTTPException) as rejection:
        asyncio.run(fable.fable_to_bricks(request, identity, source))
    assert rejection.value.status_code == 403
    monkeypatch.setattr(fable, "can_choose_building_agent", lambda *_args: True)
    asyncio.run(fable.fable_to_bricks(request, identity, source))
    assert jobs[-1][4].model == "gpt-6.2-astra"


def test_pip_builds_with_only_the_supplied_set_colors_and_counts(tmp_path, monkeypatch):
    world = World(tmp_path / "world")
    monkeypatch.setenv("LDRAW_DIR", str(world.library.root))
    one = "place('3005', 4, 0, 0, 0)"
    client = FakeClient([
        reply(tool_use("look_up", "c1", parts=["3005"], search="brick", notes="Check the stock")),
        reply(tool_use("build", "c2", code=one + "\nplace('3005', 4, 0, 3, 0)", notes="Try two")),
        reply(tool_use("finish", "c3", title="Stack", summary="Two bricks")),
        reply(tool_use("build", "c4", code=one, notes="Use the single red brick")),
        reply({"type": "text", "text": "READY"}),
        reply(tool_use("finish", "c5", title="Brick", summary="One red brick")),
    ])
    client.model = FABLE_AGENTS[PIP_AGENT].model
    monkeypatch.setattr(fable_app, "_client", lambda *_: client)
    storage, publish = web_storage(monkeypatch)
    request = nova.NovaToBricksRequest(prompt="Build a tower", max_parts=100, parts_inventory={
        "name": "Tiny set", "source": "set", "parts": [{"part_id": "3005", "color_id": 4, "quantity": 1},
            {"part_id": "4073", "color_id": 46, "quantity": 20}]})
    assert request.building_agent == PIP_AGENT
    error = asyncio.run(fable._build("build", request, PIP_AGENT, FABLE_AGENTS[PIP_AGENT], None, None, "test",
                                     on_progress=AsyncMock()))
    assert error is None
    observed = json.dumps(client.requests, ensure_ascii=False)
    assert "From the first placement, you may use every copy of each part and color" in observed
    assert "span the same supports with smaller in-set plates" in observed
    assert "4073 46 20" in observed
    assert "3005 4 1" in observed and "2 used, 1 available" in observed
    assert "Red (4) × 1" in observed and "1 colors" in observed
    from src.utils.parts_catalog import flat_model_inventory
    ldraw = storage.store_model_file.await_args.args[1]
    assert flat_model_inventory(ldraw) == {("3005", 4): 1}
    preview = storage.store_preview_image.await_args.args[1]
    assert preview.startswith(b"\x89PNG\r\n\x1a\n")
    assert [call.kwargs["path"] for call in publish.await_args_list] == [f"build/{fable.DESIGN_FILE}"]


@pytest.mark.parametrize(("part", "color", "copies", "available", "accepted"), [
    ("3004", 4, 1, 1, False), ("3005", 1, 1, 1, False), ("3005", 4, 2, 1, False),
    ("3005", 4, 5, 5, True), ("3005", 4, 6, 5, False),
])
def test_pip_reconciles_the_export_with_the_set_before_saving(monkeypatch, part, color, copies, available, accepted):
    storage, publish = web_storage(monkeypatch)
    rows = [f"1 {color} 0 {-24 * i} 0 1 0 0 0 1 0 0 0 1 {part}.dat" for i in range(copies)]
    model = "\n".join(rows)
    monkeypatch.setattr(fable, "_run", lambda *args, **kwargs: fable.Built(model, "", None))
    request = nova.NovaToBricksRequest(prompt="Use my set", parts_inventory={
        "name": "Small set", "source": "set", "parts": [{"part_id": "3005", "color_id": 4, "quantity": available}]})
    error = asyncio.run(fable._build("build", request, PIP_AGENT, FABLE_AGENTS[PIP_AGENT], None, None, "test",
                                     on_progress=AsyncMock()))
    if accepted:
        assert error is None
        assert storage.store_model_file.await_args.args[1] == model
        return
    assert "unavailable" in error.lower()
    storage.store_model_file.assert_not_awaited()
    storage.store_parts_list_csv.assert_not_awaited()
    publish.assert_not_awaited()
    storage.record_failure.assert_awaited_once()


def test_pip_edits_keep_the_original_inventory_even_after_restore(monkeypatch):
    create, _ = start_recorder(monkeypatch)
    original = {"name": "My set", "source": "set", "parts": [{"part_id": "3005", "color_id": 4, "quantity": 2}]}
    source = {"id": "copy", "user_id": "builder", "user_type": "authenticated", "status": "completed",
              "model_used_3d": PIP_AGENT, "restored_from_id": "original", "has_parts_inventory": True}
    monkeypatch.setattr(nova, "generation_storage", SimpleNamespace(get_generation=AsyncMock(return_value=source)))
    bucket = Mock(download=Mock(side_effect=[json.dumps({"script": CABIN, "requests": []}).encode(),
                                            json.dumps(original).encode()]))
    fable.generation_storage.client = SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket))
    save = AsyncMock()
    monkeypatch.setattr(fable, "save_inventory", save)
    request = nova.NovaToBricksRequest(prompt="Change the shape", source_generation_id="copy")
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert request.parts_inventory.model_dump() == original
    assert bucket.download.call_args.args == ("original/parts-inventory.json",)
    assert save.await_args.args[2] == request.parts_inventory
    assert create.await_args.kwargs["model_3d"] == PIP_AGENT


@pytest.mark.parametrize(("source_agent", "source_endpoint", "request_type"), [
    (None, "novaToBricks", nova.NovaToBricksRequest),
    (PIP_AGENT, "pipModelCall", nova.PipModelCallRequest),
    ("fable-lean-v2-gpt-6.2-sol", "novaToBricks", nova.PipModelCallRequest),
    (AGENT, "novaToBricks", nova.NovaToBricksRequest),
    ("astrology", "novaToBricks", nova.NovaToBricksRequest),
])
def test_public_geometry_forks_use_pip_and_keep_submodel_transforms(monkeypatch, source_agent, source_endpoint, request_type):
    create, _ = start_recorder(monkeypatch)
    bucket = Mock(download=Mock(side_effect=FileNotFoundError))
    fable.generation_storage.client = SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket))
    source = {"id": "legacy", "endpoint": source_endpoint, "model_used_3d": source_agent, "user_type": "authenticated", "user_id": "another-builder",
              "status": "completed", "ldr_url": "geometry", "name": "Golden Gate Bridge", "has_parts_inventory": True}
    monkeypatch.setattr(nova, "generation_storage", SimpleNamespace(get_generation=AsyncMock(return_value=source)))
    monkeypatch.setattr(nova, "_nova_service", Mock(side_effect=AssertionError("Wrong agent")))
    fable.generation_storage.download_file_from_storage = AsyncMock(return_value=(
        b"0 FILE model.ldr\n1 4 2 0 3 0 0 1 0 1 0 -1 0 0 wall.ldr\n"
        b"0 FILE wall.ldr\n1 16 1 0 0 1 0 0 0 1 0 0 0 1 3005.dat"))
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    keyword_args = {"building_agent": source_agent} if source_agent else {}
    request = request_type(prompt="Add a tower", source_generation_id="legacy", **keyword_args)
    asyncio.run(nova.nova_to_bricks(request, {**ACCOUNT, "user_email": "other@example.test"}))
    assert jobs[0][5].name == "Golden Gate Bridge"
    assert jobs[0][5].script == "place_ldu('3005', 4, (2, 0, 2), (0, 0, 1, 0, 1, 0, -1, 0, 0))"
    assert request.parts_inventory is None
    assert create.await_args.kwargs["model_3d"] == PIP_AGENT
    assert create.await_args.kwargs["edit_generation_id"] == "legacy"
    fable.generation_storage.download_file_from_storage.assert_awaited_once_with("geometry")


@pytest.mark.parametrize("selection", ["original", "profile", "restored-profile", "saved-restore", "edited-fork"])
def test_shared_pip_edits_load_only_the_selected_construction(monkeypatch, selection):
    start_recorder(monkeypatch)
    ldraw = "0 // Tower cables\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat"
    script = "def cables():\n    'private builder note'\n    module('Tower cables')\n    place('3005', 4, 0, 0, 0)\ncables()"
    original = {"id": "original", "status": "completed", "model_used_3d": PIP_AGENT, "endpoint": "pipModelCall",
                "user_id": "creator", "user_type": "authenticated", "ldr_url": "original.ldr"}
    profile = {**original, "id": "profile", "name": "My bridge", "user_id": "builder", "saved_from_id": "original"}
    restore = {**profile, "id": "restored-profile", "endpoint": "updateModel", "restored_from_id": "profile"}
    del restore["saved_from_id"]
    rows = {row["id"]: row for row in (original, profile, restore)}
    rows["saved-restore"] = {**restore, "id": "saved-restore", "saved_from_id": "profile", "restored_from_id": None}
    rows["edited-fork"] = {**original, "id": "edited-fork", "forked_from_id": "original", "ldr_url": "edit.ldr"}
    source = rows[selection]
    artifact = "edited-fork" if selection == "edited-fork" else "original"
    saved = {"script": script + "\n# private comment", "requests": ["private request"],
             "edit_review": {"evidence": "private review"}, "model": "claude-opus-5-5"}
    bucket = Mock(download=Mock(return_value=json.dumps(saved).encode()))
    storage = fable.generation_storage
    storage.client = SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket))
    storage.get_generation = AsyncMock(side_effect=lambda rid, **kw: rows[rid])
    storage.download_file_from_storage = AsyncMock(return_value=ldraw.encode())
    monkeypatch.setattr(nova, "generation_storage", storage)
    run = Mock(side_effect=lambda *args, **kwargs: AsyncMock()())
    monkeypatch.setattr(fable, "run_with_output", run)
    request = nova.PipModelCallRequest(source_generation_id=selection, prompt="Fix the beams")
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    design = run.call_args.args[5]
    assert design.requests == () and design.last_change == "" and design.model is None
    assert "private" not in design.script and "def cables():" in design.script
    assert "module('Tower cables')" in design.script and design.source_ldraw == ldraw
    assert fable._change_request(request.prompt, design) == request.prompt
    assert run.call_args.args[4].model == "gpt-6.2-sol"
    bucket.download.assert_called_once_with(f"{artifact}/{fable.DESIGN_FILE}")
    storage.download_file_from_storage.assert_awaited_once_with(source["ldr_url"])


def test_restoring_ones_own_edited_fork_keeps_just_that_edits_history(monkeypatch):
    original_edit = {"id": "my-edit", "user_id": "builder", "user_type": "authenticated", "status": "completed",
                     "endpoint": "pipModelCall", "model_used_3d": PIP_AGENT, "ldr_url": "edited.ldr",
                     "forked_from_id": "someone-elses-bridge"}
    restore = {**original_edit, "id": "restored", "restored_from_id": "my-edit", "name": "My edited bridge"}
    storage = Mock()
    storage.get_generation = AsyncMock(return_value=original_edit)
    storage.download_file_from_storage = AsyncMock(return_value=b"0 My edit")
    download = storage.client.storage.from_.return_value.download
    download.return_value = json.dumps({"script": CABIN, "requests": ["My edit"], "model": "gpt-6.2-astra"}).encode()
    monkeypatch.setattr(fable, "generation_storage", storage)
    design = asyncio.run(fable._pip_snapshot_design(restore, ACCOUNT))
    assert design == fable.Design(CABIN, ("My edit",), "gpt-6.2-astra", source_ldraw="0 My edit", name="My edited bridge")
    download.assert_called_once_with(f"my-edit/{fable.DESIGN_FILE}")


@pytest.mark.parametrize("failure", ["missing", "bad-script", "embedded-request", "different-geometry", "unfinished", "cycle"])
def test_shared_pip_falls_back_to_the_named_parts_in_the_visible_copy(monkeypatch, failure):
    ldraw = b"0 // Main cables\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat"
    copy = {"id": "copy", "status": "completed", "endpoint": "pipModelCall", "model_used_3d": PIP_AGENT,
            "ldr_url": "visible", "saved_from_id": "snapshot", "user_type": "authenticated", "user_id": "builder"}
    original = {**copy, "id": "snapshot", "saved_from_id": None, "user_id": "creator"}
    if failure == "different-geometry":
        original["ldr_url"] = "later-version"
    if failure == "unfinished":
        original["status"] = "failed"
    if failure == "cycle":
        original["saved_from_id"] = "copy"
    storage = Mock()
    download = storage.client.storage.from_.return_value.download
    if failure == "missing":
        download.side_effect = FileNotFoundError
    elif failure == "embedded-request":
        download.return_value = json.dumps({"script": 'print("private prompt")',
                                            "requests": ["private prompt"]}).encode()
    else:
        download.return_value = b'{"script":"invalid python code!"}'
    storage.get_generation = AsyncMock(return_value=original)
    storage.download_file_from_storage = AsyncMock(return_value=ldraw)
    monkeypatch.setattr(fable, "generation_storage", storage)
    design = asyncio.run(fable._pip_snapshot_design(copy, ACCOUNT))
    assert design.requests == () and design.script.splitlines()[0] == "module('Main cables')"
    assert "place_ldu('3005'" in design.script and design.source_ldraw == ldraw.decode()
    if failure in {"different-geometry", "unfinished", "cycle"}:
        download.assert_not_called()


def test_pip_refuses_a_source_with_direct_color_instead_of_dropping_a_placement():
    from src.utils.pip_source_model import import_source
    data = (b"1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n"
            b"1 0x2FF0000 0 8 0 1 0 0 0 1 0 0 0 1 3024.dat")
    with pytest.raises(ValueError, match="standard LDraw colors"):
        import_source(data, 100)


def test_a_busy_pip_inventory_build_never_contacts_nova(monkeypatch):
    start_recorder(monkeypatch)
    monkeypatch.setattr(fable, "_in_flight", fable.MAX_BUILDS + fable.MAX_WAITING)
    monkeypatch.setattr(nova, "_nova_service", Mock(side_effect=AssertionError("Unexpected Nova fallback")))
    request = nova.NovaToBricksRequest(prompt="A car", parts_inventory={
        "name": "My set", "parts": [{"part_id": "3005", "color_id": 4, "quantity": 1}]})
    with pytest.raises(HTTPException, match="busy") as refused:
        asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert refused.value.status_code == 503
    nova._nova_service.assert_not_called()


def test_pip_skips_the_round_limit_alert_when_the_edit_is_saved(monkeypatch):
    storage, _ = web_storage(monkeypatch)
    alert = AsyncMock()
    monkeypatch.setattr(fable.owner_alerts, "report", alert)
    ldraw = "0 Edited model\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n"

    def run(prompt, variant, max_parts, references, script, key, on_event, *args, **kwargs):
        on_event("round_limit", {"rounds": 6, "actions": {"look_up": 2, "build": 1, "patch": 3},
                                 "check": "No outstanding physical repair was reported."})
        on_event("done", {"reason": "passed build checks at round limit"})
        return fable.Built(ldraw=ldraw, script=CABIN, preview=None)

    monkeypatch.setattr(fable, "_run", run)
    request = nova.NovaToBricksRequest(prompt="Change the roof", building_agent=PIP_AGENT)
    error = asyncio.run(fable._build("edit", request, PIP_AGENT, FABLE_AGENTS[PIP_AGENT],
                                     fable.Design(CABIN, ("A cabin",)), None, "test", on_progress=AsyncMock()))
    assert error is None
    storage.store_model_file.assert_awaited_once_with("edit", ldraw, "ldr", raise_on_error=True)
    storage.update_status.assert_awaited_with("edit", "completed")
    storage.record_failure.assert_not_awaited()
    alert.assert_not_awaited()


def test_pip_keeps_the_storefront_part_id_in_its_default_palette():
    from fable_agent.palette import load_palette

    library = Mock()
    library.has_part.side_effect = lambda part: part in {"4073", "6141"}
    palette = load_palette(library)
    assert palette.allows("4073", 46)
    assert not palette.allows("6141", 46)


def test_pip_endpoint_accepts_four_photos_and_passes_the_text_and_photos_to_the_job(monkeypatch):
    import base64
    from PIL import Image

    create, _ = start_recorder(monkeypatch)
    monkeypatch.setitem(app.dependency_overrides, get_user_with_optional_auth, lambda: ACCOUNT)
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args) or AsyncMock()())
    photos = []
    for color in ("red", "green", "blue", "yellow"):
        buffer = io.BytesIO()
        Image.new("RGB", (12, 8), color).save(buffer, "PNG")
        photos.append({"image_base64": base64.b64encode(buffer.getvalue()).decode(), "image_media_type": "image/png"})

    client = TestClient(app)
    prompt = "Build the cabin shown, but give it a steeper roof and a red door."
    response = client.post("/pipModelCall", json={"prompt": prompt, "reference_images": photos})
    assert response.status_code == 200
    assert create.await_args.kwargs["prompt"] == prompt
    assert jobs[0][2].prompt == prompt
    assert len(set(jobs[0][6])) == 4
    assert all(photo.startswith(b"\xff\xd8") for photo in jobs[0][6])
    assert client.post("/pipModelCall", json={"prompt": prompt, "reference_images": photos + photos[:1]}).status_code == 422
    assert client.post("/pipModelCall", json={"reference_images": [{"image_base64": "!"}]}).status_code == 422
    create.assert_awaited_once()


def test_duplicate_pip_edit_restores_its_reserved_credits(tmp_path, monkeypatch, db):
    world = World(tmp_path / "world")
    client = FakeClient([reply(tool_use("finish", title="Duplicate", summary="Done"))])
    client.model = FABLE_AGENTS[PIP_AGENT].model
    def start_build(prompt, folder, options, **kwargs):
        options = replace(options, max_steps=1)
        bench = fable_app.Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
        return fable_app.start_build(prompt, folder, options, client=client, workbench=bench, **kwargs)
    monkeypatch.setattr(fable, "start_build", start_build)
    storage, publish = web_storage(monkeypatch)
    alert = AsyncMock()
    monkeypatch.setattr(fable.owner_alerts, "report", alert)
    migrate_billing(db)
    db.execute((MIGRATION.parent / "20261126020000_pip_model_call.sql").read_text())
    uid = owner(db)
    before = wallet(db, uid)["monthly_remaining"]
    gid = generate(db, uid, "pipModelCall")
    assert wallet(db, uid)["monthly_remaining"] == before - 20

    async def record_failure(row_id, message, reason, **kwargs):
        db.execute("update generations set status='failed' where id=%s", (row_id,))
    storage.record_failure.side_effect = record_failure
    request = nova.NovaToBricksRequest(prompt="Change the roof", max_parts=400, building_agent=PIP_AGENT)
    error = asyncio.run(fable._build(gid, request, PIP_AGENT, FABLE_AGENTS[PIP_AGENT],
                                     fable.Design(CABIN, ("A cabin",)), None, "test", on_progress=AsyncMock()))
    assert error == DRAFT_ERROR
    assert storage.record_failure.await_args.args[:2] == (gid, error)
    assert "matches the starting model" in storage.record_failure.await_args.args[2]
    assert wallet(db, uid)["monthly_remaining"] == before
    subject, body, incident = alert.await_args.args
    assert subject == "Pip ran out of rounds" and incident == f"pip-round-limit/{gid}"
    assert f"?id={gid}&exact=1" in body and "round limit (1)" in body
    storage.store_model_file.assert_not_awaited()
    archive = publish.await_args.kwargs
    assert archive["path"] == f"{gid}/{fable.DRAFT_ARCHIVE}"
    with zipfile.ZipFile(io.BytesIO(archive["file"])) as draft:
        assert b"300" in draft.read("model.ldr")
        verification = json.loads(draft.read("verification.json"))
    assert verification["ok"] and not verification["passed"]
    assert "matches the starting model" in verification["stopped"]


def test_review_evidence_is_available_on_the_next_owned_edit(monkeypatch):
    evidence = "A row of slopes replaced the stepped roof."
    saved = {"script": CABIN, "requests": ["Replace the roof"], "edit_review": {"evidence": evidence}}
    storage = Mock()
    storage.client.storage.from_.return_value.download.return_value = json.dumps(saved).encode()
    storage.download_file_from_storage = AsyncMock(return_value=b"0 Original roof")
    monkeypatch.setattr(fable, "generation_storage", storage)
    source = {"id": "previous", "status": "completed", "model_used_3d": PIP_AGENT,
              "user_id": "builder", "user_type": "authenticated", "ldr_url": "saved-model"}
    design = asyncio.run(fable._source_design(source, ACCOUNT))
    assert evidence in fable._change_request("Try a different roof construction", design)
    assert design.source_ldraw == "0 Original roof"


@pytest.mark.parametrize(("mode", "expected"), [(None, None), ("off", None), ("handoff", "handoff"), ("finish", "finish")])
def test_only_hosted_default_pip_uses_the_configured_route(monkeypatch, mode, expected):
    if mode is None:
        monkeypatch.delenv("PIP_ESCALATION_MODE", raising=False)
    else:
        monkeypatch.setenv("PIP_ESCALATION_MODE", mode)
    variant = FABLE_AGENTS[PIP_AGENT]
    request = nova.NovaToBricksRequest(prompt="Build a cabin", building_agent=PIP_AGENT)
    assert fable._pip_route(PIP_AGENT, variant, request) == expected
    assert fable._pip_route(PIP_AGENT, variant, request.model_copy(update={"billing_source": "personal"})) is None
    assert fable._pip_route(PIP_AGENT, variant, request.model_copy(update={"agent_model": variant.model})) is None
    assert fable._pip_route(PIP_AGENT, variant.using("gpt-6.2-astra"), request) is None
    assert fable._pip_route(AGENT, FABLE_AGENTS[AGENT], request) is None


def test_validate_targets_selected_draft_once_with_normal_credit_billing(tmp_path, monkeypatch):
    from src.api import validate_pip_endpoint
    from src.utils.pip_drafts import VALIDATION_FAILED

    source_id = uuid4()
    source = {"id": str(source_id), "status": "failed", "user_id": ACCOUNT["user_id"],
              "user_type": "authenticated", "model_used_3d": PIP_AGENT, "error_message": DRAFT_ERROR,
              "endpoint": "pipModelCall", "max_parts": 50,
              "generation_id": str(uuid4()), "version": 2}
    model = "0 Draft\n0 // Mast\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    (tmp_path / "model.ldr").write_text(model)
    (tmp_path / "verification.json").write_text(json.dumps({"modules": {"Mast": 1, "Deck": 2},
        "errors": [{"kind": "floating", "message": "#1 3001 at x=1 y=4 z=7 [Mast]"}]}))
    storage, upload = web_storage(monkeypatch)
    previous_guide = ("0 FILE car.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
                      "0 STEP\n0 // Final insertion vector in LDraw axes: 0 1 0\n"
                      "1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
    storage.get_previous_completed_generation = AsyncMock(return_value={"ldr_url": "saved-guide"})
    storage.download_file_from_storage = AsyncMock(return_value=previous_guide.encode())
    rows = {str(source_id): source}
    storage.get_generation = AsyncMock(side_effect=lambda key, **kwargs: rows.get(key))
    async def attempt(_, draft):
        if draft.get("validation_source_id"):
            return draft
        return next((row for row in rows.values() if row.get("validation_source_id") == draft["id"]), None)

    monkeypatch.setattr(fable, "validation_attempt", attempt)
    monkeypatch.setattr(model_read, "validation_attempt", attempt)
    monkeypatch.setattr(model_read, "draft_credit_refunded", AsyncMock(return_value=True))
    monkeypatch.setattr(fable, "draft_credit_refunded", AsyncMock(return_value=True))

    async def create(**fields):
        job = fields["generation_id"]
        rows[job] = {**source, "id": job, "user_id": fields["user_id"], "user_type": fields["user_type"],
                     "validation_source_id": fields["validation_source_id"]}
        return job
    storage.create_generation = AsyncMock(side_effect=create)
    storage.client.storage.from_("generation-output").download.return_value = fable._draft_archive(tmp_path)
    monkeypatch.setattr(fable, "_ready", lambda *args: True)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    jobs = []
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args))
    monkeypatch.setattr(fable, "start_generation_task", lambda *args: None)
    result = asyncio.run(validate_pip_endpoint(source_id, ACCOUNT))
    with pytest.raises(HTTPException) as retry:
        asyncio.run(validate_pip_endpoint(source_id, ACCOUNT))
    assert retry.value.status_code == 409
    storage.create_generation.assert_awaited_once()
    fields = storage.create_generation.await_args.kwargs
    assert fields["endpoint"] == "pipModelCall" and not fields["personal_billing"]
    assert fields["edit_generation_id"] == fields["validation_source_id"] == str(source_id)
    assert fields["max_parts"] == 50 and len(jobs) == 1
    design = jobs[0][5]
    assert "x=1 y=4 z=7 [Mast]" in design.validation_prompt and design.preserved_sections == {"Deck"}
    assert design.instruction_source == previous_guide
    storage.get_previous_completed_generation.assert_awaited_once_with(source)
    assert "3001" in design.script and upload.await_args.kwargs["path"].startswith(result.generation_id)
    monkeypatch.setattr(model_read, "generation_storage", storage)
    view = asyncio.run(model_read.get_generation(model_read.GetGenerationRequest(generation_id=result.generation_id), ACCOUNT))
    assert view.error_message == VALIDATION_FAILED and view.is_unverified_draft and view.orderable
    assert view.validation_status == "failed" and view.validation_credits_returned

    viewer = {**ACCOUNT, "user_id": "other"}
    for draft_id, identity in ((source_id, viewer), (source_id, ACCOUNT), (UUID(result.generation_id), ACCOUNT)):
        with pytest.raises(HTTPException) as denied:
            asyncio.run(validate_pip_endpoint(draft_id, identity))
        assert denied.value.status_code == 409
        assert "within 24 hours" in denied.value.detail["message"]
        assert ("credits were refunded" in denied.value.detail["message"]) == (identity == ACCOUNT)
    storage.create_generation.assert_awaited_once()

    shared = asyncio.run(model_read.get_generation(model_read.GetGenerationRequest(generation_id=str(source_id)), viewer))
    assert shared.is_shared_draft and shared.validation_status == "failed"
    assert not shared.validation_credits_returned and shared.validation_source_id is None

    rows[result.generation_id]["status"] = "cancelled"
    with pytest.raises(HTTPException) as cancelled:
        asyncio.run(validate_pip_endpoint(source_id, viewer))
    assert cancelled.value.detail["validation_status"] == "cancelled"

    source["status"] = "processing"
    with pytest.raises(HTTPException) as denied:
        asyncio.run(validate_pip_endpoint(source_id, viewer))
    assert denied.value.status_code == 404


@pytest.mark.parametrize("source_deleted", [True, False])
def test_failed_fork_can_recover_geometry_only_from_an_available_shared_draft(source_deleted):
    from src.utils.pip_drafts import draft_archive

    original = {"id": "original", "user_id": "creator", "user_type": "authenticated", "status": "failed",
                "model_used_3d": PIP_AGENT, "error_message": DRAFT_ERROR,
                "deleted_at": "2026-12-05" if source_deleted else None}
    fork = {"id": "fork", "generation_id": "fork", "user_id": "viewer", "user_type": "authenticated",
            "validation_source_id": "original"}
    bucket = Mock()
    bucket.download.side_effect = [FileNotFoundError(), b"saved draft"]
    storage = SimpleNamespace(
        get_generation=AsyncMock(return_value=original),
        client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket)),
    )
    if source_deleted:
        with pytest.raises(FileNotFoundError):
            asyncio.run(draft_archive(storage, fork))
        bucket.download.assert_called_once_with("fork/nova-draft.zip")
    else:
        assert asyncio.run(draft_archive(storage, fork)) == b"saved draft"
        assert bucket.download.call_args.args == ("original/nova-draft.zip",)


def test_validation_rejects_changes_to_unaffected_sections():
    from src.utils.pip_drafts import validate_preserved_sections

    model = "0 // Mast\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    validate_preserved_sections(model, model.replace("0 0 0 1", "0.0 0 0 1"), {"Mast"})
    with pytest.raises(ValueError, match="entire original section"):
        validate_preserved_sections(model, "", set())
    with pytest.raises(ValueError, match="outside the reported sections"):
        validate_preserved_sections(model, model.replace("1 4 ", "1 2 "), {"Mast"})


@pytest.mark.parametrize(("script", "validation"), [(None, False), ("source", False), ("source", True)])
def test_pip_run_budget_and_validation_recipe_query(monkeypatch, script, validation):
    findings = "Repair the draft.\n- floating: #3 feather"

    def start_build(prompt, run_dir, options, **kwargs):
        from decimal import Decimal
        from fable_agent.provider import Budget

        resolved = options.resolved(options.method)
        budget = Budget(resolved.budget_usd, resolved.model)
        budget.charge(Decimal("3"), {"kind": "prior model calls"})
        assert budget.output_allowance(100_000, 8192) == 8192
        assert budget.spent == Decimal("3")
        assert options.recipe_query == (findings if validation else None)
        assert options.verify_edit == bool(script and not validation)
        raise ValueError("stop before any model call")

    monkeypatch.setattr(fable, "start_build", start_build)
    with pytest.raises(ValueError, match="stop before"):
        fable._run(findings, FABLE_AGENTS[PIP_AGENT], 300, None, script, "key", None,
                   example_query="Validate and repair this model", pip_run=True,
                   validation_sections=frozenset() if validation else None)


@pytest.mark.parametrize("expired", [False, True])
def test_one_validation_and_one_ready_email_per_draft_with_refund(db, server, expired):
    from concurrent.futures import ThreadPoolExecutor
    from src.utils.generation_email import email_payload

    migrate_billing(db)
    db.execute("alter table generations add column validation_source_id uuid, add column name text, add column error_message text")
    db.execute("alter table auth.users add column if not exists email_confirmed_at timestamptz")
    for migration in (
        "20261005010000_generation_notification_email.sql",
        "20261005140000_generation_email_preview.sql",
        "20261102000000_automatic_generation_emails.sql",
        "20261104020000_generation_email_only_for_ai_builds.sql",
        "20261126020000_pip_model_call.sql",
        "20261205210000_pip_draft_notifications_and_validation.sql",
    ):
        db.execute((MIGRATION.parent / migration).read_text())
    uid, viewer = owner(db), owner(db)
    db.execute("update auth.users set email = 'builder@example.test', email_confirmed_at = now() where id = %s", (uid,))
    source = generate(db, uid, "pipModelCall")
    plain_failure = generate(db, uid, "pipModelCall")
    db.execute("update generations set status='failed', error_message='Worker interrupted' where id=%s", (plain_failure,))
    for _ in range(2):
        db.execute("update generations set status='failed', error_message=%s where id=%s", (DRAFT_ERROR, source))
    outbox = db.execute("select * from generation_email_outbox").fetchall()
    assert len(outbox) == 1 and outbox[0]["unverified_draft"]
    payload = email_payload({**outbox[0], "generation_id": source})
    assert f"?id={source}&exact=1" in payload["text"]
    assert "order its parts as-is, edit the model, or export it" in payload["html"]
    assert "draft is ready" in payload["subject"]

    def validate(account, draft):
        job = str(uuid4())
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            conn.execute("""insert into generations(id,user_id,user_type,endpoint,status,billing_livemode,
              billing_policy_version,validation_source_id)
              values(%s,%s,'authenticated','pipModelCall','started',true,2,%s)""", (job, account, draft))
        return job

    def race(account):
        try:
            return account, validate(account, source)
        except psycopg.errors.UniqueViolation:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [attempt for attempt in pool.map(race, (uid, viewer)) if attempt]
    (validator, job), = attempts
    assert wallet(db, validator)["monthly_remaining"] == 280
    other = viewer if validator == uid else uid
    assert wallet(db, other)["monthly_remaining"] == 300
    if expired:
        db.execute("update billing_credit_history set period_start=now()-interval '2 months' where reference=%s", (job,))
    for _ in range(2):
        db.execute("update generations set status='failed', error_message=%s where id=%s", (DRAFT_ERROR, job))
    assert wallet(db, validator)["monthly_remaining"] == (280 if expired else 300)
    assert wallet(db, validator)["bonus_remaining"] == (20 if expired else 0)
    refund = db.execute("select amount from billing_credit_history where kind='refund' and reference=%s", (job,)).fetchall()
    assert refund == [{"amount": 20}]
    assert db.execute("select count(*) n from generation_email_outbox").fetchone()["n"] == 1
    for draft in (source, job):
        with pytest.raises(psycopg.errors.UniqueViolation):
            validate(other, draft)


def test_validation_preserves_its_new_candidate_when_an_unchanged_section_was_modified(monkeypatch):
    original = "0 // Wing\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    candidate = original.replace("1 4", "1 2")

    def publish_candidate(prompt, folder, options, **kwargs):
        target = folder / "published"
        target.mkdir(parents=True)
        (target / "model.ldr").write_text(candidate)
        (target / "report.json").write_text(json.dumps({"ok": True, "errors": []}))
        (target / "bom.csv").write_text("part,count\n3001,1\n")
        return SimpleNamespace(published={"path": "published"}, status="published")

    monkeypatch.setattr(fable, "start_build", publish_candidate)
    with pytest.raises(fable.RejectedDraft, match="Download the unverified draft") as rejected:
        fable._run("Validate model", FABLE_AGENTS[PIP_AGENT], 100, None, "script", "test-key", Mock(),
                   pip_run=True, edit_source=original, validation_sections=frozenset({"Wing"}))
    with zipfile.ZipFile(io.BytesIO(rejected.value.archive)) as archive:
        assert archive.read("model.ldr").decode() == candidate
        assert "changed geometry" in json.loads(archive.read("verification.json"))["stopped"]


@pytest.mark.parametrize("requested,expected", [(None, None), (900, 900)])
def test_existing_guide_only_has_a_piece_limit_if_the_request_sets_one(monkeypatch, requested, expected):
    create, _ = start_recorder(monkeypatch)
    source = {"id": "imported", "endpoint": "uploadLdraw", "status": "completed", "ldr_url": "geometry",
              "user_type": "authenticated", "user_id": "another-builder"}
    monkeypatch.setattr(nova, "generation_storage", SimpleNamespace(get_generation=AsyncMock(return_value=source)))
    rows = [f"1 4 0 {-24 * n} 0 1 0 0 0 1 0 0 0 1 3005.dat" for n in range(1001)]
    model = "0 FILE main.ldr\n" + "\n0 STEP\n0 // Final insertion vector in LDraw axes: 0 1 0\n".join(rows)
    fable.generation_storage.download_file_from_storage = AsyncMock(return_value=model.encode())
    request = nova.PipModelCallRequest(prompt="Review the instructions", source_generation_id="imported",
                                       max_parts=requested)
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert create.await_args.kwargs["max_parts"] == expected


@pytest.mark.parametrize(("settings", "requested", "expected"), [
    ({}, None, None),
    ({}, 1250, 1250),
    ({"max_parts_configured": True}, None, 1000),
    ({"prompt": "Use at most 1000 pieces"}, None, 1000),
    ({"max_parts": 800}, None, 800),
])
def test_pip_edits_only_inherit_requested_limits(monkeypatch, settings, requested, expected):
    create, _ = start_recorder(monkeypatch)
    source = {"id": "old", "status": "completed", "endpoint": "pipModelCall",
              "model_used_3d": PIP_AGENT, "user_id": ACCOUNT["user_id"],
              "user_type": "authenticated", "max_parts": 1000, **settings}
    monkeypatch.setattr(nova, "generation_storage", SimpleNamespace(get_generation=AsyncMock(return_value=source)))
    monkeypatch.setattr(fable, "_source_design", AsyncMock(return_value=fable.Design(CABIN, ())))
    request = nova.PipModelCallRequest(prompt="Add a roof", source_generation_id="old", max_parts=requested)
    asyncio.run(nova.nova_to_bricks(request, ACCOUNT))
    assert request.max_parts == create.await_args.kwargs["max_parts"] == expected


def test_retired_compact_mustang_revisions_use_the_saved_customer_export():
    row = b"1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat"
    script, geometry = asyncio.run(fable._editable_export("vehicle_model('mustang-1967-v1')", row))
    assert "vehicle_model" not in script and "place_ldu('3001', 4" in script
    assert geometry == row.decode()
    assert asyncio.run(fable._editable_export("brick()", row)) == ("brick()", row.decode())


@pytest.mark.parametrize("agent,message", [
    ("nova", "Instruction verification failed. Download the unverified draft and its failed checks."),
    (AGENT, DRAFT_ERROR),
])
def test_nova_and_fable_drafts_are_public_by_link_and_owner_can_edit(monkeypatch, tmp_path, agent, message):
    model = "0 Draft\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    (tmp_path / "model.ldr").write_text(model)
    storage, _ = web_storage(monkeypatch)
    row = {"id": "draft", "generation_id": "draft", "status": "failed", "endpoint": "novaToBricks",
           "model_used_3d": agent, "user_id": ACCOUNT["user_id"], "user_type": "authenticated",
           "error_message": message, "mpd_url": "stale.mpd", "name": "Private draft"}
    storage.get_generation = AsyncMock(return_value=row)
    storage.create_generation = AsyncMock(return_value="edit")
    download = storage.client.storage.from_("generation-output").download
    download.return_value = fable._draft_archive(tmp_path)
    monkeypatch.setattr(nova, "generation_storage", storage)
    monkeypatch.setattr(model_read, "generation_storage", storage)
    monkeypatch.setattr(model_read, "draft_credit_refunded", AsyncMock(return_value=False))
    request = model_read.GetGenerationRequest(generation_id="draft")
    visitor = asyncio.run(model_read.get_generation(request, {}))
    assert visitor.is_shared_draft and visitor.is_unverified_draft and visitor.ldr_content == model
    assert visitor.mpd_url is None and not visitor.orderable and not visitor.name
    download.assert_called_once_with("draft/nova-draft.zip")
    owner = asyncio.run(model_read.get_generation(request, ACCOUNT))
    assert owner.is_unverified_draft and owner.orderable and owner.ldr_content == model and owner.mpd_url is None
    buyer = asyncio.run(model_read.get_generation(request, {}, instruction_access=True))
    assert buyer.ldr_content == model and not buyer.orderable and not buyer.name
    jobs = []
    monkeypatch.setattr(fable, "_ready", lambda *args: True)
    monkeypatch.setattr(fable, "run_with_output", lambda *args, **kwargs: jobs.append(args))
    monkeypatch.setattr(fable, "start_generation_task", lambda *args: None)
    asyncio.run(nova.nova_to_bricks(nova.PipModelCallRequest(prompt="Change its color", generation_id="draft"), ACCOUNT))
    assert "place_ldu('3001', 4" in jobs[0][5].script
    assert not storage.create_generation.await_args.kwargs.get("validation_source_id")


def test_set_chassis_uses_the_request_title_inside_the_generation_budget(monkeypatch):
    def publish(prompt, folder, options, **kwargs):
        target = folder / "published" / "001"
        target.mkdir(parents=True)
        (target / "model.ldr").write_text("0 Test car\n")
        (target / "build.py").write_text("# Test body\n")
        return SimpleNamespace(published={"path": "published/001", "set_chassis": True})

    monkeypatch.setattr(fable, "start_build", publish)
    built = fable._run("Build guidance", FABLE_AGENTS[PIP_AGENT], None, None, None, "key", lambda *_: None,
                       pip_run=True, example_query="Create a 20cm wide off road car")
    assert built.vehicle_title == "Off road car"
