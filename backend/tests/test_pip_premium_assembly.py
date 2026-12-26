"""Independent test solids. No Standard kit, fixtures or validation code."""

import json
import sys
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
    skipped, = example["shape_only"]
    assert skipped["part"] == "side.dat" and skipped["reason"] == "outside inventory"
    assert skipped["xyz"] == [0, 8, 0]
    assert skipped["rotation"] == pytest.approx(kit.ry(90))
    studio.ws.references["refs/stock.json"] = "{}"
    report = studio.use_blueprint("refs/library/1.mpd#main.ldr", "branch.ldr")
    assert report["unverified"] == 3 and not report["measured"]
    assert json.loads(studio.ws.read(report["shape_only"]))[1]["xyz"] == [0, -8, 0]
    studio.ws.references["refs/stock.json"] = json.dumps({"plate": [4], "tile": [4]})
    proposal = {"indices": [0, 1], "feature": "branch", "steps": ["Lay plate", "Cap with tile"]}
    selected, guide = recipes._select(studio, example, proposal)
    assert guide.count("0 STEP") == 2
    assert selected["parts"][1][2] == [0, -8, 0]
    assert selected["parts"][0][3] == pytest.approx(kit.ry(90))
    assert recipes._select(studio, example, dict(proposal, indices=[1]))
    for invalid in ([0, 0], [0, -1], [False, 1], [0, 2], ["0", 1], [], {}, None):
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


def test_reference_pair_is_local_and_only_lists_free_sites_on_the_actual_pair(studio):
    from pip_premium import research
    from pip_premium.candidate.studies import _coupling

    side = kit.rz(90)
    pieces = model(studio, ("tile", 26, 0, 0, side), ("plate", 18, 0, 0, side), ("side", 0, 0, 0))
    query = {"feature": "side", "parts": "side"}
    stock = {"side": [4], "plate": [4]}
    original, _ = research._measure(studio, pieces, query, stock)
    assert all("sourceIndex" not in row for row in original)
    measured, missed = research._measure(studio, pieces, query, stock, indexed=True)
    assert [row["sourceIndex"] for row in measured] == [2, 1]
    assert missed[0]["part"] == "tile.dat"
    card = _coupling(studio, pieces, measured)
    assert card["ids"] == ["side", "plate"]
    assert card["Bxyz"] == [18, 0, 0]
    assert card["Brot"] == pytest.approx(side)
    assert card["pullB"] == [1, 0, 0]
    assert card["studXYZ"] == [10, 0, 0]
    assert card["open"] == [["A", "socket", 0, 0, 8, 0, 0, 1, 0]]
    rotation = np.array(kit.ry(90)).reshape(3, 3)
    for part in pieces:
        part.xyz = rotation @ part.xyz + [300, -240, 280]
        part.rotation = rotation @ part.rotation
    assert _coupling(studio, pieces, measured) == card
    measured, _ = research._measure(studio, pieces[1:], query, stock, indexed=True)
    exposed = _coupling(studio, pieces[1:], measured)
    assert ["B", "stud", 0, 18, 0, 0, 1, 0, 0] in exposed["open"]


@pytest.mark.parametrize("failure", ["reflection", "missing", "static", "path"])
def test_reference_pair_requires_rigid_poses_contact_and_clearance(studio, monkeypatch, failure):
    from pip_premium import research
    from pip_premium.candidate.studies import _coupling

    pieces = model(studio, ("plate", 0, 0, 0), ("tile", 0, -8, 0))
    query = {"feature": "plate", "parts": "plate"}
    rows, _ = research._measure(studio, pieces, query, {"plate": [4], "tile": [4]}, indexed=True)
    assert _coupling(studio, pieces, rows)
    if failure == "reflection":
        for part in pieces:
            part.rotation[0, 0] = -1
    elif failure == "missing":
        pieces[1].xyz[1] -= 8
    else:
        # Simulate a conflict visible only on the fine grid.
        def hit(self, i, j, pull=None):
            return self.pitch == 1 and (pull is None) == (failure == "static")

        monkeypatch.setattr(Bodies, "hit", hit)
    assert _coupling(studio, pieces, rows) is None


