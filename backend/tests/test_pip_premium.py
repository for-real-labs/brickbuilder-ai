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
from pip_premium.geometry import Library, expand, inspect_model, sections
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


def test_inspection_reports_duplicates_and_blocks_publication(library):
    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", "\n".join((BRICK, BRICK, BRICK.replace("4 0", "4 100"))))
    report = studio.check_model()
    assert report["duplicate_placements"] == 1
    assert report["isolated_boxes"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        studio.publish_model()
    studio.write_file("model.mpd", BRICK.replace("123.dat", "../123.dat"))
    with pytest.raises(ValueError, match="unknown"):
        studio.publish_model()
    assert not studio.published
    assert inspect_model(library, expand(sections(BRICK.replace("1 0 0", "2 0 0", 1))))["non_rigid"] == 1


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
    assert len(studio.actions) == 20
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


class Messages:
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
            assert initial == "test"
        assert kwargs["max_tokens"] <= 24000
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


def test_one_conversation_and_local_publish(tmp_path, library):
    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=Messages())
    assert agent.run(client, studio, "test", tmp_path) == Decimal(".044")
    assert client.messages.turns == 2
    assert (tmp_path / "model.mpd").read_text() == MODEL
    assert (tmp_path / "model.ldr").read_text().endswith("0 STEP\n")
    assert (tmp_path / "notes.txt").read_text() == "done"
    assert json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])["published"]


def test_budget_stop_keeps_draft_separate(tmp_path, library):
    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=Messages())
    with pytest.raises(ValueError):
        agent.run(client, studio, "test", tmp_path, Decimal("1.51"))
    assert client.messages.turns == 0
    assert agent.run(client, studio, "test", tmp_path, Decimal(".045")) == Decimal(".022")
    assert client.messages.turns == 1
    assert (tmp_path / "draft.mpd").exists()
    assert not (tmp_path / "model.mpd").exists()


def test_rectangular_intersections_ignore_studs_and_touching_faces(library):
    library.titles["123.dat"] = "Plate  1 x  1"
    library.bounds = lambda name: np.array([[-10, -4, -10], [10, 8, 10]], dtype=float)

    def count(x, y, degrees=0):
        rot = " ".join(map(str, kit.ry(degrees)))
        pieces = expand(sections(f"{BRICK}\n1 4 {x} {y} 0 {rot} 123.dat"))
        return inspect_model(library, pieces)["overlap_pairs"]

    assert count(0, 8) == 0
    assert count(20, 0) == 0
    assert count(0, 4) == 1
    assert count(12, 0, 45) == 1
    assert count(24, 0, 45) == 0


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
    assert (tmp_path / "model.ldr").read_text().endswith("0 STEP\n")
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
    monkeypatch.setattr(Workspace, "run", lambda self, code: "OK")
    monkeypatch.setattr(generation, "_library", lambda: library)
    monkeypatch.setattr(generation, "studio_preview", lambda root: None)
    monkeypatch.setattr(pipToBricks, "start_build", lambda *a, **k: pytest.fail("Legacy Premium path"))
    inventory = PartsInventory(name="selected", parts=[{"part_id": "123", "color_id": 4, "quantity": 1}])

    @contextmanager
    def stream(**kwargs):
        assert "Pip Premium" in kwargs["system"] and len(kwargs["tools"]) == 20
        assert kwargs["messages"][0]["content"][1]["source"]["data"] == "anBlZw=="
        assert kwargs["output_config"]["effort"] == "low"
        calls = [
            ("write_file", {"path": "model.mpd", "text": MODEL.replace("1 4 ", "1 1 ")}),
            ("publish_model", {}),
            ("write_file", {"path": "model.mpd", "text": BRICK + "\n" + BRICK}),
            ("publish_model", {}),
            ("write_file", {"path": "model.mpd", "text": NESTED + "0 // private note"}),
            ("publish_model", {}),
        ]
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
    assert "1 4 10 30 0 0 -1 0 1 0 0 0 0 1 123.dat" in built.ldraw.splitlines()
    assert built.ldraw.count("0 STEP") == 1 and "private note" not in built.ldraw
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
    ]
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


@pytest.fixture()
def brick_studio(tmp_path):
    from pip_agent_support import make_library

    return Studio(Library(make_library(tmp_path / "bricks")), {}, {})


BASE = BRICK.replace("123.dat", "3005.dat")
TOP = BASE.replace("1 4 0 0", "1 15 0 -24")


