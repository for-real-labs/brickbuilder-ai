"""Offline coverage for Pip Premium. No provider or installed LDraw library needed."""

import json
import runpy
import sys
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pytest

from pip_premium import agent, kit
from pip_premium.geometry import Library, expand, sections
from pip_premium.references import Shelf, matches
from pip_premium.tools import Studio
from pip_premium.workspace import Workspace, validate

BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 123.dat"
MODEL = f"0 FILE main.ldr\n{BRICK}\n0 NOFILE"
NESTED = (
    "0 FILE Parent.ldr\n"
    "1 4 10 0 0 0 -1 0 1 0 0 0 0 1 My Wing.ldr\n"
    "0 FILE My Wing.ldr\n"
    "1 16 30 0 0 1 0 0 0 1 0 0 0 1 123.dat\n"
)


def test_premium_module_help(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["pip_premium", "--help"])
    with pytest.raises(SystemExit) as result:
        runpy.run_module("pip_premium", run_name="__main__")
    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "python -m pip_premium" in help_text
    assert "Pip Premium" in help_text


@pytest.fixture()
def library(tmp_path):
    (tmp_path / "parts").mkdir()
    (tmp_path / "p").mkdir()
    (tmp_path / "LDConfig.ldr").write_text("0 !COLOUR Red CODE 4 VALUE #FF0000 EDGE #333333")
    (tmp_path / "parts/123.dat").write_text("0 Test Gear 3 x 2\n1 16 5 0 0 1 0 0 0 1 0 0 0 1 quad.dat\n")
    (tmp_path / "p/quad.dat").write_text("4 16 -10 -10 0 10 -10 0 10 10 0 -10 10 0")
    return Library(tmp_path)


def test_transform_inheritance_and_geometry(library):
    (part,) = expand(sections(NESTED))
    assert part.color == 4
    np.testing.assert_allclose(part.xyz, [10, 30, 0])
    np.testing.assert_allclose(part.rotation, np.array(kit.rz(90)).reshape(3, 3), atol=1e-6)
    np.testing.assert_allclose(library.bounds("123.dat"), [[-5, -10, 0], [15, 10, 0]])
    assert library.mesh("123.dat")[0].shape == (2, 3, 3)


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        BRICK.replace("0 0 0", "nan 0 0", 1),
        "1 4 0",
        "0 FILE x\n0 FILE x",
        "0 FILE main.ldr\n" + BRICK.replace("123.dat", "main.ldr"),
    ],
)
def test_invalid_mpd(invalid):
    with pytest.raises(ValueError):
        expand(sections(invalid))


def test_publication_requires_library_parts_unique_poses_and_rotations(library):
    studio = Studio(library, {}, {})
    for model, reason in [
        (BRICK + "\n" + BRICK, "Duplicate"),
        (BRICK.replace("123.dat", "../123.dat"), "unknown"),
        (BRICK.replace("1 0 0", "2 0 0", 1), "shear"),
        (BRICK.replace("1 0 0", "-1 0 0", 1), "reflection"),
    ]:
        studio.write_file("model.mpd", model)
        assert reason in studio.check_model()["error"]
        with pytest.raises(ValueError, match=reason):
            studio.publish_model()
        assert not studio.published


def test_unchanged_model_is_rechecked_when_stock_rules_change(library):
    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", MODEL)
    assert studio.check_model()["steps"]

    def out_of_stock(parts):
        raise ValueError(f"No stock for {parts[0].name}")

    studio.validate_parts = out_of_stock
    assert studio.check_model()["error"] == "No stock for 123.dat"
    with pytest.raises(ValueError, match="No stock"):
        studio.publish_model()
    assert not studio.published


def test_kit(tmp_path):
    path = tmp_path / "nested.mpd"
    model = kit.Model()
    model.add("child.ldr", 4, 20, 20, 0, kit.mul(kit.rx(0), kit.rz(90)))
    model.add(123, 16, 30, 0, 0, group="child.ldr")
    model.save(path)
    (piece,) = expand(sections(path.read_text()))
    assert piece.name == "123.dat"
    assert list(kit.read(path))[-1][0] == "123"
    np.testing.assert_allclose(piece.xyz, [20, 50, 0])


def test_search_extract_and_preview(tmp_path, library):
    (tmp_path / "raptor.mpd").write_text(NESTED)
    (tmp_path / "decoy.mpd").symlink_to(tmp_path / "raptor.mpd")
    studio = Studio(library, {}, {}, Shelf(tmp_path))
    assert len(studio.actions) == 22
    assert len(studio.find_refs()) == 1
    (path,) = studio.find_refs("raptor")
    assert path not in studio.list_files()
    assert studio.extract_ref(path)["count"] == 1
    assert studio.read_file(path) == NESTED.strip()
    (key,) = studio.find_blueprint("wings")
    studio.use_blueprint(key, "part.ldr")
    assert studio.check_model("part.ldr")["parts"] == 1
    assert "123.dat" in studio.search_parts_semantic("cog")
    assert studio.find_parts("123,000")["000"] == "unknown"
    assert not matches("owl", {"a": "bowl"}, 5)
    image = studio.render_model(path)
    assert image[1]["source"]["media_type"] == "image/jpeg"
    assert image[1] == studio.view_image("view-1.jpg")[0]
    pixels = np.asarray(studio.views["view-1.jpg"])
    assert pixels[:, :, 1].min() < 50


@pytest.mark.parametrize("name", ["/tmp/a.py", "abc/../def.txt", ".env", "../a.py", "a\\b.txt", "a/.file.py"])
def test_confine_paths(name):
    with pytest.raises(ValueError):
        validate(name)