def test_reference_pair_checks_lot_totals_and_skips_occupied_sockets(studio):
    from pip_premium import research
    from pip_premium.candidate.studies import _coupling

    parts = model(studio, ("plate", 0, 0, 0), ("plate", 0, -8.01, 0), ("tile", 0, -16, 0))
    rows, _ = research._measure(studio, parts, {"feature": "plate", "parts": ""},
                                {"plate": [4], "tile": [4]}, indexed=True)

    def only_one_plate(pair):
        if sum(p.name == "plate.dat" for p in pair) > 1:
            raise ValueError("Restricted lot")

    studio.validate_parts = only_one_plate
    assert _coupling(studio, parts, rows)["ids"] == ["plate", "tile"]
    assert _coupling(studio, parts, rows)["open"] == []


@pytest.mark.parametrize("yaw,cell", [(0, (0, 0)), (90, (0, 1)), (180, (1, 0)), (-90, (0, 0))])
def test_measured_side_pair_reuses_kit_in_named_children(studio, tmp_path, monkeypatch, yaw, cell):
    from pip_premium.candidate import studies
    from pip_premium.candidate.shapes import pair

    monkeypatch.chdir(tmp_path)
    Path("refs").mkdir()
    studio.lib.titles["3024.dat"] = "Plate"
    studio.lib.files["3024.dat"] = studio.lib.files["plate.dat"]
    rotated = kit.rz(90)
    # Raise the side stud so the lower edge is flush with the underside of the support.
    data = studio.lib.files["side.dat"]
    data.write_text(data.read_text().replace("10 0 0 0 -1 0", "10 -2 0 0 -1 0"))
    parts = model(studio, ("side", 0, 0, 0), ("plate", 18, -2, 0, rotated))
    recipe = studies._mount(studio, parts, 11)
    assert recipe["mount"] == {"key": 11, "WDH": [2, 1, 3], "studXZ": [0, 0]}
    Path("refs/recipes.json").write_text(json.dumps({"11": recipe}))
    m = kit.Model()
    child = m.child("local")
    seat, = pair(child, 11, 3, 2, 4, yaw, colors=[4, 4])
    assert seat == (3 + cell[0], 2 + cell[1], 3)
    m.put(child)
    assert len(m.groups["main.ldr"]) == 1
    assert len(child.groups[child.name]) == 2
    m.save()
    pieces = expand(sections(Path("model.mpd").read_text()))
    assert pieces[0].xyz.tolist() == [20 * seat[0] + 10, -40, 20 * seat[1] + 10]
    assert pieces[1].rotation.ravel() == pytest.approx(kit.mul(kit.ry(yaw), rotated))
    assert inspect(studio.profiles, pieces, dual=True).instructions
    with pytest.raises(ValueError, match="missing"):
        pair(child, 12, 0, 0, 0)
    with pytest.raises(ValueError, match="quarter-turn"):
        pair(child, 11, 0, 0, 0, 45)
    with pytest.raises(ValueError, match="integer color"):
        pair(child, 11, 0, 0, 0, colors=[16])


def test_reference_size_is_unsliced_and_larger_motif_can_be_selected(studio):
    from pip_premium import engineering, recipes, research

    parts = model(studio, *(("plate", 0, -8 * i, 0) for i in range(80)))
    feature = {"feature": "plate", "parts": "plate"}
    stock = {"plate": [4]}
    studio.ws.references["refs/stock.json"] = json.dumps(stock)
    rows, skipped = research._measure(studio, parts, feature, stock)
    assert not skipped
    assert len(rows) == 80
    example = {"feature": "column", "title": "Column", "set": "1-1", "section": "main.ldr",
                   "path": "refs/1.mpd", "source": None, "download": None, "parts": rows}
    query = engineering.request(studio, [], {"1": example})
    assert len(json.loads(query["messages"][0]["content"][0]["text"])["examples"]["1"][-1]) == 80
    field = query["tools"][0]["input_schema"]["properties"]["indices"]
    assert "maxItems" not in field and "minItems" not in field
    proposal = {"indices": list(reversed(range(80))), "feature": "column", "steps": ["Build up.", "Seat on studs."]}
    seed, steps = recipes._select(studio, example, proposal)
    assert len(seed["parts"]) == len(expand(sections(steps))) == 80
    assert not recipes._select(studio, example, dict(proposal, indices=[0, 79]))


