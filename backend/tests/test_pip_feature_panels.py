"""Rectangular surfaces and connected two-layer foundations for feature builders."""

import json
import sys
from collections import Counter

import pytest

from pip_agent.ldraw import default_library_dir
from pip_premium import grid, kit
from pip_premium.panels import Panels


@pytest.fixture
def layout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "kit", kit)
    refs = tmp_path / "refs"
    refs.mkdir()

    def factory(parts, *, quantities="", old=False):
        (refs / "stock.json").write_text(json.dumps({str(p): [0] for p in parts}))
        if quantities:
            (refs / "inventory.csv").write_text("part_id,color,quantity,pool\n" + quantities)
        model = kit.Model()
        return model, *grid.grid(model, panels=None if old else Panels)

    return factory


def test_rotate_tiles_to_avoid_an_unfillable_strip(layout):
    _, _, _, original, _ = layout(["3069b"], old=True)
    with pytest.raises(ValueError, match="No stock"):
        original(0, 0, 3, 2, 0, 0)
    model, _, _, tile, _ = layout(["3069b"])
    tile(-1, 2, 3, 2, 5, 0)
    rows = [line.split() for line in model.groups["main.ldr"]]
    assert len(rows) == 3
    assert sorted(tuple(map(float, r[2:6])) for r in rows) == [(0, -48, 50, 1), (0, -48, 70, 1), (30, -48, 60, 0)]
    assert all(row[-1] == "3069b.dat" for row in rows)


def measure(model, parts, w, d):
    sizes = {str(p) + ".dat": dims for dims, p in parts.items()}
    used = Counter()
    perimeter = 0
    for row in model.groups["main.ldr"]:
        fields = row.split()
        u, v = sizes[fields[-1]]
        if float(fields[5]) == 0:
            u, v = v, u
        left = float(fields[2]) / 20 - u / 2
        front = float(fields[4]) / 20 - v / 2
        used.update((x + left, z + front) for x in range(u) for z in range(v))
        perimeter += u + v
    assert used == Counter((x, z) for x in range(w) for z in range(d))
    return len(model.groups["main.ldr"]), perimeter - w - d


@pytest.mark.parametrize("parts,w,d", [(grid.P, 11, 13), (grid.B, 13, 9), (grid.T, 10, 12)])
def test_no_missing_cells_or_growth_in_count_or_joint_length(layout, parts, w, d):
    def measured_fill(old):
        model, *helpers = layout(parts.values(), old=old)
        helpers[[grid.P, grid.B, grid.T].index(parts)](0, 0, w, d, 0, 0)
        return measure(model, parts, w, d)

    count, seams = measured_fill(True)
    new_count, new_seams = measured_fill(False)
    assert new_count <= count and new_seams <= seams


def test_quantity_limit_backtracks_and_counts_direct_placements_in_shared_pool(layout):
    # One 1x4 is left. Taking it strands the two remaining cells.
    model, plate, *_ = layout([3710, 3623], quantities="3710,0,1,0\n3623,0,2,1\n")
    plate(0, 0, 6, 1, 0, 0)
    assert [s.split()[-1] for s in model.groups["main.ldr"]] == ["3623.dat"] * 2
    with pytest.raises(ValueError, match="remaining quantities"):
        plate(0, 0, 3, 1, 2, 0)
    assert len(model.groups["main.ldr"]) == 2

    model, plate, *_ = layout(["3023b", 3024], quantities="3023,0,1,0\n3023b,0,1,0\n3024,0,2,1\n")
    model.add(3023, 0, 20, 0, 10)
    plate(0, 0, 2, 1, 0, 0)
    assert [s.split()[-1] for s in model.groups["main.ldr"]] == ["3023.dat", "3024.dat", "3024.dat"]


def test_finite_stock_search_leaves_room_for_long_plates(layout):
    # The 1x8 must run along the long side. Early broad rows can strand it.
    stock = {"3460": 1, "3024": 6, "3623": 2, "3021": 1, "3795": 1, "3666": 2, "3023b": 2}
    quantities = "".join(f"{pid},0,{n},{pid}\n" for pid, n in stock.items())
    model, plate, *_ = layout(stock, quantities=quantities)
    plate(0, 0, 6, 9, 0, 0)
    assert Counter(line.split()[-1][:-4] for line in model.groups["main.ldr"]) == stock


def test_second_search_axis_preserves_plate_rotation_and_exact_coverage(layout):
    # Sweeping only the short axis exhausts the state budget for this mixed collection.
    stock = {3028: 1, 2445: 1, 60479: 1, 3020: 1, 3024: 4, "3023b": 3, 3623: 2, 3022: 1, 3460: 1, 3027: 1}
    quantities = "".join(f"{pid},0,{n},{pid}\n" for pid, n in stock.items())
    model, plate, *_ = layout(stock, quantities=quantities)
    plate(0, 0, 16, 15, 0, 0)
    assert Counter(row.split()[-1] for row in model.groups["main.ldr"]) == {
        f"{pid}.dat": count for pid, count in stock.items()
    }
    measure(model, grid.P, 16, 15)


def test_limited_stock_can_be_completed_with_unlimited_shapes(layout):
    model, plate, *_ = layout([3710, "3023b"], quantities="3710,0,1,0\n")
    plate(0, 0, 8, 1, 0, 0)
    assert Counter(line.split()[-1] for line in model.groups["main.ldr"]) == {"3710.dat": 1, "3023b.dat": 2}


def test_bond_counts_the_two_layers_together_and_can_bridge_a_split(layout):
    model, plate, *_ = layout([3710, "3023b"], quantities="3710,0,1,0\n3023b,0,2,1\n")
    grid.bond(plate, 0, 0, 4, 1, 0, 0, 0)
    assert Counter(r.split()[-1] for r in model.groups["main.ldr"]) == {"3710.dat": 1, "3023b.dat": 2}


@pytest.mark.skipif(not (default_library_dir() / "parts/3024.dat").exists(), reason="Installed LDraw")
def test_short_and_odd_foundations_pass_real_geometry_and_instruction_replay(layout):
    from pip_premium import refinement
    from pip_premium.assembly import inspect, replay
    from pip_premium.geometry import Library, expand, sections
    from pip_premium.tools import Studio

    studio = Studio(Library(default_library_dir()), {}, {})
    refinement.prepare(studio, {})
    studio.profiles.pair_tests = {}
    stock = json.loads(studio.ws.read("refs/stock.json"))
    options = [pid for pid in grid.P.values() if 0 in stock.get(str(pid), ())]
    for w, d in [(1, 5), (3, 3), (7, 3), (11, 6), (16, 12)]:
        model, plate, *_ = layout(options)
        grid.bond(plate, 0, 0, w, d, 0, 0, 0)
        parts = expand(sections("\n".join(model.groups["main.ldr"])))
        result = inspect(studio.profiles, parts, studio.validate_parts, dual=True)
        assert result.instructions, (w, d, result.report)
        stats = replay.verify(studio, parts, result.instructions)
        assert not stats["tight_access"]