def test_no_host_shell_or_persistent_reference_edits(library):
    studio = Studio(library, {"refs/a.mpd": MODEL}, {})
    with pytest.raises(ValueError):
        studio.edit_file("refs/a.mpd", BRICK, "")
    with pytest.raises((ValueError, KeyError)):
        studio.run_shell("cat /etc/hosts")
    assert "FILE" in studio.run_shell("grep FILE refs/a.mpd")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS sandbox smoke test")
def test_sandbox_denies_host_files_process_network_and_secrets(tmp_path, monkeypatch):
    secret = tmp_path / "secret"
    secret.write_text("not for this process")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    w = Workspace({"refs/example.mpd": MODEL})
    w.run("import os; assert 'ANTHROPIC_API_KEY' not in os.environ; open('a.py','w').write('x=42')")
    assert w.run("import a; print(a.x)") == "42\n"
    for code in [
        f"open({str(secret)!r}).read()",
        "import subprocess; subprocess.run(['/bin/ls'])",
        "import socket; socket.socket().connect(('127.0.0.1', 9))",
    ]:
        with pytest.raises(ValueError, match="Operation not permitted"):
            w.run(code)
    w.run(f"import os; os.symlink({str(secret)!r},'leak.txt')")
    assert "leak.txt" not in w.files


def test_fail_closed_on_unsupported_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "unsupported")
    with pytest.raises(RuntimeError, match="macOS"):
        Workspace({}).run("pass")


def test_price_includes_cache_and_ceiling():
    usage = {
        "input_tokens": 4,
        "cache_creation_input_tokens": 3328,
        "cache_read_input_tokens": 100,
        "output_tokens": 423,
    }
    assert agent.price(usage) == Decimal("0.025136")
    for bad in [{}, {"output_tokens": -1, "input_tokens": 3}, {**usage, "cache_read_input_tokens": None}]:
        with pytest.raises(ValueError):
            agent.price(bad)
    for count in [5000, 10000, 70000, 140000]:
        for cents in range(1, 151):
            remaining = Decimal(cents) / 100
            maximum = agent.allowance(remaining, count)
            assert maximum == 0 or (count * 5 + maximum * 20) <= remaining * agent.MILLION
    assert agent.allowance(Decimal(1), 200000) == 0
    assert agent.allowance(Decimal(5), 200000) == 128_000


class Messages:
    expected_prompt = "test"

    def __init__(self):
        self.turns = 0

    def count_tokens(self, **kwargs):
        return SimpleNamespace(input_tokens=5000)

    @contextmanager
    def stream(self, **kwargs):
        initial = kwargs["messages"][0]["content"]
        if isinstance(initial, list):
            assert initial[0]["text"] == "test"
            assert sum(block["type"] == "image" for block in initial) == 2
        else:
            assert initial == self.expected_prompt
        assert kwargs["max_tokens"] <= agent.OPUS_OUTPUT
        self.turns += 1
        if self.turns == 1:
            calls = [("write_file", {"path": "model.mpd", "text": MODEL}), ("check_model", {})]
        else:
            if not isinstance(initial, list):
                assert len(kwargs["messages"][-1]["content"]) == 2
            calls = [("publish_model", {"notes": "done"})]
        content = [
            SimpleNamespace(type="tool_use", id=str(n), input=params, name=name)
            for n, (name, params) in enumerate(calls)
        ]
        usage = SimpleNamespace(model_dump=lambda **_: {"input_tokens": 5000, "output_tokens": 100})
        reply = SimpleNamespace(model=agent.MODEL, usage=usage, content=content, stop_reason="tool_use")
        yield SimpleNamespace(get_final_message=lambda: reply)


def test_large_part_guidance_preserves_scale_and_user_limits(tmp_path, library):
    from pip_premium.generation import _brief
    from pip_premium.large_parts import SYSTEM_BRIEF

    class DesignMessages(Messages):
        @contextmanager
        def stream(self, **kwargs):
            if self.turns == 0:
                system = kwargs["system"]
                assert "1000–2000 pieces" not in system
                assert "Design to pass Standard" not in system
                assert "largest well-fitting part" in system
                assert "Keep that scale and richness" in system
                assert "Use small pieces" in system
                assert "Use at most 50 physical pieces" in kwargs["messages"][0]["content"]
            with super().stream(**kwargs) as stream:
                yield stream

    prompt = _brief("A sculpture", [], None, 50, {})
    client = SimpleNamespace(messages=DesignMessages())
    client.messages.expected_prompt = prompt
    studio = Studio(library, {}, {})
    agent.run(client, studio, prompt, tmp_path, system_brief=SYSTEM_BRIEF)
    assert studio.published and client.messages.turns == 2
    assert studio.instructions.startswith("0 Pip Premium")


def test_one_conversation_and_local_publish(tmp_path, library):
    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=Messages())
    assert agent.run(client, studio, "test", tmp_path) == Decimal(".044")
    assert client.messages.turns == 2
    assert (tmp_path / "model.mpd").read_text() == MODEL
    assert (tmp_path / "model.ldr").read_text().splitlines()[-2:] == [BRICK, "0 STEP"]
    assert (tmp_path / "notes.txt").read_text() == "done"
    assert json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])["published"]


def test_budget_stop_keeps_draft_separate(tmp_path, library):
    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=Messages())
    with pytest.raises(ValueError):
        agent.run(client, studio, "test", tmp_path, agent.MAX_SPEND + Decimal("0.01"))
    assert client.messages.turns == 0
    assert agent.run(client, studio, "test", tmp_path, Decimal(".045")) == Decimal(".022")
    assert client.messages.turns == 1
    assert (tmp_path / "draft.mpd").exists()
    assert not (tmp_path / "model.mpd").exists()


