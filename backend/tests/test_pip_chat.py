"""Offline coverage for Pip Chat. No provider or installed LDraw library needed."""

import json
import sys
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pytest

from pip_chat import agent, kit
from pip_chat.geometry import Library, expand, inspect_model, sections
from pip_chat.references import Shelf, matches
from pip_chat.tools import Studio
from pip_chat.workspace import Workspace, validate

BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 123.dat"
MODEL = f"0 FILE main.ldr\n{BRICK}\n0 NOFILE"
NESTED = (
    "0 FILE Parent.ldr\n"
    "1 4 10 0 0 0 -1 0 1 0 0 0 0 1 My Wing.ldr\n"
    "0 FILE My Wing.ldr\n"
    "1 16 30 0 0 1 0 0 0 1 0 0 0 1 123.dat\n"
)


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


def test_inspection_is_advisory_except_format(library):
    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", "\n".join((BRICK, BRICK, BRICK.replace("4 0", "4 100"))))
    report = studio.check_model()
    assert report["duplicate_placements"] == 1
    assert report["isolated_boxes"] == 1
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
    assert len(studio.actions) == 19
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
    monkeypatch.setattr(sys, "platform", "linux")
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
    from pip_chat.export import export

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
