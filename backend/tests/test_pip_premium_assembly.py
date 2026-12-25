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


def test_named_module_has_a_separate_build_and_a_measured_mount(studio):
    base = [f"1 4 0 {-8*n} 0 1 0 0 0 1 0 0 0 1 plate.dat" for n in range(24)]
    text = "\n".join(["0 FILE root.ldr", *base[:20], "1 16 0 0 0 1 0 0 0 1 0 0 0 1 cap.ldr",
                      "0 FILE cap.ldr", *base[20:]])
    studio.write_file("model.mpd", text)
    studio.publish_model()
    guide = studio.instructions
    groups = sections(guide)
    cap = next(name for name, pieces in groups.items() if sorted(map(row, pieces)) == sorted(base[20:]))
    mount = guide.lower().split(f" {cap}\r\n", 1)[1].split("0 step", 1)[0]
    axis = mount.split("0 !brickbuilder approach ", 1)[1].splitlines()[0]
    assert list(map(float, axis.split())) == [0, -1, 0]
    assert "slide the completed assembly down from above." in mount
    assert sorted(map(row, expand(sections(guide)))) == sorted(base)


def test_balance_warning_uses_actual_ground_contacts(studio):
    from pip_premium.assembly.fit import support_warning

    parts = model(studio, ("plate", 0, 0, 0), ("plate", 50, -8, 0))
    assert "Lowest contact #0" in support_warning(Bodies(parts, studio.profiles))
    parts[1].xyz[1] = 0
    assert support_warning(Bodies(parts, studio.profiles)) is None


def test_first_blocker_can_be_far_from_the_mutual_obstruction():
    from pip_premium.assembly.order import blocked_pairs

    class Blocked:
        def blocker(self, i, direction, obstacles):
            return {0: 1, 1: 3, 2: 4, 4: 2}.get(i)

    links = [{(i+1) % 5: {(0, -1, 0)}} for i in range(5)]
    assert blocked_pairs(links, Blocked(), list(range(5))) == [(2, 4), (4, 2)]


def test_short_bearing_strips_are_measured_in_all_four_rotations():
    from pip_premium.assembly.profiles import _sockets

    solid = np.zeros((10, 2, 10), dtype=bool)
    # A diagonal tube and two short, perpendicular bearing walls.
    solid[2, :, 2] = solid[8, :, 3] = solid[3, :, 8] = True
    lip = np.array([[[-10, 4, -10], [10, 4, -10], [10, 4, 10]]])
    origin = np.array([-10, 0, -10])
    for k in range(4):
        assert (0, 4, 0) in set(_sockets(lip, origin, np.rot90(solid, k, (0, 2))))
    solid[8, :, 3] = False
    assert (0, 4, 0) not in set(_sockets(lip, origin, solid))


def test_two_anchor_mount_solves_the_twist_in_the_stud_plane(studio, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "refs").mkdir()
    studio.measure_joints("plate,side")
    (tmp_path / "refs/joints.json").write_text(studio.ws.read("refs/joints.json"))
    m = kit.Model()
    left = m.add("side", 4, 0, 0, 0)
    right = m.add("side", 4, 0, 100, 20)
    first = m.add("plate", 16, 0, 0, 0, group="arm.ldr")
    last = m.add("plate", 16, 100, 0, -20, group="arm.ldr")
    with pytest.raises(ValueError, match="equal spacing"):
        m.snap("arm.ldr", 4, left, foot=first, brace=(left, last, 0, 0))
    _, base, rot, _ = m.snap("arm.ldr", 4, left, foot=first, brace=(right, last, 0, 0))
    np.testing.assert_allclose(np.array(base) + kit.apply(rot, (0, 8, 0)), (10, 0, 0), atol=1e-6)
    np.testing.assert_allclose(np.array(base) + kit.apply(rot, (100, 8, -20)), (10, 100, 20), atol=1e-6)


def test_large_module_warning_counts_actual_studs_and_later_braces(studio):
    from pip_premium.assembly import _single_stud_mounts
    from pip_premium.assembly.order import Move

    parts = model(studio, *(("plate", 0, -8*n, 0) for n in range(21)))
    moves = [Move(tuple(range(1, 21)), (0, -1, 0))]
    links = [set() for _ in parts]
    links[1].add(0)
    sites = {(0, 1): {(0, 0, 0)}}
    assert len(list(_single_stud_mounts(parts, moves, links, sites))) == 1
    assert not list(_single_stud_mounts(parts, moves, links, {(0, 1): {(0, 0, 0), (20, 0, 0)}}))
    links[2].add(0)
    assert not list(_single_stud_mounts(parts, moves, links, sites))


def test_display_requires_two_real_retaining_studs_and_straight_lift(studio):
    # Each layer is a single rigid part with two real studs and sockets.
    file = studio.lib.files["plate.dat"].with_name("pair.dat")
    file.write_text("0 Pair\n" + "\n".join(f"1 16 {x} 0 0 1 0 0 0 1 0 0 0 1 plate.dat" for x in (-10, 10)))
    studio = Studio(Library(file.parents[1]), {}, {})
    studio.require_lift = True

    def display(part, stand=0, item=-8):
        m = kit.Model()
        for group, y in (("stand.ldr", stand), ("object.ldr", item)):
            m.add(group, 16, 0, y, 0)
            m.add(part, 4, 0, 0, 0, group=group)
        studio.write_file("model.mpd", "\n".join(f"0 FILE {name}\n" + "\n".join(lines)
                                                  for name, lines in m.groups.items()))
    display("plate")
    assert "1 retaining studs" in studio.check_model()["error"]
    with pytest.raises(ValueError, match="retaining studs"):
        studio.publish_model()
    display("pair", -8, 0)
    assert "upward release" in studio.check_model()["error"]
    display("pair")
    assert studio.publish_model()["release_studs"] == 2
    assert studio.instructions.count("0 STEP") == 2