def test_export_is_local_and_rolls_up_nested_parts(library, tmp_path):
    from pip_premium.export import export

    export(
        tmp_path,
        library,
        NESTED.replace("0 FILE My Wing", "1 4 40 0 0 1 0 0 0 1 0 0 0 1 My Wing.ldr\n0 FILE My Wing"),
    )
    assert "123.dat,4,2" in (tmp_path / "parts.csv").read_text()
    assert json.loads((tmp_path / "report.json").read_text())["sections"] == 2
    assert (tmp_path / "preview.png").exists()


def test_compaction_uses_remaining_budget_and_preserves_files(tmp_path, library):
    class LongHistory(Messages):
        def count_tokens(self, **kwargs):
            return SimpleNamespace(input_tokens=60000 if len(kwargs["messages"]) > 1 else 5000)

    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=LongHistory())
    assert agent.run(client, studio, "test", tmp_path, Decimal(".10")) == Decimal(".044")
    assert client.messages.turns == 2
    assert (tmp_path / "model.mpd").read_text() == MODEL
    rows = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert sum(1 for r in rows if r.get("checkpoint")) == 1
    assert rows[-1]["published"]
    caps = [r["max_tokens"] for r in rows if "turn" in r]
    assert 0 < caps[1] < caps[0]


def test_failed_tool_is_reported_to_model(library):
    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", BRICK.replace("123.dat", "missing.dat"))
    result = studio.execute(SimpleNamespace(name="render_model", id="v", input={}))
    assert result["is_error"] and "No known parts" in result["content"][0]["text"]
    assert not studio.published


def test_short_checkpoint_keeps_prompt_and_views_but_omits_script_text(library):
    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", MODEL)
    studio.write_file("source.py", "print('design snapshot')")
    full = agent.checkpoint(studio, "test", Decimal(".32"))
    small = agent.checkpoint(studio, "test", Decimal(".07"), concise=True)
    assert "design snapshot" in full[0]["content"][1]["text"]
    assert "design snapshot" not in small[0]["content"][1]["text"]
    assert small[0]["content"][0]["text"] == "test"
    assert sum(b["type"] == "image" for b in small[0]["content"]) == 2
    assert studio.read_file("source.py") == "print('design snapshot')"


def test_packaged_mpds_preserve_assemblies_authors_and_known_problem_sets(library):
    from pathlib import Path
    from zipfile import ZipFile

    from pip_agent.examples.premium_library import ARCHIVE, SetShelf

    events = []
    shelf = SetShelf(lambda kind, data: events.append((kind, data)))
    studio = Studio(library, {}, {}, shelf)
    blocked = {
        s.split("-")[0]
        for s in (Path(__file__).parents[1] / "scripts/omr-excluded-examples.txt").read_text().splitlines()
    }
    assert len(shelf.paths) >= 1500 and len(shelf.assemblies) > 16000
    with ZipFile(ARCHIVE) as archive:
        for path, entry in shelf.paths.items():
            assert entry["file"].split("-")[0] not in blocked
            text = archive.read(path)
            assert b"0 Author:" in text and b"0 !LICENSE" in text
    for number in ("40354", "5770"):
        path = next(iter(studio.find_refs(number)))
        assert studio.extract_ref(path)["count"] > 50
        assert not any(n.endswith(".dat") for n in sections(studio.ws.read(path)))
    assert events[-1][0] == "example_selection" and len(events[-1][1]["presented"]) == 2
    with pytest.raises(KeyError):
        shelf.load("../../.env")


def test_checkpoints_preserve_photo_and_inventory(library):
    from pip_premium.generation import _brief
    from src.utils.parts_inventory import PartsInventory

    files = {}
    inventory = PartsInventory(name="selected", parts=[{"part_id": "123", "color_id": 4, "quantity": 1}])
    brief = _brief("build", [b"jpeg"], inventory, 1, files)
    assert "123,4,1" in files["refs/inventory.csv"] and "at most 1" in brief[0]["text"]
    studio = Studio(library, files, {})
    studio.write_file("model.mpd", MODEL)
    content = agent.checkpoint(studio, brief, Decimal(".20"))[0]["content"]
    assert len(brief) == 2 and content[:2] == brief
    assert brief[1]["source"]["data"] == "anBlZw=="


def test_linux_rejects_shared_account(monkeypatch):
    from pip_agent import sandbox_account

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sandbox_account, "script_account", lambda: SimpleNamespace(separate=False))
    with pytest.raises(RuntimeError, match="separate Linux"):
        Workspace({}).run("pass")


