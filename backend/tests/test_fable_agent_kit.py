import pytest
from fable_agent.checks import _world_boxes
from fable_agent.kit import KitError, rect, ring, to_ldraw

from fable_agent_support import World


def footprint(world, placement):
    boxes = _world_boxes(world.shapes.get(placement.part), placement)
    return (min(b[0] for b in boxes) / 20, min(b[2] for b in boxes) / 20,
            max(b[3] for b in boxes) / 20, max(b[5] for b in boxes) / 20)


def test_place_puts_the_min_corner_on_the_grid_and_the_base_on_the_layer(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.place("3001", "Red", 2, 3, 5)
    placement = kit.build.placements[0]
    # LDraw origin of a 2 x 4 brick is the centre of its top face; Y points down.
    assert placement.position == (80.0, -48.0, 120.0)
    assert placement.color == 4
    assert footprint(world, placement) == (2, 5, 6, 7)


def test_rotation_turns_the_footprint_and_keeps_the_same_corner(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.place("3001", 4, 2, 0, 5, rot=90)
    assert footprint(world, kit.build.placements[0]) == (2, 5, 4, 9)


@pytest.mark.parametrize("facing, low_edge", [("front", "z0"), ("back", "z1"), ("left", "x0"), ("right", "x1")])
def test_facing_points_a_slope_low_edge(tmp_path, facing, low_edge):
    world = World(tmp_path)
    kit = world.kit()
    kit.place("3039", 4, 0, 0, 0, facing=facing)
    placement = kit.build.placements[0]
    boxes = _world_boxes(world.shapes.get("3039"), placement)
    lowest_top = max(boxes, key=lambda b: b[1])  # largest Y is the lowest surface
    x0, z0 = min(b[0] for b in boxes), min(b[2] for b in boxes)
    x1, z1 = max(b[3] for b in boxes), max(b[5] for b in boxes)
    edge = {"z0": lowest_top[2] == z0, "z1": lowest_top[5] == z1,
            "x0": lowest_top[0] == x0, "x1": lowest_top[3] == x1}
    assert edge[low_edge]


def test_colors_accept_names_codes_and_reject_unknown_or_reserved(tmp_path):
    kit = World(tmp_path).kit()
    assert kit.color("sand blue") == kit.color("Sand_Blue") == kit.color(379) == 379
    assert kit.color("Light Bluish Gray") == 71
    with pytest.raises(KitError, match="Did you mean"):
        kit.color("Sand_Blu")
    for bad in (16, 24, 12345, True, None):
        with pytest.raises(KitError):
            kit.color(bad)


def test_fill_covers_every_cell_once_and_prefers_large_parts(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.fill(rect(0, 0, 4, 4), 0, "Green", kind="plate")
    covered = []
    for placement in kit.build.placements:
        x0, z0, x1, z1 = footprint(world, placement)
        covered += [(x, z) for x in range(int(x0), int(x1)) for z in range(int(z0), int(z1))]
    assert sorted(covered) == sorted(rect(0, 0, 4, 4))
    assert {p.part for p in kit.build.placements} == {"3020"}


def test_fill_staggers_seams_between_layers_and_interlocks_corners(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.fill(ring(0, 0, 9, 6), 0, "Red", layers=2)
    seams = {0: set(), 1: set()}
    corner_owner = {}
    for placement in kit.build.placements:
        layer = 0 if placement.position[1] == -24 else 1
        x0, z0, x1, z1 = footprint(world, placement)
        if z0 == 0 and z1 == 1:  # front wall
            seams[layer].add(x1)
        if x0 == 0 and z0 == 0:
            corner_owner[layer] = "x" if x1 - x0 > 1 else "z"
    inner = lambda values: {v for v in values if 0 < v < 9}  # noqa: E731
    assert inner(seams[0]) and inner(seams[1])
    assert not inner(seams[0]) & inner(seams[1])
    assert corner_owner[0] != corner_owner[1]


def test_fill_explains_when_a_color_cannot_fill_gaps(tmp_path):
    world = World(tmp_path, skip={("3005", 4)})
    with pytest.raises(KitError, match="No 1 x 1 brick"):
        world.kit().fill(rect(0, 0, 3, 1), 0, "Red")


@pytest.mark.parametrize("call", [
    lambda kit: kit.place("3001", 4, float("nan"), 0, 0),
    lambda kit: kit.place("3001", 4, "1", 0, 0),
    lambda kit: kit.place("nope", 4, 0, 0, 0),
    lambda kit: kit.place("3001", 4, 0, 0, 0, rot=90, facing="left"),
    lambda kit: kit.place("3001", 4, 0, 0, 0, facing="up"),
    lambda kit: kit.place("3001", 4, 1e9, 0, 0),
    lambda kit: kit.fill([(0, 0)], 0, 4, kind="glass"),
    lambda kit: kit.fill(rect(0, 0, 300, 300), 0, 4),
    lambda kit: kit.row("3001", 4, 0, 0, 0, 10_000),
    lambda kit: kit.connect(0, 0),
    lambda kit: kit.place_ldu("3001", 4, (0, 0, 0), [[2, 0, 0], [0, 1, 0], [0, 0, 1]]),
    lambda kit: kit.place_ldu("3001", 4, (0, 0, 0), [[-1, 0, 0], [0, 1, 0], [0, 0, 1]]),
])
def test_invalid_kit_calls_are_refused(tmp_path, call):
    with pytest.raises(KitError):
        call(World(tmp_path).kit())


def test_the_placement_limit_stops_runaway_scripts(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit._max = 3
    with pytest.raises(KitError, match="more than 3 parts"):
        kit.row("3005", 4, 0, 0, 0, 5)


def test_row_steps_by_the_part_size_and_part_reports_measurements(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.row("3001", 4, 0, 0, 0, 3, axis="z", rot=90)
    assert [footprint(world, p)[1] for p in kit.build.placements] == [0, 4, 8]
    info = kit.part("3039")
    assert (info.w, info.d, info.h) == (2, 2, 3)


def test_ldraw_output_is_flat_with_steps_modules_and_a_safe_title(tmp_path):
    kit = World(tmp_path).kit()
    kit.module("base")
    kit.place("3020", "Green", 0, 0, 0)
    kit.step()
    kit.module("walls")
    kit.place("3001", "Red", 0, 1, 0)
    text = to_ldraw(kit.build, "Lake\r\n0 FILE evil.ldr")
    lines = text.split("\r\n")
    assert lines[0] == "0 Lake 0 FILE evil.ldr"  # one line: a title cannot inject LDraw commands
    assert "1 2 40 -8 20 1 0 0 0 1 0 0 0 1 3020.dat" in lines
    assert lines.count("0 STEP") == 2
    assert "0 // base" in lines and "0 // walls" in lines


def test_export_keeps_exact_joint_positions_without_declared_joints(tmp_path):
    from fable_agent.kit import yaw_matrix

    kit = World(tmp_path).kit()
    center = (10.125678912345, -230.123456789, 73.456789123)
    rotation = yaw_matrix(17.123456789)
    kit.place_ldu("3001", 4, center, rotation)
    row = next(line for line in to_ldraw(kit.build).splitlines() if line.startswith("1 "))
    checked = kit.build.placements[0]
    assert tuple(map(float, row.split()[2:14])) == (*checked.position, *checked.matrix)


def test_fill_plans_with_the_copies_left_in_the_set(tmp_path):
    from fable_agent.sandbox import build_kit, execute_script

    world = World(tmp_path)
    inventory = "part_id,color_id,max_quantity\n3004,4,2\n3005,4,2\n"
    kit = build_kit({**world.settings(), "inventory_csv": inventory})
    script = '''place("3004", "Red", 0, 0, 0)
assert parts_left("3004", "Red") == 1
assert parts_left("3004", "White") == 0
assert parts_left("3001", "Red") == 0
fill(rect(0, 1, 4, 2), 0, "Red")
assert parts_left("3004", "Red") == 0
assert parts_left("3005", "Red") == 0
'''
    execute_script(script, kit)
    assert [p.part for p in kit.build.placements] == ["3004", "3004", "3005", "3005"]
    with pytest.raises(KitError, match="remaining pieces"):
        kit.fill(rect(0, 2, 1, 3), 0, "Red")


def test_fill_can_use_an_exact_set_without_a_one_stud_brick(tmp_path):
    from fable_agent.sandbox import build_kit

    world = World(tmp_path)
    kit = build_kit({**world.settings(), "inventory_csv": "part_id,color_id,max_quantity\n3004,4,5\n"})
    kit.fill(rect(0, 0, 2, 1), 0, "Red", layers=5)
    assert [p.part for p in kit.build.placements] == ["3004"] * 5
    assert kit.parts_left("3004", "Red") == 0


def test_stack_on_studs_uses_available_colors_and_the_exposed_surface(tmp_path):
    from fable_agent.sandbox import build_kit

    from fable_agent_support import PARTS

    # Include the socket wall beside the first stud. Stand-in bricks are otherwise solid boxes.
    wall = "4 16 -13 20 6 -7 20 6 -7 24 6 -13 24 6\n"
    world = World(tmp_path, extra={"3004": PARTS["3004"] + wall})
    kit = build_kit({**world.settings(), "inventory_csv":
                     "part_id,color_id,max_quantity\n3001,4,1\n3004,4,1\n3004,2,1\n"})
    kit.place("3001", 4, 0, 0, 0)
    assert kit.stack_on_studs("3004", [4, 2], 15, 10) is None
    first = kit.stack_on_studs("3004", [4, 2], 0, 0)
    second = kit.stack_on_studs("3004", [4, 2], 0, 0)
    assert (first, second) == (1, 2)
    assert [p.color for p in kit.build.placements] == [4, 4, 2]
    assert [p.position[1] for p in kit.build.placements] == [-24, -48, -72]
    assert kit.stack_on_studs("3004", None, 0, 0) is None
    assert len(kit.build.placements) == 3


def test_stack_on_studs_leaves_smooth_unsupported_footprints_empty(tmp_path):
    from fable_agent.sandbox import build_kit

    world = World(tmp_path)
    kit = build_kit({**world.settings(), "inventory_csv":
                     "part_id,color_id,max_quantity\n3001,4,1\n3070b,4,2\n3004,4,1\n"})
    kit.place("3001", 4, 0, 0, 0)
    kit.place("3070b", 4, 0, 3, 0)
    kit.place("3070b", 4, 1, 3, 0)
    assert kit.stack_on_studs("3004", 4, 0, 0) is None
    assert kit.parts_left("3004", 4) == 1


def test_stacking_rejects_a_neighboring_side_stud_that_enters_the_plate():
    from fable_agent.ldraw import default_library_dir
    from fable_agent.sandbox import build_kit

    if not (default_library_dir() / "LDConfig.ldr").is_file():
        pytest.skip("requires official LDraw geometry")
    kit = build_kit({"ldraw_dir": str(default_library_dir()), "inventory_csv":
                     "part_id,color_id,max_quantity\n22885,71,1\n3021,0,2\n"})
    kit.place_ldu("22885", 71, (-40, -120, 50))
    kit.place_ldu("3021", 0, (-30, -80, 20))
    assert kit.stack_on_studs("3021", 0, -3, 0) is None
    assert kit.parts_left("3021", 0) == 1