def _column_builder(studio):
    studio.lib.colors[1] = ("Blue", (0, 0, 255))
    studio.lib.titles["3024.dat"] = "Plate"
    studio.lib.files["3024.dat"] = studio.lib.files["plate.dat"]
    studio.ws.references["refs/stock.json"] = '{"plate":[4,1]}'
    example = {
        "feature": "column", "title": "Column", "set": "1-1", "section": "main.ldr", "path": "refs/1.mpd",
        "source": None, "download": None, "parts": [
            {"part": "plate", "color": 4, "xyz": [0, -8 * i, 0], "rotation": list(kit.I), "joins": [1-i]}
            for i in range(2)
        ],
    }
    spec = {
        "example": "1", "indices": [0, 1], "feature": "Tower", "steps": ["Stack plates.", "Mount on one stud."],
        "unit": "layers", "scope": "whole", "size": 3, "other_size": 5, "color": 4, "other_color": 1,
        "code": """from kit import *
def build(m, size, color):
    m.recipe('seed', [color]*2, 20, 0, 0)
    for i in range(2, size):
        m.add('plate', color, 20, -8*i, 0)
""",
    }
    return {"1": example}, spec


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS guest integration")
def test_real_builder_variants_mount_persistence_and_reuse_without_research(studio, tmp_path, monkeypatch):
    from decimal import Decimal

    from pip_premium import agent, recipes
    from pip_premium.builder_store import BuilderStore

    examples, spec = _column_builder(studio)
    definition, first = recipes._validate(studio, examples, spec)
    assert [row["parts"] for row in definition["variants"]] == [3, 3, 5, 5]
    assert first.measurements["mount"]["xyz"][0] == 20
    store = BuilderStore(tmp_path / "private")
    session = agent.Session(None, tmp_path, Decimal(2), None)
    plan = recipes.Plan(definition, first, "whole").install(session, studio)
    plan.record(session, studio, store)
    assert not store.shortlist("tower")
    plan.publish(studio)
    plan.record(session, studio, store)
    key, = store.shortlist("tower")
    assert "code" not in store.shortlist("tower")[key]
    assert not BuilderStore(tmp_path / "other").shortlist("tower")
    assert "recipe-1.png" in {p.name for p in tmp_path.iterdir()}

    fresh = Studio(studio.lib, {}, {}, shelf=object())
    fresh.ws.references["refs/stock.json"] = '{"plate":[4,1]}'
    monkeypatch.setattr(recipes.research, "collect", lambda *_: pytest.fail("Repeated research"))
    choice = {"id": key, "size": "larger", "color": 1, "scope": "component"}
    reused = recipes.prepare(session, fresh, [], [{}], store=BuilderStore(tmp_path / "private"), choice=choice)
    assert reused.reused and reused.scope == "component"
    assert len(reused.build.parts) == 5 and {p.color for p in reused.build.parts} == {1}
    assert session.spent == 0
    mount = reused.build.measurements["mount"]
    y = 0 if mount["kind"] == "socket" else -8
    fresh.run_python(f"""from kit import *
m=Model()
m.component('1', 60, 0, 40, ry(90))
m.add('3024',4,60,{y},40)
m.save()""")
    assert fresh.check_model()["steps"] == 6
    assert all(np.allclose(p.xyz[::2], [60, 40]) for p in expand(sections(fresh.ws.read("model.mpd"))))
    fresh.validate_parts = lambda parts: (_ for _ in ()).throw(ValueError("no stock"))
    assert not recipes.prepare(session, fresh, [], [], store=store, choice=choice)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS guest integration")