def test_production_studio_honors_limits_and_exports_only_physical_parts(tmp_path, monkeypatch, library):
    from contextlib import nullcontext

    from pip_premium import generation
    from src.requests import pipToBricks
    from src.utils.building_agents import PIP_AGENT, PIP_CONFIGS, PREMIUM
    from src.utils.parts_inventory import PartsInventory

    events = []
    monkeypatch.setenv("PIP_PREMIUM_METHOD", "single-pass")
    monkeypatch.setattr(Workspace, "run", lambda self, code: "OK")
    monkeypatch.setattr(generation, "_library", lambda: library)
    monkeypatch.setattr(generation, "studio_preview", lambda root, **kwargs: None)
    monkeypatch.setattr(pipToBricks, "start_build", lambda *a, **k: pytest.fail("Legacy Premium path"))
    inventory = PartsInventory(name="selected", parts=[{"part_id": "123", "color_id": 4, "quantity": 1}])

    @contextmanager
    def stream(**kwargs):
        assert kwargs["messages"][0]["content"][1]["source"]["data"] == "anBlZw=="
        assert kwargs["output_config"]["effort"] == ("high" if "tools" in kwargs else "low")
        calls = [
            ("write_file", {"path": "model.mpd", "text": MODEL.replace("1 4 ", "1 1 ")}),
            ("publish_model", {}),
            ("write_file", {"path": "model.mpd", "text": BRICK + "\n" + BRICK}),
            ("publish_model", {}),
            ("write_file", {"path": "model.mpd", "text": NESTED + "0 // private note"}),
            ("publish_model", {}),
        ]
        if "tools" not in kwargs:
            calls = []
        elif kwargs["tools"][0]["name"] == "describe":
            calls = OBSERVATION
        elif kwargs["tools"][0]["name"] == "assess":
            calls = assess("new", True)
        else:
            assert "Pip Premium" in kwargs["system"] and len(kwargs["tools"]) == 22
        content = [
            SimpleNamespace(type="tool_use", name=n, input=args, id=str(i))
            for i, (n, args) in enumerate(calls)
        ]
        counters = {
            "input_tokens": 5000,
            "output_tokens": 100,
            "cache_creation_input_tokens": 1000,
            "cache_read_input_tokens": 250,
        }
        reply = SimpleNamespace(
            model=agent.MODEL,
            content=content,
            stop_reason="tool_use",
            usage=SimpleNamespace(model_dump=lambda **_: counters),
        )
        yield SimpleNamespace(get_final_message=lambda: reply)

    def client(**kwargs):
        assert kwargs["api_key"] == "test" and kwargs["max_retries"] == 0
        messages = SimpleNamespace(count_tokens=lambda **_: SimpleNamespace(input_tokens=5000), stream=stream)
        return nullcontext(SimpleNamespace(messages=messages))

    monkeypatch.setattr(generation, "Anthropic", client)
    built = pipToBricks._run(
        "build",
        PIP_CONFIGS[PIP_AGENT].using(PREMIUM),
        1,
        [b"jpeg"],
        None,
        "test",
        lambda kind, data: events.append((kind, data)),
        inventory=inventory,
        pip_run=True,
    )
    assert built.ldraw.splitlines()[-2:] == ["1 4 10 30 0 0 -1 0 1 0 0 0 0 1 123.dat", "0 STEP"]
    assert "private note" not in built.ldraw
    assert "place_ldu('123'" in built.script and "private note" not in built.script
    assert built.preview.startswith(b"\x89PNG")
    assert [data["usage"] for kind, data in events if kind == "turn"] == [
        {
            "model": agent.MODEL,
            "estimated_cost_usd": "0.02705",
            "input_tokens": 5000,
            "output_tokens": 100,
            "cache_write_tokens": 1000,
            "cache_read_tokens": 250,
        }
    ] * 4
    assert sum(kind == "tool_call" for kind, _ in events) == 6
    assert events[-1][0] == "studio_render"


def test_premium_unpublished_draft_has_only_sanitized_geometry_and_no_design_code(library, tmp_path):
    from pip_premium.generation import UnpublishedDraft, _save_draft

    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", NESTED + "0 // arbitrary notes")
    with pytest.raises(UnpublishedDraft):
        _save_draft(tmp_path, studio)
    assert (tmp_path / "model.ldr").read_text() == "1 4 10 30 0 0 -1 0 1 0 0 0 0 1 123.dat"
    assert not json.loads((tmp_path / "verification.json").read_text())["passed"]
    assert "123.dat,4,1" in (tmp_path / "parts.csv").read_text()
    studio.write_file("model.mpd", BRICK.replace("123.dat", "../invalid.dat"))
    _save_draft(tmp_path, studio)


class ReviewMessages:
    """Simulated Opus calls. A transcript may include one or more design and review passes."""

    def __init__(self, *replies):
        self.replies = iter(replies)
        self.requests = []

    def count_tokens(self, **request):
        assert request["model"] == agent.MODEL == "claude-opus-5-6"
        return SimpleNamespace(input_tokens=5000)

    @contextmanager
    def stream(self, **request):
        assert request["model"] == agent.MODEL and request["service_tier"] == "standard_only"
        self.requests.append(request)
        if "tools" not in request:
            assert request["output_config"]["effort"] == "low"
            assert request["max_tokens"] == 1100
            yield SimpleNamespace(get_final_message=lambda: SimpleNamespace(
                model=agent.MODEL, stop_reason="end_turn",
                content=[SimpleNamespace(type="text", text="Smooth curves and gold highlights.")],
                usage=SimpleNamespace(model_dump=lambda **_: {"input_tokens": 5000, "output_tokens": 100}),
            ))
            return
        calls = next(self.replies)
        if isinstance(calls, Exception):
            raise calls
        content = [SimpleNamespace(type="tool_use", id=str(i), name=name, input=params)
                   for i, (name, params) in enumerate(calls)]
        usage = SimpleNamespace(model_dump=lambda **_: {"input_tokens": 5000, "output_tokens": 100})
        message = SimpleNamespace(model=agent.MODEL, usage=usage, content=content,
                                  stop_reason="tool_use" if content else "end_turn")
        yield SimpleNamespace(get_final_message=lambda: message)


OBSERVATION = [("describe", {"subject": "Red gear", "profile": "round", "palette": "red",
                                 "landmarks": "spokes", "display": "fixed",
                                 "architecture": "gear mounted on an axle",
                                 "features": [{"set": "gear", "feature": "gear", "parts": "axle"}]})]


def propose(text):
    return [("write_file", {"path": "model.mpd", "text": text}), ("publish_model", {})]


def assess(choice, complete=False):
    return [("assess", {"choice": choice, "complete": complete, "feedback": "Keep the spokes."})]


def refined_build(tmp_path, library, *outputs, limit="2", prompt="A red gear"):
    from pip_premium import refinement
    from src.utils.parts_catalog import PartsCatalog

    stock = PartsCatalog.from_csv("part_id,color_id,max_quantity\n123,4,1\n")
    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=ReviewMessages(*outputs))
    events = []
    cost = refinement.run(client, studio, prompt, tmp_path, Decimal(limit),
                          inventory=stock, on_event=lambda *event: events.append(event))
    return studio, cost, client.messages.requests, [data["usage"] for k, data in events if k == "turn"]


