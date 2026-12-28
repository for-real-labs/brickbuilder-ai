"""The offline Codex review utility cannot modify a library or approve a revision."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from pip_premium_chatgpt.engine.paths import LIB
from scripts.register_workshop_study import register

SKILL = Path(__file__).resolve().parents[2] / ".agents/skills/fix-model-and-update-learnings"
HAS_LIBRARY = pytest.mark.skipif(not (LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")
BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
PAIR = BRICK + BRICK.replace("4 0 0", "4 0 -24")


@pytest.fixture
def checker(monkeypatch):
    before = list(sys.path)
    spec = importlib.util.spec_from_file_location(
        "check_revision", SKILL / "scripts/review_build.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", before.copy())
    spec.loader.exec_module(module)
    return module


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
