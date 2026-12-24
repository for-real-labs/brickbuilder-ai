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


def test_inspection_is_advisory_except_format(library):
    studio = Studio(library, {}, {})
    studio.write_file("model.mpd", "\n".join((BRICK, BRICK, BRICK.replace("4 0", "4 100"))))
    report = studio.check_model()
    assert report["duplicate_placements"] == 1
    assert "duplicate" in report["standard"]["error_kinds"]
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
        assert kwargs["max_tokens"] <= 24000
        self.turns += 1
        if self.turns == 1:
            calls = [("write_file", {"path": "model.mpd", "text": MODEL}), ("check_model", {})]
        else:
            if not isinstance(initial, list):
                results = kwargs["messages"][-1]["content"]
                assert len(results) == 2
                assert not results[1]["is_error"]
                assert "solid_collisions" in results[1]["content"][0]["text"]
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

    class DesignMessages(Messages):
        @contextmanager
        def stream(self, **kwargs):
            if self.turns == 0:
                system = kwargs["system"]
                assert "1000–2000 pieces" not in system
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
    agent.run(client, studio, prompt, tmp_path)
    assert studio.published and client.messages.turns == 2


def test_one_conversation_and_local_publish(tmp_path, library):
    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=Messages())
    assert agent.run(client, studio, "test", tmp_path) == Decimal(".044")
    assert client.messages.turns == 2
    assert (tmp_path / "model.mpd").read_text() == MODEL
    assert (tmp_path / "notes.txt").read_text() == "done"
    assert json.loads((tmp_path / "events.jsonl").read_text().splitlines()[-1])["published"]


def test_token_count_disconnect_retries_only_preflight(tmp_path, library):
    import httpx
    from anthropic import APIConnectionError

    class Disconnected(Messages):
        counts = 0

        def count_tokens(self, **kwargs):
            self.counts += 1
            if self.counts == 2:
                raise APIConnectionError(request=httpx.Request("POST", "https://example.test/count"))
            return super().count_tokens(**kwargs)

    client = SimpleNamespace(messages=Disconnected())
    studio = Studio(library, {}, {})
    assert agent.run(client, studio, "test", tmp_path) == Decimal(".044")
    assert client.messages.counts == 3 and client.messages.turns == 2
    assert studio.published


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


@pytest.fixture
def physical_studio(tmp_path):
    from pip_agent_support import make_library

    return Studio(Library(make_library(tmp_path / "ldraw")), {}, {})


PLATE = BRICK.replace("123.dat", "3024.dat")


def test_standard_intersections_ignore_studs_and_touching_faces(physical_studio):
    def count(x, y, degrees=0):
        rot = " ".join(map(str, kit.ry(degrees)))
        physical_studio.write_file("model.mpd", f"{PLATE}\n1 4 {x} {y} 0 {rot} 3024.dat")
        return physical_studio.check_model()["standard"]["solid_collisions"]

    assert count(0, 8) == 0
    assert count(20, 0) == 0
    assert count(0, 4) == 1
    assert count(12, 0, 45) == 1
    assert count(24, 0, 45) == 0


def test_standard_open_palette_and_assembly_order(physical_studio):
    # 3660 is deliberately excluded from the test supplier catalog.
    physical_studio.write_file("model.mpd", BRICK.replace("123.dat", "3660.dat"))
    assert "palette" not in physical_studio.check_model()["standard"]["error_kinds"]
    physical_studio.write_file("model.mpd", PLATE + "\n" + PLATE.replace("4 0 0", "4 0 8"))
    review = physical_studio.check_model()["standard"]
    assert review["passed"] and review["assembly_order"] == "found"
    assert review["pieces_without_ground_path"] == 0


def test_missing_ldraw_color_has_no_supplier_suggestion(physical_studio):
    physical_studio.write_file("model.mpd", PLATE.replace("1 4 ", "1 182 "))
    review = physical_studio.check_model()["standard"]
    assert not review["passed"]
    assert "182" in review["color_codes"] and "refs/colors.json" in review["color_codes"]
    assert "available colors" not in str(review)


def test_publish_checks_exact_latest_mpd_even_without_prior_inspection(physical_studio, monkeypatch):
    checker = physical_studio.checker
    calls = []
    check = checker.check

    def track(build):
        calls.append(build)
        return check(build)

    monkeypatch.setattr(checker, "check", track)
    physical_studio.write_file("model.mpd", PLATE)
    assert physical_studio.check_model()["standard"]["passed"]
    assert physical_studio.check_model()["standard"]["passed"]
    assert len(calls) == 1
    physical_studio.ws.files["model.mpd"] = (
        PLATE + "\n1 4 0 4 0 1 0 0 0 1 0 0 0 1 Wing.ldr\n0 FILE Wing.ldr\n" + PLATE
    )
    review = physical_studio.publish_model()["standard"]
    assert len(calls) == 2
    assert not review["passed"] and review["solid_collisions"] == 1
    assert "wing.ldr 3024.dat @(0.0,4.0,0.0)" in review["material_pairs_ldu"][0]
    assert physical_studio.published