def test_museum_brief_reaches_planning_and_build_without_changing_review(tmp_path, library, monkeypatch):
    from pip_premium import art_direction, refinement
    from src.utils.parts_catalog import PartsCatalog

    stock = PartsCatalog.from_csv("part_id,color_id,max_quantity\n123,4,1\n")
    monkeypatch.setattr(refinement, "_catalog", lambda *_: stock)
    prompt = "bug on a branch"
    messages = ReviewMessages(OBSERVATION, propose(MODEL), assess("new", True))
    refinement.run(SimpleNamespace(messages=messages), Studio(library, {}, {}), prompt, tmp_path)
    planning, design, review = messages.requests
    for request in (planning, design):
        content = request["messages"][0]["content"]
        assert content[0]["text"] == prompt
        assert art_direction.RAINBOW_STAG in content[1]["text"]
    assert review["messages"][0]["content"][0]["text"] == prompt
    assert art_direction.RAINBOW_STAG not in str(review)


def test_refinement_passes_keep_reference_review_each_candidate_and_meter_once(tmp_path, library):
    from pip_premium.generation import _brief
    from pip_premium.large_parts import SYSTEM_BRIEF
    from pip_premium.subject import design_brief

    assert "largest well-fitting part" in design_brief(SYSTEM_BRIEF, True)
    prompt = _brief("A red gear", [b"reference"], None, 12, {})
    studio, cost, calls, usage = refined_build(
        tmp_path, library, OBSERVATION, propose(MODEL), assess("neither"),
        propose(NESTED), assess("new"), propose(MODEL), assess("earlier", True), prompt=prompt,
    )
    assert studio.published[0] == NESTED == studio.ws.read("model.mpd")
    assert (tmp_path / "model.mpd").read_text() == NESTED
    assert (tmp_path / "model.ldr").read_text().splitlines() == studio.instructions.splitlines()
    assert len(calls) == len(usage) == 8
    assert calls[0]["messages"][0]["content"] == prompt
    assert "Smooth curves and gold highlights." in calls[1]["messages"][0]["content"][2]["text"]
    assert "Smooth curves and gold highlights." in calls[2]["messages"][0]["content"][2]["text"]
    assert "Smooth curves and gold highlights." not in str(calls[-1])
    assert cost == sum(Decimal(item["estimated_cost_usd"]) for item in usage) == Decimal("0.176")
    assert all(item["model"] == agent.MODEL for item in usage)
    assert all(request["messages"][0]["content"][:2] == prompt for request in calls)
    for i in (4, 6):
        assert "Keep the spokes" not in calls[i]["system"]
        assert "Keep the spokes" in calls[i]["messages"][0]["content"][4]["text"]
    assert sum(b["type"] == "image" for b in calls[-1]["messages"][0]["content"]) == 9
    assert all("stand.ldr" not in calls[i]["system"] for i in (2, 4, 6))
    rows = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert [row["published"] for row in rows if "published" in row] == [True]
    assert Decimal(rows[-1]["spent_usd"]) == cost


@pytest.mark.parametrize("bad", [[], assess("earlier"), assess("neither"), [("assess", {"choice": "new"})]])
def test_missing_or_rejected_identity_never_publishes_a_structurally_valid_substitute(tmp_path, library, bad):
    studio, _, _, _ = refined_build(tmp_path, library, OBSERVATION, propose(MODEL), bad, [], [])
    assert studio.published is None and studio.instructions is None
    assert not (tmp_path / "model.mpd").exists() and (tmp_path / "draft.mpd").exists()


def test_provider_failure_during_revision_cannot_export_an_incomplete_design(tmp_path, library):
    import httpx
    from anthropic import APIConnectionError

    error = APIConnectionError(request=httpx.Request("POST", "https://test.invalid"))
    with pytest.raises(APIConnectionError):
        refined_build(tmp_path, library, OBSERVATION, propose(MODEL), assess("new"), error)
    assert not (tmp_path / "model.ldr").exists()


def test_last_checked_design_is_recovered_and_still_needs_a_review(tmp_path, library):
    calls = [("write_file", {"path": "model.mpd", "text": MODEL}), ("check_model", {}),
             ("write_file", {"path": "model.mpd", "text": "0 invalid"})]
    studio, _, requests, _ = refined_build(tmp_path, library, OBSERVATION, calls, [], assess("new", True))
    assert len(requests) == 5 and studio.published[0] == MODEL


@pytest.mark.parametrize("prompt,wrap", [
    ("Master sword from zelda", "crossed"),
    ("Master Sword from Zelda with a four-sided grip", "four-sided"),
])
def test_approved_sword_recipe_needs_only_one_opus_review(tmp_path, library, monkeypatch, prompt, wrap):
    from pip_premium import refinement

    def seed(studio, frame):
        assert studio.require_lift and frame["wrap"] == wrap
        assert frame["mark"] == "three triangles in a pyramid"
        studio.published = (MODEL, "fixture")
        studio.instructions = BRICK
        return True

    monkeypatch.setattr(refinement, "_frame", seed)
    studio = Studio(library, {}, {})
    messages = ReviewMessages(assess("new", complete=True))
    refinement.run(SimpleNamespace(messages=messages), studio, prompt, tmp_path)
    assert studio.published[0] == MODEL
    assert len(messages.requests) == 1
    request = messages.requests[0]
    assert request["tools"][0]["name"] == "assess"
    blocks = request["messages"][0]["content"]
    assert blocks[0]["text"] == prompt
    assert sum(b["type"] == "image" for b in blocks) == 4