def test_whole_object_sweep_catches_a_canopy_over_clear_joints(studio):
    from pip_premium.display import check_lift

    text = """0 FILE main.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 stand.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 object.ldr
0 FILE stand.ldr
1 4 0 -32 0 1 0 0 0 1 0 0 0 1 tile.dat
0 FILE object.ldr
1 4 0 -8 0 1 0 0 0 1 0 0 0 1 plate.dat"""
    groups = sections(text)
    with pytest.raises(ValueError, match="blocks lifting"):
        check_lift(studio.profiles, groups, expand(groups))


def test_fine_grid_catches_a_thin_flange_without_changing_port_measurements(studio):
    from pip_premium.display import check_clearance

    # A 0.9 LDU flange sits between the standard samples at x=-1 and x=1.
    path = studio.lib.files["plate.dat"].with_name("flange.dat")
    path.write_text("0 Flange\n" + "\n".join([
        *box(-10, 0, -10, 8, 8, 20), *box(0, 0, -10, .9, 8, 20)
    ]))
    studio = Studio(Library(path.parents[1]), {}, {})
    parts = model(studio, ("flange", 0, 0, 0), ("solid", 10, 0, 0))
    before = studio.profiles.get("flange.dat")
    regular = Bodies(parts, studio.profiles)
    assert list(regular.collisions()) == []
    with pytest.raises(ValueError, match="Fine mesh conflict"):
        check_clearance(studio.profiles, parts, 1)
    assert studio.profiles.get("flange.dat") is before
    assert list(regular.collisions()) == []
    with pytest.raises(ValueError, match="Fine mesh obstruction"):
        check_clearance(studio.profiles, model(studio, ("tile", 0, -32, 0), ("tile", 0, 0, 0)), 1)


def test_recipe_uses_measured_contacts_stock_and_nested_poses(studio, tmp_path, monkeypatch):
    from pip_premium import recipes, research
    from pip_premium.references import Shelf

    monkeypatch.chdir(tmp_path)
    parts = kit.Model()
    parts.add("branch.ldr", 4, 100, 40, 70, kit.ry(90))
    parts.add("plate", 16, 20, 0, 0, group="branch.ldr")
    parts.add("tile", 16, 20, -8, 0, group="branch.ldr")
    parts.add("side", 16, 20, 8, 0, group="branch.ldr")
    parts.save("oak.mpd")
    studio.shelf = Shelf(tmp_path)
    studio.ws.references["refs/stock.json"] = json.dumps({"plate": [4], "tile": [4]})
    feature = {"set": "oak", "feature": "branch", "parts": "plate"}
    # The small fixture uses the complete parent transform.
    studio.shelf.assemblies = {"refs/library/1.mpd#main.ldr": "Oak branch"}
    example = research.collect(studio, [feature])["1"]
    assert not example["download"]
    assert [p["part"] for p in example["parts"]] == ["plate", "tile"]
    assert [p["joins"] for p in example["parts"]] == [[1], [0]]
    proposal = {"indices": [0, 1], "feature": "branch", "steps": ["Lay plate", "Cap with tile"]}
    selected, guide = recipes._select(studio, example, proposal)
    assert guide.count("0 STEP") == 2
    assert selected["parts"][1][2] == [0, -8, 0]
    assert selected["parts"][0][3] == pytest.approx(kit.ry(90))
    for invalid in ([0, 0], [0, -1], [False, 1], [0, 2], ["0", 1], [1], {}, None):
        assert recipes._select(studio, example, dict(proposal, indices=invalid)) is None
    selected["source"] = "https://library.ldraw.org/omr/sets/1"
    plan = {"1": selected}
    (tmp_path / "refs").mkdir()
    (tmp_path / "refs/recipes.json").write_text(json.dumps(plan))
    m = kit.Model()
    with pytest.raises(ValueError):
        m.recipe("1", [4], 0, 0, 0)
    with pytest.raises(KeyError):
        m.recipe("missing", [4, 4], 0, 0, 0)
    base, tip = m.recipe(1, [4, 4], 60, 32, -20, kit.rz(90), group="trunk.ldr")
    assert base[3] == tip[3] == "trunk.ldr"
    np.testing.assert_allclose(tip[1], [68, 32, -20])
    m.add("trunk.ldr", 16, 10, 0, 0, kit.ry(90))
    m.save()
    studio.write_file("model.mpd", Path("model.mpd").read_text())
    studio.publish_model()
    assembled = expand(sections(studio.published[0]))
    assembled[0].color = 14
    assert recipes.coverage(assembled, plan) == {"1": 2}
    assert recipes.coverage(assembled[:1], plan) == {"1": 0}
    assembled[1].xyz[2] += 8
    assert recipes.coverage(assembled, plan) == {"1": 0}
    example["parts"][0]["joins"].clear()
    example["parts"][1]["joins"].clear()
    assert recipes._select(studio, example, proposal) is None
    example["parts"][1]["joins"] = [0]
    example["parts"][1]["xyz"] = [0, -4, 0]
    assert recipes._select(studio, example, proposal) is None  # Even a claimed join cannot bypass collisions.
