"""The offline Codex review utility cannot modify a library or approve a revision."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from pip_premium_chatgpt.engine.paths import LIB
from scripts.register_workshop_study import register

SKILL = (
    Path(__file__).resolve().parents[2] / ".agents/skills/brickbuilder-fix-model-or-add-example"
)
HAS_LIBRARY = pytest.mark.skipif(not (LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")
BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
PAIR = BRICK + BRICK.replace("4 0 0", "4 0 -24")


def load_tool(monkeypatch, name):
    before = list(sys.path)
    spec = importlib.util.spec_from_file_location(name, SKILL / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", before.copy())
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def checker(monkeypatch):
    return load_tool(monkeypatch, "review_build")


def test_only_expected_model_formats_and_new_directories(checker, tmp_path):
    source = tmp_path / "code.py"
    source.write_text("raise RuntimeError()")
    with pytest.raises(ValueError, match=r"\.ldr"):
        checker.review(source, tmp_path / "revision")
    with pytest.raises(FileExistsError):
        checker.review(source, tmp_path)
    assert not (tmp_path / "revision").exists()


def test_identity_includes_every_placement(checker, tmp_path):
    def identity(text):
        path = tmp_path / "file.ldr"
        path.write_text(text)
        return checker.placements(checker.read_model(path))

    assert identity(PAIR) == identity(
        "0 FILE main.ldr\n" + "".join(reversed(PAIR.splitlines(True)))
    )
    for other in [
        PAIR + BRICK,
        PAIR.replace("1 4 ", "1 1 "),
        PAIR.replace("-24", "-48"),
        PAIR.replace("1 0 0 0 1 0 0 0 1", "-1 0 0 0 1 0 0 0 -1"),
    ]:
        assert identity(PAIR) != identity(other)


@HAS_LIBRARY
def test_review_and_explicit_registration_are_separate(checker, tmp_path):
    source = tmp_path / "input.ldr"
    source.write_text(PAIR)
    out = tmp_path / "review"
    result = checker.review(source, out, source)
    assert result["matches_approved"] and result["export_verified"] and result["replay_verified"]
    assert not result["weak_links"] and source.read_text() == PAIR
    for view in ("front", "angle", "rear", "top", "side"):
        assert (out / (view + ".png")).is_file()
    assert json.loads((out / "review.json").read_text()) == result
    target = tmp_path / "catalog"
    assert not target.exists()
    parts = checker.read_model(out / "model.ldr")
    brief = {
        "id": "two-bricks",
        "domain": "architecture",
        "author": "Test",
        "license": "MIT",
        "title": "Wall",
        "shape": "Short",
        "lesson": "Bind courses",
        "placement_sha256": result["placement_sha256"],
        "ordered_sha256": result["ordered_sha256"],
        "sections": [
            {"id": "base", "feature": "footing", "lesson": "Start level", "placements": [1]}
        ],
    }
    with pytest.raises(ValueError, match="ordering"):
        register(parts[::-1], brief, directory=target)
    with pytest.raises(ValueError, match="selection"):
        register(
            parts,
            dict(brief, sections=[dict(brief["sections"][0], placements=[1, 3])]),
            directory=target,
        )
    register(parts, brief, directory=target)
    assert (target / "reviewed-two-bricks.zip").is_file()
    with pytest.raises(FileExistsError):
        register(parts, brief, directory=target)


@HAS_LIBRARY
def test_different_approved_build_or_failed_assembly_is_a_failed_check(
    checker, tmp_path, monkeypatch
):
    current, other = tmp_path / "current.ldr", tmp_path / "other.ldr"
    current.write_text(PAIR)
    other.write_text(PAIR.replace("1 4 ", "1 1 "))
    monkeypatch.setattr(
        sys, "argv", ["review", str(current), "--out", str(tmp_path / "v2"), "--match", str(other)]
    )
    assert checker.main() == 1
    assert json.loads((tmp_path / "v2/review.json").read_text())["matches_approved"] is False
    current.write_text(PAIR.replace("-24", "-240"))
    summary = checker.review(current, tmp_path / "invalid")
    assert not summary["export_verified"] and not (tmp_path / "invalid/model.ldr").exists()


@HAS_LIBRARY
def test_extracts_sections_parts_contacts_and_verified_changes(checker, tmp_path):
    source = tmp_path / "program.lua"
    source.write_text('section("floor") brick(0,0,0,2,4,4)\nsection("wall") brick(0,0,3,2,4,1)')
    first = tmp_path / "first"
    checker.review(source, first)
    source.write_text(source.read_text().replace("3,2,4,1", "3,2,4,4"))
    second = tmp_path / "second"
    summary = checker.review(source, second, before=first / "model.ldr")
    info = json.loads((second / "extraction.json").read_text())
    rows = {r["label"]: r for r in info["sections"]}
    assert set(rows) == {"floor", "wall"}
    assert info["ordered_sha256"] == summary["ordered_sha256"]
    assert len(info["removed_or_replaced"]) == 1
    assert rows["wall"]["inventory"] == {"3001": 1}
    assert rows["wall"]["changed_placements"] == rows["wall"]["placements"]
    assert not rows["floor"]["changed_placements"]
    for row in rows.values():
        assert (second / row["preview"]).is_file()
        assert len(row["connections_to_host"]) == 1
        assert not row["possible_techniques"]


def test_flat_model_groups_do_not_invent_contacts(checker):
    graph = [{1: 2}, {0: 2, 2: 1}, {1: 1}, {}]
    assert list(checker.clusters(graph, limit=2)) == [[0, 1], [2], [3]]


def test_direct_example_checks_existing_builds_sections_methods_and_exact_matches(monkeypatch):
    lookup = load_tool(monkeypatch, "find_similar")
    digest = lookup.portfolio.catalog()["reviewed-autumn-lakehouse"]["placement_sha256"]
    detail = "timber siding battens 30136"
    result = lookup.compare(
        "brown lakehouse with raised porch", [detail, "gable roof"], digest=digest
    )
    assert result["matching_reviewed_placements"] == ["reviewed-autumn-lakehouse"]
    assert result["examples"][0]["id"] == "body:study/reviewed-autumn-lakehouse"
    hits = result["features"][detail]
    assert hits["sections"][0]["id"] == "section:study/reviewed-autumn-lakehouse-walls"
    assert hits["techniques"][0]["id"] == "technique:lesson-autumn-lakehouse-board-siding"
    assert hits["techniques"][0]["parts"] == ["30136"]
    assert any("roof" in r["id"] for r in result["features"]["gable roof"]["sections"])
    assert not any("mustang" in r["id"] for r in result["examples"])
    car = lookup.compare("2020 Ford Mustang", ["hood bonnet"], domain="car")
    assert not car["examples"] and not car["matching_reviewed_placements"]
    assert not car["features"]["hood bonnet"]["sections"]
    assert car["features"]["hood bonnet"]["techniques"]


def test_shape_keywords_find_model_without_matching_its_title(monkeypatch):
    lookup = load_tool(monkeypatch, "find_similar")
    result = lookup.compare("autumn maples", domain="architecture")
    assert "body:study/reviewed-autumn-lakehouse" in {r["id"] for r in result["examples"]}


def ledger():
    return [
        {"ref": "p4 step 1", "section": "base", "placements": [1], "parts": {"3001/4": 1}},
        {"ref": "p5 step 2", "section": "wall", "placements": [2], "parts": {"3001/4": 1}},
    ]


def test_instruction_steps_map_repeated_mpd_units_to_reordered_placements(monkeypatch, tmp_path):
    steps = load_tool(monkeypatch, "trace_steps")
    source = tmp_path / "steps.mpd"
    source.write_text(
        "0 FILE assembly.ldr\n"
        + PAIR.replace("3001.dat", "unit.ldr")
        + "0 FILE unit.ldr\n"
        + BRICK.replace("1 4 ", "1 16 ")
    )
    parts = steps.ldraw.load(source)
    result = steps.reconcile(parts, parts[::-1], [{1: 1}, {0: 1}], ledger())
    assert result["sections"] == {"base": [2], "wall": [1]}
    assert result["steps"][0]["contacts_to_other_steps"] == [[2, 1]]
    assert result["steps"][1]["contacts_to_other_steps"] == [[1, 2]]
    assert result["steps"][0]["parts"] == {"3001/4": 1}


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"ref": "p4 step 1"}, "distinct reference"),
        ({"placements": [1]}, "repeated source"),
        ({"placements": [2, 2]}, "repeated source"),
        ({"placements": [0]}, "invalid"),
        ({"parts": {"3001/4": 2}}, "inventory"),
        ({"parts": {"3001/1": 1}}, "inventory"),
    ],
)
def test_instruction_trace_rejects_inaccurate_step_counts(monkeypatch, tmp_path, change, reason):
    steps = load_tool(monkeypatch, "trace_steps")
    source = tmp_path / "steps.ldr"
    source.write_text(PAIR)
    parts = steps.ldraw.load(source)
    records = ledger()
    records[1].update(change)
    with pytest.raises(ValueError, match=reason):
        steps.reconcile(parts, parts, [{1: 1}, {0: 1}], records)


@HAS_LIBRARY
def test_instructions_checked_against_real_review_and_order(checker, monkeypatch, tmp_path):
    steps = load_tool(monkeypatch, "trace_steps")
    source, revision = tmp_path / "parts.ldr", tmp_path / "checked"
    source.write_text(PAIR)
    review = checker.review(source, revision)
    traced = steps.trace(source, revision, ledger())
    assert traced["ordered_sha256"] == review["ordered_sha256"]
    with pytest.raises(ValueError, match="Missing source"):
        steps.trace(source, revision, ledger()[:1])
    source.write_text(PAIR.replace("1 4 ", "1 1 "))
    with pytest.raises(ValueError, match="differs"):
        steps.trace(source, revision, ledger())
    source.write_text(PAIR)
    (revision / "review.json").write_text(json.dumps(dict(review, ordered_sha256="stale")))
    with pytest.raises(ValueError, match="different placement orders"):
        steps.trace(source, revision, ledger())


def test_reviewed_example_search_reports_placement_count_and_status(monkeypatch):
    lookup = load_tool(monkeypatch, "find_similar")
    result = lookup.compare("seated human", ["grasping"], domain="figure")
    example = result["examples"][0]
    assert example["id"] == "body:study/reviewed-waters-edge"
    assert not example["visual_only"] and example["pieces"] == 516
    hand = result["features"]["grasping"]["sections"][0]
    assert not hand["visual_only"] and hand["id"] == "section:study/reviewed-waters-edge-hand"


@HAS_LIBRARY
def test_failed_cad_review_reports_all_inputs_without_export(checker, tmp_path):
    source = tmp_path / "study.ldr"
    text = (
        BRICK.replace("3001", "3023")
        + BRICK.replace("3001", "6141")
        + BRICK.replace("3001", "11477")
        + BRICK.replace("1 4 ", "1 9999 ")
        + BRICK.replace("4 0 0", "4 0.25 0")
        + BRICK.replace("1 0 0 0 1 0 0 0 1", "-1 0 0 0 1 0 0 0 1")
    )
    source.write_text(text)
    out = tmp_path / "report"
    with pytest.raises(ValueError):
        checker.review(source, out)
    report = json.loads((out / "diagnostics.json").read_text())
    assert not report["assembly_verified"] and not (out / "model.ldr").exists()
    assert report["identity_aliases"] == [[1, "3023", "3023b"], [2, "6141", "4073"]]
    assert [3, "unmapped_part", "11477"] in report["issues"]
    assert [4, "unverified_color", 9999] in report["issues"]
    assert [5, "isolated_input", "Invalid placement"] in report["issues"]
    assert [6, "non_rigid_transform"] in report["issues"]
    assert [4, 5] in report["intersections_before_joint_review"]
    assert source.read_text() == text


@HAS_LIBRARY
def test_exact_plate_aliases_replay_without_changing_source(checker, tmp_path):
    source = tmp_path / "plates.ldr"
    text = BRICK.replace("3001", "3023") + BRICK.replace("4 0 0", "4 10 -8").replace(
        "3001", "6141"
    )
    source.write_text(text)
    draft = checker.load_draft(source, [])
    assert draft.report["exportable"] and draft.report["assembly"]["replay_verified"]
    assert [v.part for v in draft.parts] == ["3023b", "4073"]
    assert source.read_text() == text
    assert [v.part for v in checker.read_model(source)] == ["3023", "6141"]


@HAS_LIBRARY
def test_private_joint_views_match_export_and_do_not_mutate_it(
    checker, monkeypatch, tmp_path
):
    tool = load_tool(monkeypatch, "inspect_joints")
    source = tmp_path / "ramp.lua"
    source.write_text("""section("support")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,2,1,0) end