@pytest.mark.parametrize("limit", ["inventory", "max_parts"])
def test_sword_recipe_cannot_bypass_limits(tmp_path, library, monkeypatch, limit):
    from pip_premium import refinement
    from src.utils.parts_catalog import PartsCatalog

    stock = PartsCatalog.from_csv("part_id,color_id,max_quantity\n123,4,1\n")
    monkeypatch.setattr(refinement, "_catalog", lambda *_: stock)
    constraints = {"max_parts": 3} if limit == "max_parts" else {"inventory": stock}
    monkeypatch.setattr(refinement, "_frame", lambda *_: pytest.fail("constrained frame"))
    messages = ReviewMessages(OBSERVATION, propose(MODEL), assess("new", True))
    studio = Studio(library, {}, {})
    refinement.run(SimpleNamespace(messages=messages), studio, "Master sword from zelda", tmp_path, **constraints)
    assert messages.requests[1]["tools"][0]["name"] == "describe"
    assert len(messages.requests) == 4


def test_invalid_observations_and_unpriced_calls_stop_before_design(tmp_path, library):
    studio, _, calls, _ = refined_build(tmp_path, library, [("describe", {"subject": "x"})])
    assert not studio.published and len(calls) == 2
    with pytest.raises(ValueError):
        refined_build(tmp_path, library, limit="4.01")
    session = agent.Session(None, tmp_path, Decimal("0.05"), None)
    with pytest.raises(ValueError, match="allowance"):
        session.send({"model": agent.MODEL}, 20000, 100)
    with pytest.raises(ValueError, match="allowance"):
        session.send({"model": "unexpected"}, 100, 100)


def test_refinement_respects_user_stock_and_caps_instead_of_falling_back_to_store(tmp_path, library):
    bad_color = MODEL.replace("1 4 ", "1 1 ")
    calls = propose(bad_color) + propose(BRICK + "\n" + BRICK.replace("0 0 0", "30 0 0", 1)) + propose(MODEL)
    studio, _, _, _ = refined_build(tmp_path, library, OBSERVATION, calls, assess("new", True))
    assert studio.published[0] == MODEL
    assert json.loads(studio.ws.read("refs/stock.json")) == {"123": [4]}


def test_complete_replacement_goes_to_review_and_can_win(tmp_path, library):
    from pip_premium import refinement
    from src.utils.parts_catalog import PartsCatalog

    library.colors[1] = ("Blue", (0, 0, 255))
    studio = Studio(library, {}, {})
    messages = ReviewMessages(OBSERVATION, propose(MODEL), assess("new"),
                              propose(MODEL.replace("1 4 ", "1 1 ")), assess("new", True))
    stock = PartsCatalog.from_csv("part_id,color_id\n123,4\n123,1\n")
    refinement.run(SimpleNamespace(messages=messages), studio, "Red gear", tmp_path, inventory=stock)
    assert len(messages.requests) == 6
    assert studio.published[0] == studio.ws.read("model.mpd") == MODEL.replace("1 4 ", "1 1 ")
    assert all(r["output_config"]["effort"] == "high" for r in messages.requests[1:])
    assert all(r["thinking"]["type"] == "adaptive" for r in messages.requests[1:])


@pytest.mark.parametrize("method", [None, "refine-v2"])
def test_web_refinement_is_default_and_exports_only_checked_data(tmp_path, library, monkeypatch, method):
    from contextlib import nullcontext

    from pip_premium import generation
    from src.utils.parts_inventory import PartsInventory

    renders = []
    if method is None:
        monkeypatch.delenv("PIP_PREMIUM_METHOD", raising=False)
    else:
        monkeypatch.setenv("PIP_PREMIUM_METHOD", method)
    monkeypatch.setattr(Workspace, "run", lambda self, code: "OK")
    monkeypatch.setattr(generation, "_library", lambda: library)
    monkeypatch.setattr(generation, "studio_preview", lambda root, **kwargs: renders.append(kwargs))
    messages = ReviewMessages(OBSERVATION, propose(MODEL), assess("new", True))
    monkeypatch.setattr(generation, "Anthropic", lambda **_: nullcontext(SimpleNamespace(messages=messages)))
    inventory = PartsInventory(name="selected", parts=[{"part_id": "123", "color_id": 4, "quantity": 1}])
    result, script, png = generation.build(tmp_path, "Red gear", [], "test", None, inventory, 1)
    assert len(messages.requests) == 4 and renders == [{"refined": True}]
    assert "0 STEP" in result and BRICK in result
    assert "place_ldu('123'" in script and "import " not in script
    assert png.startswith(b"\x89PNG")


def test_truncated_draft_preserves_the_working_script_in_checkpoint(library):
    studio = Studio(library, {}, {})
    studio.ws.write("model.mpd", "1 4 10 10")
    studio.ws.write("build.py", "# working script")
    message = agent.checkpoint(studio, "Red gear", Decimal(".48"))[0]["content"]
    assert message[0]["text"] == "Red gear"
    assert "Repair model.mpd" in message[1]["text"] and "working script" in message[1]["text"]
    assert all(block["type"] == "text" for block in message)