@pytest.mark.parametrize("offset,kind", [("20 0", "separate"), ("0 -32", "floating"), ("0 -8", "overlap")])
def test_physical_errors_identify_world_origins_and_allow_repair(brick_studio, offset, kind):
    studio = brick_studio
    model = "\n".join([
        "0 FILE main.ldr", "1 15 0 -24 0 1 0 0 0 1 0 0 0 1 detail.ldr",
        BASE, "0 FILE detail.ldr", BASE.replace("1 4", "1 16"),
    ])
    studio.write_file("model.mpd", model.replace("0 -24", offset))
    error = studio.check_model()["constraint_error"]
    assert kind in error
    if kind == "separate":
        # Equal-sized groups. The checker identifies the second as disconnected.
        assert "main.ldr 3005.dat (0, 0, 0)" in error
    else:
        assert "detail.ldr" in error and f"({offset.replace(' ', ', ')}, 0)" in error
    with pytest.raises(ValueError, match=kind):
        studio.publish_model()
    assert studio.published is None and studio.instructions is None

    studio.write_file("model.mpd", model)
    assert studio.check_model()["verified_steps"] == 2
    studio.publish_model()
    script, instructions = studio.instructions
    assert [row for row in instructions.splitlines() if row.startswith(("1 ", "0 STEP"))] == [
        BASE, "0 STEP", TOP, "0 STEP"
    ]
    assert script.count("place_ldu(") == 2


def test_changed_draft_cannot_reuse_checked_steps(brick_studio):
    studio = brick_studio
    studio.write_file("model.mpd", BASE)
    assert studio.check_model()["verified_steps"] == 1
    studio.write_file("model.mpd", BASE.replace("1 0 0 0 1", "-1 0 0 0 1"))
    with pytest.raises(ValueError, match="reflection"):
        studio.publish_model()
    assert studio.published is None


def test_failed_instruction_replay_blocks_publish(brick_studio, monkeypatch):
    from pip_agent import assembly

    def reject(*args):
        raise assembly.InstructionError("Missing attachment")

    monkeypatch.setattr(assembly, "replay", reject)
    brick_studio.write_file("model.mpd", BASE + "\n" + TOP)
    with pytest.raises(ValueError, match="Missing attachment"):
        brick_studio.publish_model()
    assert brick_studio.instructions is None and brick_studio.published is None


def test_checked_step_preview_uses_planned_order(brick_studio, monkeypatch):
    studio = brick_studio
    monkeypatch.setattr(studio, "preview", lambda parts, *_: [p.color for p in parts])
    studio.write_file("model.mpd", TOP + "\n" + BASE)
    assert studio.render_steps(1) == [15]
    assert studio.check_model()["verified_steps"] == 2
    assert studio.render_steps(1) == [4]


def test_pivot_and_batch_trials_keep_rotated_detail_attached(brick_studio, tmp_path):
    studio = brick_studio
    data = studio.find_parts("3005", mounts=True)["3005"][-1]
    assert data["stud_count"] == 1 and data["body"][1][1] == 24
    model = kit.Model()
    model.add("3005", 16, 0, 0, 0, group="wing.ldr")
    model.add("3005", 15, 20, 0, 0, group="detail.ldr")
    model.mount("detail.ldr", 16, (20, 24, 0), (0, 0, 0), kit.ry(90), group="wing.ldr")
    model.add("3005", 4, 0, 0, 0, group="bad.ldr")
    model.add("3005", 4, 0, -32, 0, group="bad.ldr")
    model.add("wing.ldr", 4, 100, 0, 50)
    model.save(tmp_path / "trial.mpd")
    studio.write_file("model.mpd", (tmp_path / "trial.mpd").read_text())
    results = studio.test_assemblies("wing.ldr, bad.ldr")
    assert results["wing.ldr"] == {"steps": 2}
    assert "detached" in results["bad.ldr"]
    assert studio.published is None
    studio.publish_model()
    pieces = expand(sections(studio.instructions[1]))
    assert [p.xyz.tolist() for p in pieces] == [[100, 0, 50], [100, -24, 50]]
    assert [p.color for p in pieces] == [4, 15]


def test_repair_map_includes_multiple_failure_types_and_clears_on_success(brick_studio):
    studio = brick_studio
    studio.write_file("model.mpd", "\n".join([BASE, TOP, TOP.replace("-24", "-16"), TOP.replace("-24", "-80")]))
    error = studio.check_model()["constraint_error"]
    assert "conflicts" in error and "detached" in error
    data = json.loads(studio.ws.read("refs/construction.json"))
    assert data["parts"][3] == ["main.ldr", "3005.dat", 15, 0, -80, 0]
    assert [0, 1] in data["joints"] and [1, 2] in data["overlaps"]
    assert [3] in data["floating"]
    studio.write_file("model.mpd", BASE)
    studio.publish_model()
    assert "refs/construction.json" not in studio.ws.references


def test_frame_rotates_insert_offset_and_refuses_unknown_pairs(brick_studio, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "refs").mkdir()
    (tmp_path / "refs/inserts.json").write_text(brick_studio.ws.read("refs/inserts.json"))
    model = kit.Model()
    with pytest.raises(ValueError, match="Unknown frame"):
        model.frame(60594, 15, 3005, 4, 0, 0, 0)
    model.frame(60594, 15, 60603, 43, -130, -120, 0, kit.ry(90))
    model.save()
    host, pane = expand(sections((tmp_path / "model.mpd").read_text()))
    assert host.name == "60594.dat" and pane.name == "60603.dat"
    assert pane.xyz.tolist() == [-135, -112, 0]
    np.testing.assert_array_equal(host.rotation, pane.rotation)