def test_unsupported_group_is_distinct_from_a_collision(physical_studio):
    physical_studio.write_file("model.mpd", PLATE + "\n" + PLATE.replace("4 0 0", "4 0 -48"))
    review = physical_studio.check_model()["standard"]
    assert review["pieces_without_ground_path"] == review["unsupported_groups"] == 1
    assert review["solid_collisions"] == review["unresolved_clearances"] == 0
    assert review["assembly_order"] == "not reached"
    assert "3024.dat" in review["unsupported_examples_ldu"][0]


def test_full_solid_count_survives_standard_message_limit(physical_studio):
    lines = [PLATE.replace("4 0 0", f"4 {x} {y}") for x in range(0, 400, 40) for y in (0, 4)]
    physical_studio.write_file("model.mpd", "\n".join(lines))
    review = physical_studio.check_model()["standard"]
    assert review["solid_collisions"] == 10
    assert len(review["material_pairs_ldu"]) == 3


def test_order_found_is_separate_from_clearance_approval(physical_studio, monkeypatch):
    from pip_agent.checks import Issue, Report

    # Standard discards the plan after finding an order if clearances remain unresolved.
    report = Report(
        instruction_review="order_found",
        errors=[Issue("overlap", "Unresolved clearance", (0, 1))],
        clearance_unresolved=1,
    )
    monkeypatch.setattr(physical_studio.checker, "check", lambda build: report)
    physical_studio.write_file("model.mpd", PLATE + "\n" + PLATE.replace("4 0 0", "4 0 8"))
    review = physical_studio.check_model()["standard"]
    assert not review["passed"] and review["assembly_order"] == "found"
    assert review["unresolved_clearances"] == 1 and not review["solid_collisions"]


def test_unchanged_publish_reuses_inspection_and_preserves_assembly_warnings(physical_studio, monkeypatch):
    from pip_agent.checks import Issue, Report

    report = Report(errors=[Issue("sequence", "Blocked placement: #0 at x=0", (0,))])
    physical_studio.write_file("model.mpd", PLATE)
    monkeypatch.setattr(physical_studio.checker, "check", lambda build: report)
    checked = physical_studio.check_model()
    assert checked["standard"]["assembly_order"] == "failed"
    assert checked["standard"]["sequence"] == "Blocked placement"
    assert "3024.dat @(0.0,0.0,0.0)" in checked["standard"]["blocked_examples_ldu"][0]
    monkeypatch.setattr(physical_studio.checker, "check", lambda build: pytest.fail("Redundant review"))
    assert physical_studio.publish_model() == checked
    assert physical_studio.published


def test_support_hint_locates_the_end_closest_to_the_base(physical_studio):
    pieces = [PLATE.replace("4 0 0", f"4 0 {y}") for y in (0, -40, -32, -24)]
    physical_studio.write_file("model.mpd", "\n".join(pieces))
    review = physical_studio.check_model()["standard"]
    assert review["pieces_without_ground_path"] == 3
    (hint,) = review["unsupported_examples_ldu"]
    assert "#3 " in hint and "closest grounded origin #0 " in hint


def test_loose_copies_share_one_example_to_make_other_issues_visible(physical_studio):
    copies = [PLATE.replace("4 0 0", f"4 {x} -40") for x in range(30, 150, 30)]
    brick = PLATE.replace("3024.dat", "3005.dat").replace("4 0 0", "4 160 -40")
    physical_studio.write_file("model.mpd", "\n".join([PLATE, *copies, brick]))
    report = physical_studio.check_model()["standard"]
    assert report["unsupported_groups"] == 5
    gear_group, other = report["unsupported_examples_ldu"]
    assert "4 loose copies" in gear_group
    assert "3005.dat" in other