def test_paid_recipe_phase_precedes_design_and_stays_out_of_visual_vote(tmp_path, library, monkeypatch):
    from pip_premium import recipes, refinement
    from src.utils.parts_catalog import PartsCatalog

    feature = {"set": "gear", "feature": "hub", "parts": "axle"}
    obs = [("describe", {**OBSERVATION[0][1], "features": [feature]})]
    recipe = {"joins": [[1], [0]], "feature": "central hub", "steps": ["Place hub", "Attach axle"],
              "parts": [["123", 4, [0, 0, 0], list(kit.I)], ["456", 4, [0, 8, 0], list(kit.I)]],
              "set": "1-1", "source": None}
    measured = {"feature": "hub", "set": "1-1", "section": "main.ldr", "title": "gear",
                "download": None, "parts": [
                    {"part": "123", "color": 4, "name": "gear", "xyz": [0, 0, 0],
                     "rotation": list(kit.I), "joins": [1]},
                ]}
    monkeypatch.setattr(recipes.research, "collect", lambda *_: {"1": measured})
    spec = {"feature": recipe["feature"], "steps": recipe["steps"], "unit": "height", "scope": "component"}
    definition = {"spec": spec, "seed": recipe, "credits": ""}
    build = recipes.builders.Build(MODEL, MODEL, expand(sections(MODEL)), {"mount": {"xyz": [0, 0, 0]}})
    monkeypatch.setattr(recipes, "_validate", lambda *_: (definition, build))
    plan = [("engineer", {"example": "1", "code": "from kit import *"})]
    messages = ReviewMessages(obs, plan, propose(MODEL), assess("new", True))
    studio = Studio(library, {}, {}, SimpleNamespace(paths={}))
    stock = PartsCatalog.from_csv("part_id,color_id,max_quantity\n123,4,1\n")
    cost = refinement.run(SimpleNamespace(messages=messages), studio, "Gear", tmp_path, Decimal(4),
                          inventory=stock, trial=True)
    requests = messages.requests[1:]
    assert cost == Decimal("0.110") and len(requests) == 4
    assert [r["max_tokens"] for r in requests] == [128_000] * 4
    assert requests[1]["tools"][0]["name"] == "engineer"
    assert "main.ldr" in requests[1]["messages"][0]["content"][-1]["text"]
    design = requests[2]["messages"][0]["content"]
    assert "central hub" in design[-2]["text"] and "refs/recipe-1.ldr" in design[-2]["text"]
    assert design[-1]["type"] == "image" and studio.ws.read("refs/recipe-1.ldr") == MODEL
    assert "m.component(" in requests[2]["system"]
    assert "central hub" not in str(requests[3])
    assert json.loads(studio.ws.read("refs/recipes.json"))["1"]["feature"] == "central hub"
    assert studio.ws.read("refs/recipes.json") == (tmp_path / "recipes.json").read_text()
    assert studio.published[0] == MODEL
    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert [e["stage"] for e in events if "usage" in e] == ["expand", "observe", "recipes", "structure", "review_structure"]
    assert [e["builder_retained"] for e in events if "builder_retained" in e] == [True]


def test_recipe_budget_and_empty_search_do_not_spend_on_planning(tmp_path, library, monkeypatch):
    from pip_premium import recipes, refinement

    studio = Studio(library, {}, {}, SimpleNamespace(paths={}, descriptions={}, assemblies={}))
    session = agent.Session(None, tmp_path, Decimal("0.35"), None)
    feature = {"set": "owl", "feature": "wings", "parts": "hinge clip"}
    assert not recipes.prepare(session, studio, [], [feature])
    assert not (tmp_path / "research.json").exists()
    session.limit = Decimal(2)
    studio.ws.references["refs/stock.json"] = "{}"
    assert not recipes.prepare(session, studio, [], [feature])
    assert session.spent == 0
    assert json.loads((tmp_path / "research.json").read_text()) == {}
    with pytest.raises(ValueError, match="4.00"):
        refinement.run(None, studio, "owl", tmp_path, Decimal("4.01"))


@pytest.mark.parametrize("flags", [
    ["--budget", "5"], ["--budget", "0.10"], ["--omr", "--library", "."],
    ["--refine", "--trial", "--budget", "Infinity"], ["--trial", "--budget", "-1"],
])
def test_recipe_cli_rejects_invalid_options_before_generation(monkeypatch, flags):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "argv", ["pip_premium", "owl", "--out", "unused", *flags])
    with pytest.raises(SystemExit) as error:
        runpy.run_module("pip_premium", run_name="__main__")
    assert error.value.code == 2


def test_builder_allowance_uses_provider_and_cost_limits_and_trial_budget(tmp_path, library):
    from pip_premium import refinement

    assert agent.allowance(Decimal(5), 200_000) == 128_000
    assert 24000 < agent.allowance(Decimal(1), 2500) < 50000
    assert agent.allowance(Decimal(10), 999_999) == 0
    messages = ReviewMessages(OBSERVATION, propose(MODEL), assess("new", True))
    from src.utils.parts_catalog import PartsCatalog

    stock = PartsCatalog.from_csv("part_id,color_id,max_quantity\n123,4,1\n")
    refinement.run(SimpleNamespace(messages=messages), Studio(library, {}, {}), "gear", tmp_path,
                   Decimal(5), inventory=stock, trial=True)


def test_builder_resume_after_truncation_preserves_sections_and_completed_lines(tmp_path, monkeypatch):
    from pip_premium import engineering

    replies = iter([
        ("tool_use", "save_section", {"code": "from kit import *"}),
        ("max_tokens", "engineer", {"code": "def build(m,size,color):\n    m.ad"}),
        ("tool_use", "engineer", {"code": "    m.add('3024',color,0,0,0)\n"}),
        ("tool_use", "repair", {"changes": [{"old": "3024", "new": "3005"}]}),
    ])

    def reply(session, query):
        stop, name, args = next(replies)
        if args.get("code", "").startswith("    m.add"):
            assert len(query["messages"]) == 1
            assert "def build" in query["messages"][0]["content"][-1]["text"]
        return SimpleNamespace(stop_reason=stop, content=[
            SimpleNamespace(type="tool_use", name=name, id="call", input=args)
        ])

    def validate(spec):
        if "3024" in spec["code"]:
            raise ValueError("wrong piece")
        return spec["code"]

    session = agent.Session(None, tmp_path, Decimal(2), None)
    query = {"messages": [{"role": "user", "content": []}]}
    monkeypatch.setattr(engineering, "_submit", reply)
    code = engineering.develop(session, query, validate)
    assert code == "from kit import *\ndef build(m,size,color):\n    m.add('3005',color,0,0,0)\n"
    assert '"interrupted": true' in (tmp_path / "events.jsonl").read_text()


