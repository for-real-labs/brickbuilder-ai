import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
from PIL import Image

from fable_agent import app
from fable_agent.bedrock_provider import ERGO_MODEL, ERGO_VISION_MODEL, ErgoClient
from fable_agent.lean import LEAN_TOOLS
from fable_agent.provider import ProviderError, price_usage
from fable_agent.session import Session

from fable_agent_support import CABIN, FakeClient, FakeRenderer, InlineRunner, World, reply, tool_use


def test_ergo_runs_text_only_function_calls_on_bedrock(monkeypatch):
    monkeypatch.setenv("BEDROCK_ERGO_REGION", "us-west-2")

    def respond(request):
        assert str(request.url) == "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1/responses"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "us.amazon.ergo-1.0"
        assert body["reasoning"] == {"effort": "medium"}
        assert body["store"] is False
        assert body["input"][0]["content"] == [{"type": "input_text", "text": "A cabin"}]
        assert [tool["name"] for tool in body["tools"]] == [tool["name"] for tool in LEAN_TOOLS]
        return httpx.Response(200, json={
            "status": "completed",
            "output": [{"type": "function_call", "call_id": "call_1", "name": "finish",
                        "arguments": '{"title":"Cabin","summary":"A cabin."}'}],
            "usage": {"input_tokens": 1000, "output_tokens": 100, "input_tokens_details": {"cached_tokens": 400}},
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        client = ErgoClient("test-key", effort="medium", http=http)
        result = client.send("System prompt", LEAN_TOOLS, [{"role": "user", "content": "A cabin"}], max_tokens=8192)
        assert result.model == ERGO_MODEL and result.stop_reason == "tool_use"
        assert result.content[0]["input"]["title"] == "Cabin"
        assert price_usage(result.model, result.usage) == Decimal("0.0010032")
        with pytest.raises(ProviderError, match="text input only"):
            client.send("System prompt", [], [{"role": "user", "content": [{"type": "image", "source": {
                "type": "base64", "media_type": "image/jpeg", "data": "aW1hZ2U="}}]}], max_tokens=8192)


def test_ergo_build_uses_photo_and_render_descriptions_and_records_both_models(tmp_path, monkeypatch):
    world = World(tmp_path / "world")
    bench = app.Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    photo = tmp_path / "source.jpg"
    Image.new("RGB", (12, 12), "blue").save(photo)
    captions = ["A small blue cabin.", "The wall color matches the cabin."]
    vision = FakeClient([replace(reply({"type": "text", "text": caption}), model=ERGO_VISION_MODEL)
                         for caption in captions])
    vision.model = ERGO_VISION_MODEL
    monkeypatch.setattr(app, "_ergo_vision_client", lambda: vision)
    designer = FakeClient([
        replace(reply(tool_use("build", code=CABIN, notes="Two courses.")), model=ERGO_MODEL),
        replace(reply(tool_use("finish", title="Blue cabin", summary="A small cabin.")), model=ERGO_MODEL),
    ])
    designer.model = ERGO_MODEL

    result = app.start_build("Build my cabin from this photo.", tmp_path / "run",
                             app.Options(model=ERGO_MODEL, method="lean-v2"),
                             reference=photo, client=designer, workbench=bench)

    assert result.published is not None
    for request, caption in zip(designer.requests, captions, strict=True):
        content = request["messages"][0]["content"]
        assert all(block["type"] == "text" for block in content)
        assert "Build my cabin from this photo." in content[0]["text"]
        assert caption in content[-1]["text"]
    assert any(block["type"] == "image" for block in vision.requests[0]["messages"][0]["content"])
    assert any("Current model render:" in block.get("text", "")
               for block in vision.requests[1]["messages"][0]["content"])
    usage = Session.load(tmp_path / "run").meta["usage"]
    assert [entry["model"] for entry in usage] == [ERGO_VISION_MODEL, ERGO_MODEL] * 2
    assert sum(entry.get("purpose") == "visual observations" for entry in usage) == 2