def test_builder_rejects_fake_controls_and_missing_seed(studio):
    from pip_premium import recipes

    examples, spec = _column_builder(studio)
    with pytest.raises(ValueError, match="Increasing size"):
        recipes._validate(studio, examples, {**spec, "code": spec["code"].replace("2, size", "2, 3")})
    with pytest.raises(ValueError, match="primary color"):
        recipes._validate(studio, examples, {**spec, "code": spec["code"].replace("    m.recipe", "    color=4\n    m.recipe")})
    with pytest.raises(ValueError, match="source geometry"):
        recipes._validate(studio, examples, {**spec, "code": "def build(m,size,color): m.add('plate',4,0,0,0)"})


def test_builder_fine_geometry_can_veto_a_standard_fit(studio, monkeypatch):
    parts = model(studio, ("plate", 0, 0, 0), ("plate", 0, -8, 0))
    monkeypatch.setattr(Bodies, "hit", lambda self, i, j, pull=None: self.pitch == 1)
    assert inspect(studio.profiles, parts).instructions
    assert inspect(studio.profiles, parts, dual=True).report["collisions"] == 1


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS guest integration")
def test_specialized_builder_keeps_parent_and_rechecks_every_variant(studio, tmp_path):
    from decimal import Decimal

    from pip_premium import agent, recipes
    from pip_premium.builder_store import BuilderStore

    examples, spec = _column_builder(studio)
    original, _ = recipes._validate(studio, examples, spec)
    store = BuilderStore(tmp_path / "store")
    parent = store.save(original)
    revised = dict(spec, code=spec["code"].replace("2, size", "2, size+1"), feature="Column with a cap")
    choice = {"id": parent, "size": "larger", "color": 1, "scope": "adapt"}
    plan = recipes._specialize(studio, original, revised, choice)
    assert len(plan.build.parts) == 6
    assert [v["parts"] for v in plan.definition["variants"]] == [4, 4, 6, 6]
    assert store.load(parent)["spec"] == spec
    session = agent.Session(None, tmp_path, Decimal(4), None)
    plan.install(session, studio)
    plan.publish(studio)
    plan.record(session, studio, store)
    cards = store.shortlist("Column with a cap")
    assert len(cards) == 2 and parent in cards
    child, = cards.keys() - {parent}
    assert store.load(child)["parent"] == parent
    assert store.load(parent)["spec"] == spec


def test_calibrated_mates_are_local_to_one_pair_and_pose(studio):
    from pip_premium.assembly.wheels import axle_fit
    from pip_premium.geometry import Piece

    def part(name, xyz, rotation=kit.I):
        return Piece(name + ".dat", 4, np.array(xyz, float), np.array(rotation).reshape(3, 3))

    carrier = part("2458", (0, 0, 0))
    rim = part("66727", (0, 10, -20))
    wheels = studio.profiles.wheels
    assert wheels.match(carrier, rim)
    rim.xyz[2] += 1
    assert not wheels.match(carrier, rim)
    rim.xyz[2] -= 1
    rim.rotation = np.array(kit.ry(180)).reshape(3, 3)
    assert not wheels.match(carrier, rim)
    assert not wheels.match(carrier, part("unknown", (0, 10, -20)))
    assert not wheels.match(carrier, part("18976", (0, 10, -20)))  # cross bore
    assert wheels.match(carrier, part("55981", (0, 10, -30), kit.ry(180)))
    pin = part("3749", (40, 10, 0))
    support = part("18975", (0, 0, 0))
    assert wheels.match(support, pin)
    assert not wheels.match(support, part("3749", (40, 11, 0)))
    assert not wheels.match(support, part("3749", (40, 10, 0), kit.ry(180)))
    assert wheels.match(part("3700", (0, 0, 0)), part("3749", (0, 10, -10), kit.ry(90)))
    shaft = part("44294", (0, 0, 0))
    hub = part("56145", (58, 0, 0), kit.ry(90))
    assert axle_fit(shaft, hub)
    assert not axle_fit(part("44294", (0, 0, 0), kit.rx(45)), hub)
    assert not axle_fit(part("44294", (0, 1, 0)), hub)
    assert not axle_fit(part("44294", (-30, 0, 0)), hub)
    assert not axle_fit(shaft, part("3001", (58, 0, 0), kit.ry(90)))