def test_builder_edit_is_atomic_and_keeps_original():
    from pip_premium import engineering

    original = {"code": "A B B"}
    with pytest.raises(ValueError, match="unique"):
        engineering.repair(original, [{"old": "A", "new": "C"}, {"old": "B", "new": "D"}])
    assert engineering.repair(original, [{"old": "A", "new": "C"}]) == {"code": "C B B"}
    assert original == {"code": "A B B"}


def test_review_continues_past_two_revisions_and_needs_explicit_completion(tmp_path, library):
    replies = [OBSERVATION, propose(MODEL), assess("neither", True)]
    for _ in range(4):
        replies.extend([propose(MODEL), assess("new")])
    replies.extend([propose(NESTED), assess("new", True)])
    studio, _, requests, _ = refined_build(tmp_path, library, *replies)
    assert studio.published[0] == NESTED
    reviews = [r for r in requests if "tools" in r and r["tools"][0]["name"] == "assess"]
    assert len(reviews) == 6
    assert all("System notes" not in str(r) and "architecture" not in str(r) for r in reviews)


@pytest.mark.parametrize("rejection", [assess("new"), assess("neither", True), []])
def test_unapproved_model_stays_a_draft_on_stop(tmp_path, library, rejection):
    studio, _, _, _ = refined_build(tmp_path, library, OBSERVATION, propose(MODEL), rejection, [])
    assert not studio.published and not studio.instructions
    assert (tmp_path / "draft.mpd").read_text() == MODEL
    assert not (tmp_path / "model.mpd").exists() and not (tmp_path / "model.ldr").exists()


def test_every_system_gets_its_own_study_and_checked_module_before_integration(tmp_path, library, monkeypatch):
    from pip_premium import refinement, systems
    from pip_premium.builder_store import BuilderStore

    features = [{"feature": label, "set": "clock", "parts": "gear", "brief": "braced"}
                for label in ("train", "hand", "bezel", "pendulum", "housing")]
    outputs = [("describe", {**OBSERVATION[0][1], "features": features})]
    examples = {str(i): {"feature": f["feature"], "set": f"{i}-1", "section": "gear.ldr",
                         "parts": [], "download": None, "source": None}
                for i, f in enumerate(features, 1)}

    def studied(studio, plan):
        assert plan == features
        return examples

    def guest(workspace, script):
        if "build.py" in workspace.files:
            assert "system_5.build" in script
            return "OK"
        assert "from prototype import build" in script
        assert "build.py" not in workspace.files
        index = int(workspace.read("prototype.py"))
        workspace.write("model.mpd", MODEL.replace("1 4 0 ", f"1 4 {index - 1} "))

    monkeypatch.setattr(systems.research, "collect", studied)
    monkeypatch.setattr(Workspace, "run", guest)
    calls = [("engineer_system", {"number": n, "technique": f"test {n}",
                                 "interface": "stud on frame", "code": str(n)}) for n in range(1, 6)]
    messages = ReviewMessages(outputs, calls[:2], calls[2:], propose(MODEL), assess("new", True))
    studio = Studio(library, {}, {}, SimpleNamespace(paths={}))
    store = BuilderStore(tmp_path / "private")
    from src.utils.parts_catalog import PartsCatalog

    stock = PartsCatalog.from_csv("part_id,color_id,max_quantity\n123,4,1\n")
    monkeypatch.setattr(refinement, "_catalog", lambda *_: stock)
    refinement.run(SimpleNamespace(messages=messages), studio, "clock", tmp_path, store=store)
    assert studio.published[0] == MODEL
    assert len(messages.requests) == 6
    assert not any(t["name"] == "publish_model" for t in messages.requests[2]["tools"])
    assert all(str(i) in json.loads(studio.ws.read("refs/studies.json")) for i in range(1, 6))
    for n in range(1, 6):
        assert f"system_{n}.build" in studio.ws.read("build.py")
        assert (tmp_path / "systems" / f"system_{n}.png").is_file()
    assert "System notes" in str(messages.requests[4]["messages"][0])
    assert "System notes" not in str(messages.requests[-1])
    # A complete redesign is allowed. Only the surviving prototype can be saved.
    assert store.system(features[0])["code"] == "1"
    assert store.system(features[-1]) is None
    assert not BuilderStore(tmp_path / "other").system(features[0])


def test_workshop_requires_every_system_rechecked_after_edit(tmp_path, library, monkeypatch):
    from pip_premium import systems

    session = agent.Session(None, tmp_path, Decimal(2), None)
    studio = Studio(library, {}, {})
    workshop = systems.Workshop(session, studio, [{"feature": "shell"}, {"feature": "feet"}], {})
    calls = []

    def submit(studio, code):
        calls.append(code)
        if code == "bad":
            raise ValueError("collision")
        return MODEL, expand(sections(MODEL)), 1

    monkeypatch.setattr(systems, "prototype", submit)
    with pytest.raises(ValueError, match="number"):
        workshop.engineer_system(-1, "stud", "socket", "foo")
    workshop.engineer_system(1, "stud", "socket", "one")
    with pytest.raises(ValueError, match="collision"):
        workshop.engineer_system(2, "stud", "socket", "bad")
    assert not workshop.ready
    studio.ws.write("system_2.py", "two")
    workshop.engineer_system(2, "stud", "socket", "")
    assert workshop.ready
    studio.ws.write("system_1.py", "one changed")
    assert workshop.pending() == [1]
    assert calls == ["one", "bad", "two"]
