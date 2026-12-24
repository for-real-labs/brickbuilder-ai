"""Independent test solids. No Standard kit, fixtures or validation code."""

import json
from pathlib import Path

import numpy as np
import pytest

from pip_premium import kit
from pip_premium.assembly import Profiles, _directions, inspect, row
from pip_premium.assembly.fit import Bodies
from pip_premium.assembly.order import dismantle
from pip_premium.geometry import Library, expand, sections
from pip_premium.tools import Studio


def box(x, y, z, width, height, depth):
    vertices = [(x + width * (i & 1), y + height * ((i >> 1) & 1), z + depth * (i >> 2)) for i in range(8)]
    for face in ("0132", "4576", "0154", "2376", "0264", "1375"):
        yield "4 16 " + " ".join(str(v) for i in face for v in vertices[int(i)])


@pytest.fixture
def studio(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "parts").mkdir()
    (tmp_path / "LDConfig.ldr").write_text("0 !COLOUR Red CODE 4 VALUE #FF0000 EDGE #333333")
    (tmp_path / "p/stud.dat").write_text("\n".join(box(-4, -4, -4, 8, 4, 8)))
    shell = [
        *box(-10, 0, -10, 20, 4, 20), *box(-10, 4, -10, 4, 4, 20),
        *box(6, 4, -10, 4, 4, 20), *box(-6, 4, -10, 12, 4, 4), *box(-6, 4, 6, 12, 4, 4),
    ]
    stud = "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat"
    for name, lines in {
        "plate": shell + [stud], "tile": shell,
        "side": shell + ["1 16 10 0 0 0 -1 0 1 0 0 0 0 1 stud.dat"],
        "solid": list(box(-10, 0, -10, 20, 8, 20)),
    }.items():
        (tmp_path / f"parts/{name}.dat").write_text("\n".join(["0 Test " + name, *lines]))
    return Studio(Library(tmp_path), {}, {})


def model(studio, *placements):
    m = kit.Model()
    for name, x, y, z, *rot in placements:
        m.add(name, 4, x, y, z, *rot)
    text = "\n".join(m.groups["main.ldr"])
    studio.write_file("model.mpd", text)
    return expand(sections(text))


def test_reorders_and_rechecks_the_exact_publication(studio):
    model(studio, ("tile", 0, -8, 0), ("plate", 0, 0, 0))
    assert studio.check_model()["steps"] == 2
    model(studio, ("tile", 0, -16, 0), ("plate", 0, 0, 0))
    with pytest.raises(ValueError, match="disconnected"):
        studio.publish_model()
    assert studio.published is None
    model(studio, ("tile", 0, -8, 0), ("plate", 0, 0, 0))
    studio.publish_model()
    assert [p.name for p in expand(sections(studio.instructions))] == ["plate.dat", "tile.dat"]
    assert studio.instructions.count("0 STEP") == 2


@pytest.mark.parametrize("first,second,x,y,yaw,conflicts,connected", [
    ("plate", "plate", 0, -8, 0, 0, True),
    ("plate", "plate", 0, -8, 45, 0, True),
    ("tile", "plate", 0, -8, 0, 0, False),
    ("plate", "solid", 0, -8, 0, 1, False),
    ("plate", "tile", 20, 0, 0, 0, False),
    ("plate", "tile", 12, 0, 45, 1, False),
    ("plate", "tile", 26, 0, 45, 0, False),
    ("plate", "plate", 0, -4, 0, 1, False),
])
def test_volume_and_seat_are_independent(studio, first, second, x, y, yaw, conflicts, connected):
    model(studio, (first, 0, 0, 0), (second, x, y, 0, kit.ry(yaw)))
    report = studio.check_model()
    assert report["collisions"] == conflicts
    assert ("steps" in report) == connected


def test_snap_rotates_an_entire_submodel_about_a_side_stud(studio, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "refs").mkdir()
    studio.measure_joints("plate,side,tile")
    (tmp_path / "refs/joints.json").write_text(studio.ws.read("refs/joints.json"))
    m = kit.Model()
    base = m.add("side", 4, 0, 0, 0)
    foot = m.add("plate", 16, 30, 0, 0, group="arm.ldr")
    m.snap("tile", 4, foot)
    m.snap("arm.ldr", 4, base, foot=foot)
    m.save()
    studio.write_file("model.mpd", Path("model.mpd").read_text())
    assert studio.try_sections("arm.ldr")["arm.ldr"]["steps"] == 2
    assert studio.published is None
    studio.publish_model()
    parts = expand(sections(studio.instructions))
    assert sorted(tuple(p.xyz) for p in parts) == [(0, 0, 0), (18, 0, 0), (26, 0, 0)]