def test_verified_library_wheel_and_axle_builds_and_near_misses():
    from copy import deepcopy

    from pip_agent.examples.premium_library import SetShelf
    from pip_agent.ldraw import default_library_dir
    from pip_premium import refinement
    from pip_premium.assembly import row
    from pip_premium.assembly.fit import contacts
    from pip_premium.geometry import Piece

    if not (default_library_dir() / "parts/18976c01.dat").exists():
        pytest.skip("Requires local official LDraw parts")
    shelf = SetShelf(None)
    studio = Studio(Library(default_library_dir()), {}, {}, shelf)
    refinement.prepare(studio, {"display": "fixed"})
    path = next(k for k, v in shelf.descriptions.items() if v.startswith("75892-1 "))
    key = path + "#75892 - wheel.ldr"
    result = studio.use_blueprint(key, "wheel.ldr")
    assert result["measured"] == 4 and result["joined_pairs"] == 3
    assert result["source_fit"]["steps"] == 4 and result["source_fit"]["collisions"] == 0
    assert not result["realigned_copy"]
    parts = expand(sections(studio.ws.read("wheel.ldr")))
    assert [p.name for p in parts] == ["18976.dat", "18977.dat", "18978a.dat", "3749.dat"]
    for i, delta in [(1, (0, 1, 0)), (2, (0, 0, -3)), (3, (0, 0, 3))]:
        moved = deepcopy(parts)
        moved[i].xyz += delta
        assert not inspect(studio.profiles, moved, dual=True).instructions
    for p in parts:
        r = np.array(kit.ry(90)).reshape(3, 3)
        p.rotation = r @ p.rotation
        p.xyz = r @ p.xyz + (40, -80, 10)
    assert inspect(studio.profiles, parts, dual=True).instructions
    parts.append(Piece("3001.dat", 4, parts[0].xyz.copy(), np.eye(3)))
    assert inspect(studio.profiles, parts, dual=True).report["collisions"]

    # One wheel in the rear and both in the front of this MPD are 1 LDU
    # off their mount axes. Keep both originals and recheck each aligned copy.
    source = expand(sections(studio.load_reference(path)))
    wheels = list(studio.profiles.wheels.resolve(source))
    carriers = [p for p in wheels if p.name == "18975.dat"]
    assert len(carriers) == 2
    for carrier in carriers:
        unit = [p for p in wheels if (p is carrier or p.section == "75892 - wheel.ldr")
                and abs(p.xyz[2] - carrier.xyz[2]) < .01]
        assert len(unit) == 9
        original = "\n".join(row(p) for p in unit)
        studio.ws.references["refs/mount.ldr"] = original
        result = studio.use_blueprint("refs/mount.ldr#main.ldr", "mount.ldr")
        assert result["source_fit"]["collisions"] and "steps" not in result["source_fit"]
        copy = result["realigned_copy"]
        assert list(copy["shifts"].values()) in ([[0, -1, 0]], [[0, 1, 0]])
        assert copy["fit"]["steps"] == 9 and copy["fit"]["joined_pairs"] == 8
        assert studio.ws.read("refs/mount.ldr") == original
        assert not inspect(studio.profiles, expand(sections(studio.ws.read("mount.ldr"))), dual=True).instructions
    studio.use_blueprint(key, "wheel.ldr")
    assert "refs/aligned.ldr" not in studio.ws.references

    model = kit.Model()
    for x in (-70, -30, 30, 70):
        model.add(3700, 0, x, -64, 0, kit.ry(90))
    model.add(3034, 0, 0, -72, 0)
    for side in (-1, 1):
        model.add(44294, 71, side * 75, -54, 0)
        model.add(3713, 71, side * 90, -54, 0, kit.ry(90))
        model.add(56145, 71, side * 133, -54, 0, kit.ry(90 * side))
        model.add(44309, 0, side * 133, -54, 0, kit.ry(90 * side))
    axle = expand(sections("\n".join(model.groups["main.ldr"])))
    good = inspect(studio.profiles, axle, studio.validate_parts, dual=True)
    assert good.instructions and good.report["components"] == 1 and not good.report["collisions"]
    axle[5].rotation = np.array(kit.rx(45)).reshape(3, 3)
    assert 7 not in contacts(axle, studio.profiles)[5]
    assert not inspect(studio.profiles, axle, dual=True).instructions