section("ramp")
panel(0,0,18,"H",0,12,function() plate(0,0,0,2,8,4) end)
""")
    revision, images = tmp_path / "revision", tmp_path / "images"
    review = checker.review(source, revision)
    original = (revision / "model.ldr").read_bytes()
    result = tool.inspect(revision, images, "lift")
    assert result["ordered_sha256"] == review["ordered_sha256"]
    assert result == json.loads((images / "joints.json").read_text())
    [group] = result["groups"]
    [mount] = group["mounts"]
    parts = checker.read_model(revision / "model.ldr")
    assert parts[mount["fixed"] - 1].part == "3937"
    assert parts[mount["moving"] - 1].part == "3938"
    assert group["support_contacts"] and len(group["payload"]) == 1
    assert group["status"] == "passed"
    for image in ("joint-01-joint.png", "joint-01-load.png", group["alternate"]):
        assert (images / image).read_bytes().startswith(b"\x89PNG")
    assert (revision / "model.ldr").read_bytes() == original
    with pytest.raises(FileExistsError):
        tool.inspect(revision, images)


@HAS_LIBRARY
def test_rigid_review_invents_no_joint_or_pose(checker, monkeypatch, tmp_path):
    tool = load_tool(monkeypatch, "inspect_joints")
    source = tmp_path / "fixed.ldr"
    source.write_text(PAIR)
    revision, out = tmp_path / "revision", tmp_path / "images"
    checker.review(source, revision)
    assert tool.inspect(revision, out)["groups"] == []
    assert not list(out.glob("*.png"))


def test_skill_rejects_visual_registration_before_any_write(monkeypatch, tmp_path):
    gate = load_tool(monkeypatch, "verify_example")
    with pytest.raises(ValueError, match="Only reviewed"):
        gate.verify(tmp_path, {"mode": "visual"})
    assert not list(tmp_path.iterdir())


@HAS_LIBRARY
def test_skill_rejects_unavailable_colors_and_missing_guide(
    checker, monkeypatch, tmp_path
):
    gate = load_tool(monkeypatch, "verify_example")
    source = tmp_path / "source.ldr"
    source.write_text(PAIR)
    out = tmp_path / "review"
    checker.review(source, out)
    model = out / "model.ldr"
    good = model.read_text()
    model.write_text(good.replace("1 4 ", "1 99999 ", 1))
    with pytest.raises(ValueError, match="unavailable"):
        gate.verify(out)
    model.write_text(good)
    (out / "instructions.html").unlink()
    with pytest.raises(FileNotFoundError):
        gate.verify(out)
    assert source.read_text() == PAIR


@HAS_LIBRARY
def test_skill_requires_full_brickbuilder_reader_replay(checker, monkeypatch, tmp_path):
    gate = load_tool(monkeypatch, "verify_example")
    if not (gate.ROOT / "frontend/node_modules/.bin/esbuild").exists():
        pytest.skip("Requires frontend dependencies")
    source = tmp_path / "source.ldr"
    source.write_text(PAIR)
    out = tmp_path / "review"
    review = checker.review(source, out)
    assert len(gate.verify(out, review)) == 2
    with pytest.raises(ValueError, match="different placements"):
        gate.verify(out, dict(review, ordered_sha256="wrong"))
    viewer = gate.read_viewer((out / "model.ldr").read_text())
    monkeypatch.setattr(gate, "read_viewer", lambda _: viewer)
    viewer["parts"][0]["x"] += 1
    with pytest.raises(ValueError, match="placement mismatch"):
        gate.verify(out)
    viewer["parts"][0]["x"] -= 1
    viewer["steps"][-1].pop("direction")
    with pytest.raises(ValueError, match="direction"):
        gate.verify(out)


@HAS_LIBRARY
def test_preview_separates_body_and_sections_without_publishing(monkeypatch, tmp_path):
    from pip_premium_chatgpt.engine import ldraw

    gate = load_tool(monkeypatch, "verify_example")
    source = tmp_path / "pair.ldr"
    source.write_text(PAIR)
    parts = ldraw.load(source)
    section = {
        "id": "cap",
        "feature": "cap",
        "placements": [2],
        "lesson": "Cap the wall",
        "techniques": [
            {
                "id": "stack",
                "feature": "wall",
                "shape": "stack",
                "how": "Align studs",
                "benefit": "Support the cap",
            }
        ],
    }
    brief = {
        "id": "pair",
        "domain": "architecture",
        "title": "Pair",
        "author": "Test",
        "license": "CC0",
        "shape": "wall",
        "lesson": "Stack bricks",
        "sections": [section],
        "ordered_sha256": gate.fingerprint(parts, ordered=True),
        "placement_sha256": gate.fingerprint(parts),
    }
    paths = []

    def private_register(parts, brief, *, directory):
        paths.append(directory)
        register(parts, brief, directory=directory)

    monkeypatch.setattr(gate, "register", private_register)
    expected = {
        "model": ["reviewed-pair"],
        "section": ["reviewed-pair-cap"],
        "lesson": ["lesson-pair-stack"],
    }
    assert gate.preview(parts, brief) == expected
    assert gate.preview(parts, dict(brief, sections=[])) == dict(
        expected, section=[], lesson=[]
    )
    brief["sections_only"] = True
    with pytest.raises(ValueError, match="approved placements"):
        gate.preview(parts, brief)
    section["ordered_sha256"] = gate.fingerprint(parts[1:], ordered=True)
    assert gate.preview(parts, brief) == dict(expected, model=[])
    assert all(not path.exists() for path in paths)


@HAS_LIBRARY
def test_studio_quarter_turn_roundoff_replays_without_mutating_source(
    checker, tmp_path
):
    source = tmp_path / "studio.ldr"
    text = PAIR.replace(
        "1 0 0 0 1 0 0 0 1", "0.000001 0 -1.000001 0 1 0 1.000001 0 0.000001"
    )
    source.write_text(text)
    draft = checker.load_draft(source, [])
    assert draft.report["exportable"] and draft.report["assembly"]["replay_verified"]
    assert draft.parts[0].matrix.tolist() == [[0, 0, -1], [0, 1, 0], [1, 0, 0]]
    assert checker.import_review.diagnose(checker.read_model(source))["issues"] == []
    assert source.read_text() == text
    source.write_text(text.replace("4 0 -24", "4 0 -16"))
    assert not checker.load_draft(source, []).report["valid"]


@pytest.mark.parametrize(
    "values",
    [
        "-1 0 0 0 1 0 0 0 1",
        "1 0.0001 0 0 1 0 0 0 1",
        "1 0 0 0 1 0 0 0 0",
        "0.8 0 -0.6 0 1 0 0.6 0 0.8",
    ],
)
def test_import_preserves_other_transforms_for_strict_checks(checker, tmp_path, values):
    source = tmp_path / "transform.ldr"
    source.write_text(BRICK.replace("1 0 0 0 1 0 0 0 1", values))
    original = checker.read_model(source)
    reviewed = checker.import_review.canonicalize(original)
    assert reviewed[0].line() == original[0].line()