def test_realignment_retains_every_piece_and_keeps_source(studio):
    original = model(studio, ("plate", 0, 0, 0), ("plate", 0, -8, 0),
                     ("plate", 0, -24, 0), ("tile", 0, -32, 0))
    assert studio.check_model()["components"] == 2
    info = json.loads(studio.ws.read("refs/fit.json"))
    assert info["translations"]["1"][0]["shift"] == [0, 8, 0]
    assert studio.fit_groups("aligned.ldr")["steps"] == 4
    assert studio.published is None and studio.check_model()["components"] == 2
    studio.publish_model("aligned.ldr")
    output = expand(sections(studio.instructions))
    assert [(p.name, p.color) for p in output] == [(p.name, p.color) for p in original]
    assert [p.xyz[1] for p in output] == [0, -8, -16, -24]


def test_reverse_path_checks_obstacles_beyond_the_final_pose(studio):
    parts = model(studio, ("plate", 0, 0, 0), ("tile", 0, -8, 0), ("solid", 0, -64, 0))
    bodies = Bodies(parts, studio.profiles)
    assert not list(bodies.collisions())
    assert bodies.blocker(1, (0, -1, 0), {0, 2}) == 2
    assert bodies.blocker(1, (0, -1, 0), {0}) is None


def test_two_loose_tiles_cannot_reuse_the_same_stud(studio):
    model(studio, ("plate", 0, 0, 0), ("tile", 0, -16, 0), ("tile", 0, -24, 0))
    report = studio.fit_groups("trial.ldr")
    assert report["components"] == 2 and report["collisions"] == 0
    assert len(report["moved_groups"]) == 1 and report["parts"] == 3
    with pytest.raises(ValueError, match="disconnected"):
        studio.publish_model("trial.ldr")


@pytest.mark.parametrize("size", [2, 6])
def test_transverse_joints_require_a_prebuilt_section(studio, size):
    from src.utils.pip_source_model import flat_view

    # Each row can only be separated sideways and each column vertically.
    # The small square requires a carried pair. Six across exceeds the
    # bench search capacity and forces the recursive assembly planner.
    parts = model(studio, *(("plate", x * 20, -y * 8, 0) for y in range(size) for x in range(size)))
    bodies = Bodies(parts, studio.profiles)
    links = [{} for _ in parts]
    for i in range(len(parts)):
        if i % size:
            links[i][i-1] = {(1, 0, 0)}
            links[i-1][i] = {(-1, 0, 0)}
        if i >= size:
            links[i][i-size] = {(0, -1, 0)}
            links[i-size][i] = {(0, 1, 0)}
    moves, locked = dismantle(links, bodies)
    assert not locked and any(move.children for move in moves)
    assert sorted(i for move in moves for i in move.members) == list(range(size**2))
    count, text = _directions(parts, moves, links, bodies)
    assert count > len(parts)
    assert "0 FILE Assembly-1.ldr" in text and "DIRECTION Slide the completed assembly" in text
    assert sorted(flat_view(text).splitlines()) == sorted(map(row, parts))
    assert flat_view(text.replace("\r\n", "\n")) == flat_view(text)


def test_incompatible_simultaneous_contacts_have_no_insertion_order(studio):
    parts = model(studio, ("plate", 0, 0, 0), ("plate", 0, -8, 0))
    assert dismantle([{1: set()}, {0: set()}], Bodies(parts, studio.profiles)) == ([], [0, 1])


def test_step_preview_follows_the_checked_order(studio, monkeypatch):
    model(studio, ("tile", 0, -8, 0), ("plate", 0, 0, 0))
    monkeypatch.setattr(studio, "preview", lambda parts, *_: [p.name for p in parts])
    assert studio.render_steps(1) == ["plate.dat"]


@pytest.mark.skipif(not (Path.home() / "ldraw/parts/3005.dat").exists(), reason="Local LDraw data")
def test_library_stud_side_mount_pin_and_bar():
    profiles = Profiles(Library(Path.home() / "ldraw"))
    for first, second, xyz, rot in [
        ("3005", "3005", (0, -24, 0), kit.ry(45)),
        ("11211", "3024", (-10, 10, -18), kit.rx(90)),
        ("3700", "2780", (0, 10, 10), kit.ry(90)),
        ("3957b", "85861", (0, -88, 0), kit.I),
    ]:
        m = kit.Model()
        m.add(first, 4, 0, 0, 0)
        m.add(second, 4, *xyz, rot)
        result = inspect(profiles, expand(sections("\n".join(m.groups["main.ldr"]))))
        assert result.instructions, (first, second, result.report)