def test_one_by_one_rejects_loose_colliding_and_over_inventory_sections(studio):
    from pip_premium.assembly import modules

    base = modules.check(studio, [], model(studio, ("plate", 0, 0, 0)))
    with pytest.raises(ValueError, match="Section alone.*disconnected"):
        modules.check(studio, [base], model(studio, ("plate", 0, -8, 0), ("plate", 80, -8, 0)))
    with pytest.raises(ValueError, match="Combined model.*disconnected"):
        modules.check(studio, [base], model(studio, ("plate", 40, -8, 0)))
    with pytest.raises(ValueError, match="Combined model.*conflict"):
        modules.check(studio, [base], model(studio, ("plate", 2, 0, 0)))

    def validate(parts):
        if len(parts) > 1:
            raise ValueError("No more red plates")

    studio.validate_parts = validate
    with pytest.raises(ValueError, match="Combined model.*No more red plates"):
        modules.check(studio, [base], model(studio, ("plate", 0, -8, 0)))
    assert base.parts[0].xyz.tolist() == [0, 0, 0]


def test_one_by_one_requires_a_clear_intact_mount(studio, monkeypatch):
    from pip_premium.assembly import modules

    base = modules.check(studio, [], model(studio, ("plate", 0, 0, 0)))
    top = model(studio, ("plate", 0, -8, 0))
    assert modules.check(studio, [base], top).outward == (0, -1, 0)
    studs = modules.mounting_studs(studio.profiles, base.parts + top, [-1, -1, 2, 2, 0, 3])
    assert studs == [(-0.5, -0.5, 1.0)]
    monkeypatch.setattr(modules, "DualResolutionBodies", lambda *_: type("Blocked", (), {"blocker": lambda *_: 0})())
    with pytest.raises(ValueError, match="slide into place intact"):
        modules.check(studio, [base], top)