def test_preview_shares_feedback_once_per_draft_without_extra_turns(tmp_path, physical_studio):
    draft = PLATE + "\n" + PLATE.replace("4 0 0", "4 0 -48")
    repaired = draft.replace("-48", "-8")
    batches = [
        [("write_file", {"path": "model.mpd", "text": draft}), ("render_model", {}), ("render_showcase", {})],
        [("render_model", {})],
        [("edit_file", {"path": "model.mpd", "old": "-48", "new": "-8"}), ("render_model", {})],
        [("publish_model", {})],
    ]

    class PreviewMessages(Messages):
        @contextmanager
        def stream(self, **kwargs):
            assert "around $0.80" in kwargs["system"] and "Upper target $1.50" in kwargs["system"]
            if self.turns:
                texts = [
                    block["text"]
                    for result in kwargs["messages"][-1]["content"]
                    for block in result["content"]
                    if block["type"] == "text" and block["text"].startswith("Standard review")
                ]
                if self.turns == 1:
                    assert len(texts) == 1 and "closest grounded origin" in texts[0]
                    last_result = kwargs["messages"][-1]["content"][-1]
                    assert "aiming for $0.80" in last_result["content"][-1]["text"]
                elif self.turns == 2:
                    assert not texts
                else:
                    assert len(texts) == 1 and "'passed': True" in texts[0]
            content = [
                SimpleNamespace(type="tool_use", id=str(i), name=name, input=params)
                for i, (name, params) in enumerate(batches[self.turns])
            ]
            self.turns += 1
            usage = SimpleNamespace(model_dump=lambda **_: {"input_tokens": 5000, "output_tokens": 100})
            reply = SimpleNamespace(model=agent.MODEL, usage=usage, content=content, stop_reason="tool_use")
            yield SimpleNamespace(get_final_message=lambda: reply)

    client = SimpleNamespace(messages=PreviewMessages())
    assert agent.run(client, physical_studio, "test", tmp_path) == Decimal(".088")
    assert client.messages.turns == 4
    assert physical_studio.published[0] == repaired


@pytest.mark.parametrize("explicit", [True, False])
def test_only_the_soft_target_allows_a_short_final_decision(monkeypatch, tmp_path, library, explicit):
    monkeypatch.setattr(agent, "UPPER_TARGET", Decimal(".040"))
    studio = Studio(library, {}, {})

    class NearTarget(Messages):
        @contextmanager
        def stream(self, **kwargs):
            if self.turns:
                assert kwargs["max_tokens"] == agent.MIN_RESPONSE
                assert "Last response" in kwargs["messages"][-1]["content"].pop()["text"]
            with super().stream(**kwargs) as stream:
                yield stream

    client = SimpleNamespace(messages=NearTarget())
    spent = agent.run(client, studio, "test", tmp_path, Decimal(".04") if explicit else None)
    assert client.messages.turns == (1 if explicit else 2)
    assert spent == (Decimal(".022") if explicit else Decimal(".044"))
    assert bool(studio.published) == (not explicit)


def test_bound_dense_input_before_contact_enumeration(physical_studio):
    physical_studio.write_file("model.mpd", "\n".join([PLATE] * 400))
    with pytest.raises(ValueError, match="coincident"):
        physical_studio.publish_model()
    assert not physical_studio.published


def test_export_is_local_and_rolls_up_nested_parts(library, tmp_path):
    from pip_premium.export import export

    export(
        tmp_path,
        Studio(library, {}, {}),
        NESTED.replace("0 FILE My Wing", "1 4 40 0 0 1 0 0 0 1 0 0 0 1 My Wing.ldr\n0 FILE My Wing"),
    )
    assert "123.dat,4,2" in (tmp_path / "parts.csv").read_text()
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["sections"] == 2
    assert "assembly_order" in report["standard"]
    assert (tmp_path / "preview.png").exists()


@pytest.mark.parametrize("publish", [True, False])
def test_interrupted_edit_allows_one_decision_on_last_checked_file(tmp_path, library, publish):
    class Clipped(Messages):
        @contextmanager
        def stream(self, **kwargs):
            if self.turns == 2:
                assert kwargs["max_tokens"] == 768
                assert "last affordable response" in kwargs["messages"][0]["content"][1]["text"]
            with super().stream(**kwargs) as stream:
                reply = stream.get_final_message()
                if self.turns == 2 or (self.turns == 3 and not publish):
                    reply.stop_reason = "max_tokens"
                    # Even a parseable tool call in a truncated reply must be ignored.
                    reply.content[0].name = "write_file"
                    reply.content[0].input = {"path": "model.mpd", "text": "partial"}
                yield stream

    studio = Studio(library, {}, {})
    client = SimpleNamespace(messages=Clipped())
    assert agent.run(client, studio, "test", tmp_path, Decimal(".15")) == Decimal(".066")
    assert client.messages.turns == 3
    assert bool(studio.published) == publish
    assert studio.ws.files["model.mpd"] == MODEL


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
    monkeypatch.setattr(Workspace, "run", lambda self, code: "OK")
    monkeypatch.setattr(generation, "_library", lambda: library)
    monkeypatch.setattr(generation, "studio_preview", lambda root: None)
    monkeypatch.setattr(pipToBricks, "start_build", lambda *a, **k: pytest.fail("Legacy Premium path"))
    inventory = PartsInventory(name="selected", parts=[{"part_id": "123", "color_id": 4, "quantity": 1}])

    @contextmanager
    def stream(**kwargs):
        assert "Pip Premium" in kwargs["system"] and len(kwargs["tools"]) == 19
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
    assert built.ldraw == "1 4 10 30 0 0 -1 0 1 0 0 0 0 1 123.dat"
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