@pytest.mark.parametrize("approved", [False, True])
def test_one_by_one_repairs_before_advancing_and_keeps_the_verified_steps(studio, monkeypatch, tmp_path, approved):
    from types import SimpleNamespace
    from pip_premium import agent, subassemblies, systems
    from pip_premium.geometry import poses
    from src.utils.parts_catalog import PartsCatalog

    responses = iter([
        json.dumps(dict(reference=0, vision="Red tower", search="plate")),
        json.dumps(dict(rules="Tower", modules=[
            dict(name="Base", brief="plate", box=[0, 0, 1, 1, 0, 1], checks=["red"]),
            dict(name="Cap", brief="stack", box=[0, 0, 1, 1, 1, 3], checks=["two plates"]),
        ])),
        "bad", "base", "Please correct the outline", "fixed", "PASS", "cap", "PASS",
    ])
    turns = []

    def send(self, request, count, maximum, *, effort="high", **kwargs):
        assert len(request["messages"]) == 1
        turns.append((effort, request))
        if "tools" in request:
            verdict = dict(choice="new", complete=approved, feedback="Checked")
            block = SimpleNamespace(type="tool_use", name="assess", input=verdict)
            return SimpleNamespace(stop_reason="tool_use", content=[block])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=next(responses))])

    def run_builder(studio, code):
        if code.endswith("bad"):
            raise ValueError("Gap at the rear")
        data = [("plate", 0, -8, 0), ("plate", 0, -16, 0)] if code.endswith("cap") else [("plate", 0, 0, 0)]
        m = kit.Model()
        for name, x, y, z in data:
            m.add(name, 4, x, y, z)
        return "", expand(sections("\n".join(m.groups["main.ldr"])))

    monkeypatch.setattr(systems, "run_builder", run_builder)
    monkeypatch.setattr(agent.Session, "count", lambda *_: 1000)
    monkeypatch.setattr(agent.Session, "send", send)
    catalog = PartsCatalog.from_csv("part_id,color_id,max_quantity\nplate,4,3")
    subassemblies.run(None, studio, "Red tower", tmp_path, inventory=catalog, larger_parts=True)
    assert [effort for effort, _ in turns] == [
        "high", "high", "medium", "medium", "high", "medium", "high", "medium", "high", "high"]
    assert "Gap at the rear" in str(turns[3])
    assert "correct the outline" in str(turns[5])
    assert "largest well-fitting part" in turns[7][1]["system"]
    assert "Verified Base 1 pieces" in str(turns[7])
    assert "Last script" not in str(turns[7])
    assert any(item["type"] == "image" for item in turns[7][1]["messages"][0]["content"])
    draft = studio.ws.read("model.mpd")
    assert len(expand(sections(draft))) == 3
    if approved:
        assert studio.published[0] == draft
        assert poses(expand(sections(studio.instructions))) == poses(expand(sections(draft)))
        assert "0 FILE Assembly-1.ldr" in studio.instructions
        assert "Slide the completed assembly down from above" in studio.instructions
    else:
        assert studio.published is studio.instructions is None
        assert not (tmp_path / "model.ldr").exists()


def test_candidate_builds_rotated_nested_copies_and_replays_every_pose(studio, tmp_path):
    from pip_premium.candidate import assembly
    from pip_premium.geometry import poses

    m = kit.Model()
    m.add("plate", 4, 0, 0, 0)
    body = m.child("Body")
    body.add("plate", 4, 0, 0, 0)
    tip = body.child("Tip")
    tip.add("plate", 4, 0, 0, 0)
    body.put(tip, h=1)
    m.put(body, h=1)
    m.put(body, h=3, a=90)
    path = tmp_path / "nested.mpd"
    m.save(path)
    original = sections(path.read_text())
    result = assembly.check_task(studio, [], original, "Tower")
    source, guide = assembly.final(studio, [result])
    assert len(expand(sections(guide))) == 5
    assert poses(expand(sections(source))) == poses(expand(sections(guide))) == poses(expand(original))
    assert guide.count("COPY 2 2") == 2
    assert guide.count("ORIENTATION") == 2
    assert "0 FILE body-" in guide and "0 FILE tip-" in guide
    # Checking one definition is insufficient. A later instance can miss or overlap.
    for h in (2, 4):
        original["main.ldr"][-1].xyz[1] = -8 * h
        with pytest.raises(ValueError):
            assembly.check_task(studio, [], original, "Tower")
    original["main.ldr"][-1].xyz[1] = -24
    for key in ("main.ldr", "body.ldr"):
        original[key][-1].rotation[1, 1] = -1
    with pytest.raises(ValueError, match="reflection"):
        assembly.check_task(studio, [], original, "Tower")


def test_candidate_rejects_an_unsupported_heavy_module(studio):
    from pip_premium.candidate import assembly

    fixed = model(studio, ("plate", 0, 0, 0))
    load = model(studio, *(("plate", 0, -8*i, 0) for i in range(1, 21)))
    with pytest.raises(ValueError, match="two spaced"):
        assembly._strength(studio, fixed, load)


def test_candidate_validates_all_units_against_one_inventory(studio):
    from pip_premium.candidate import assembly
    from pip_premium import refinement
    from src.utils.parts_inventory import PartsInventory

    inventory = PartsInventory(name="one", parts=[dict(part_id="plate", color_id=4, quantity=1)])
    refinement.prepare(studio, {}, inventory.catalog())
    core = {"main.ldr": model(studio, ("plate", 0, 0, 0))}
    extra = {"main.ldr": model(studio, ("plate", 0, -8, 0))}
    first = assembly.check_task(studio, [], core, "Core")
    with pytest.raises(ValueError, match="Combined model"):
        assembly.check_task(studio, [first], extra, "Second")


@pytest.mark.parametrize("accepted", [True, False])
def test_candidate_visual_repair_preserves_verified_checkpoint(studio, tmp_path, monkeypatch, accepted):
    from types import SimpleNamespace

    from pip_premium import agent, systems
    from pip_premium.candidate import pipeline
    from pip_premium.candidate.ledger import Meter
    from pip_premium.geometry import poses
    from src.utils.parts_inventory import PartsInventory

    inventory = PartsInventory(name="fixture", parts=[
        {"part_id": key, "color_id": 4, "quantity": 2} for key in ("plate", "tile")
    ])
    study = {"vision": "two part stack", "scales": [[1, 1, 2], [2, 1, 2]],
             "features": [{"feature": "stack", "set": "tower", "parts": "plate"}]}
    plan = {"rules": "red", "modules": [
        {"name": "body", "brief": "stack", "box": [0, 0, 1, 1, 0, 2], "checks": ["smooth top"]}
    ]}
    # These replace only the network and sandbox boundaries. Validate each
    # physical proposal, render the review images and replay the actual guides.
    monkeypatch.setattr(Meter, "count", lambda *_: 1000)
    def guest(_studio, script, *, recipes_json=None):
        assert recipes_json is None
        m = kit.Model()
        m.add("plate", 4, 0, 0, 0)
        m.add("tile" if "new_top" in script else "plate", 4, 0, -8, 0)
        return "\n".join(m.groups["main.ldr"])
    monkeypatch.setattr(systems, "run_guest", guest)
    def provider(self, *args, **kwargs):
        answers = {"study": json.dumps(study), "plan": json.dumps(plan), "check_0": "PASS 1",
                   "task_0_try_0": "def build(m): new_top()" if self.bucket=="repair" else "def build(m): start()"}
        if self.stage in ("final", "recheck"):
            approve = accepted and self.stage=="recheck"
            block = SimpleNamespace(type="tool_use", name="assess", input={
                "choice": "new" if approve else "neither", "complete": approve,
                "feedback": "Task 0 needs a smooth top."})
        else:
            block = SimpleNamespace(type="text", text=answers[self.stage])
        usage = SimpleNamespace(model_dump=lambda **kw: {"input_tokens":1000,"output_tokens":60})
        return SimpleNamespace(content=[block], model=agent.MODEL, usage=usage,
                               stop_reason="tool_use" if block.type=="tool_use" else "end_turn")
    monkeypatch.setattr(Meter, "_invoke", provider)
    pipeline.run(None,studio,"tower",tmp_path,inventory=inventory.catalog())
    saved = expand(sections((tmp_path / "draft.mpd").read_text()))
    assert bool(studio.published) == accepted
    assert saved[-1].name == ("tile.dat" if accepted else "plate.dat")
    assert (tmp_path/"model.ldr").exists() == accepted
    if accepted:
        assert poses(expand(sections(studio.instructions))) == poses(saved)


def test_first_copy_is_the_base_when_there_are_no_loose_parts(studio, tmp_path):
    from pip_premium.candidate import assembly
    m = kit.Model()
    child = m.child("stack")
    child.add("plate", 4, 0, 0, 0)
    m.put(child)
    m.put(child, h=1, a=90)
    path = tmp_path / "stack.mpd"
    m.save(path)
    task = assembly.check_task(studio, [], sections(path.read_text()), "stack")
    _, guide = assembly.final(studio, [task])
    assert guide.count("!BRICKBUILDER BASE") == 1
    assert guide.count("COPY 1 2") == guide.count("COPY 2 2") == 1
