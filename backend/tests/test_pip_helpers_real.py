"""Every helper style, built with the real parts and judged by the real checks.

The stand-in parts of tests/test_pip_helpers.py prove the constructions; this proves the parts:
that each slope, window, wheel and arch really is the size and has the studs a helper assumes.
It needs an LDraw parts library (``LDRAW_DIR`` or ``~/ldraw``), so it is skipped where none is
installed, as in CI. Run it after changing or adding a helper:

    cd backend && uv run --group dev pytest tests/test_pip_helpers_real.py
"""

import pytest
from pip_agent.checks import world_boxes
from pip_agent.helpers import HELPERS, bind
from pip_agent.helpers import doors, windows
from pip_agent.kit import Kit, KitError
from pip_agent.ldraw import default_library_dir

pytestmark = pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(),
                                reason="needs an LDraw parts library")
FACINGS = ("front", "back", "left", "right")
ROOF_SIZES = ((8, 8), (12, 8), (13, 9), (10, 10), (16, 12), (9, 7), (11, 15))
# Sizes a style is right to refuse, with a message that says what to change.
MAY_REFUSE = ("needs more depth", "can span at most", "cannot bridge", "larger footprint", "length must be from",
              "needs more length")


@pytest.fixture(scope="module")
def bench():
    from pip_agent.app import Workbench
    return Workbench.open({"ldraw_dir": None, "catalog_path": None, "open_palette": False, "max_parts": 6000})


@pytest.fixture(scope="module")
def strict():
    """The same parts held to the publication rules, as the v2 methods check a build."""
    from pip_agent.app import Workbench
    return Workbench.open({"ldraw_dir": None, "catalog_path": None, "open_palette": False, "max_parts": 6000,
                           "assembly_rules": True})


def fresh(bench, ground=True):
    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    if ground:
        kit.fill({(x, z) for x in range(-24, 48) for z in range(-24, 60)}, 0, "Green", kind="plate")
    return kit


@pytest.mark.parametrize("style", ["sprout", "seedling", "bamboo"])
def test_asymmetric_leaf_sits_on_the_requested_stud(strict, style):
    kit = fresh(strict, ground=False)
    kit.place("3001", "Red", 0, 0, 0)
    ids = bind(kit)["plant"](0, 3, 0, style=style)
    leaf = kit.build.placements[ids[-1]]
    assert leaf.part == "32607"
    x, _, z = leaf.position
    assert (x, z) == pytest.approx((10, 10))
    assert strict.checker.check(kit.build).ok


def cases(name: str, style: str):
    if name == "tree":
        return [dict(height=height, width=width, style=style) for width in (4, 6, 8, 10) for height in (18, 40)]
    if name == "roof":
        return [dict(width=wide, depth=deep, style=style, facing=facing) for wide, deep in ROOF_SIZES
                for facing in ("front", "left")]
    if name == "stairs":
        return [dict(width=width, rise=rise, style=style, facing=facing)
                for width, rise, facing in ((1, 3, "front"), (2, 7, "left"), (3, 9, "back"), (4, 9, "front"),
                                            (4, 18, "right"), (6, 18, "front"))]
    if name == "railing":
        return [dict(length=length, style=style, facing=facing) for length in (1, 4, 7, 12, 17)
                for facing in ("front", "left")]
    if name == "wall":
        return [dict(length=length, height=height, style=style, facing=facing, openings=openings)
                for length, height, openings in ((8, 12, ()), (12, 18, [(2, 3, 2, 6), (6, 0, 4, 18)]),
                                                 (16, 21, [(1, 3, 4, 9), (8, 3, 2, 8), (12, 6, 4, 5)]),
                                                 (5, 9, [(0, 0, 4, 6)]), (14, 24, [(4, 3, 6, 18)]))
                for facing in ("front", "right")]
    if name == "deck":
        return [dict(width=wide, depth=deep, height=height, style=style, railing=railing, steps=steps)
                for wide, deep in ((8, 6), (12, 5), (16, 9), (7, 7))
                for height in (2, 5, 6, 8)
                for railing, steps in ((("front", "left", "right"), "front"), ((), None),
                                       (("front", "back", "left", "right"), "left"))]
    if name in ("plant", "lamp"):
        return [dict(style=style), dict(style=style, color="Blue")]
    if name in ("chimney", "column"):
        return [dict(height=height, style=style) for height in (3, 9, 18, 40)]
    if name == "arch":
        return [dict(style=style, height=height, facing=facing) for height in (0, 9) for facing in FACINGS]
    if name == "wheels":
        return [dict(style=style, width=width, facing=facing) for width in (4, 6, 8) for facing in FACINGS]
    if name == "chassis":
        return [dict(style=style, facing=facing, length=length) for facing in FACINGS
                for length in (None, 7, 11, 16, 23, 30)]
    return [dict(style=style, facing=facing) for facing in FACINGS]


def ring_of_wall(kit, wide, deep):
    cells = {(x, z) for x in range(wide) for z in range(deep)} - {(x, z) for x in range(1, wide - 1)
                                                                 for z in range(1, deep - 1)}
    kit.fill(cells, 1, "White", layers=2)
    return 7


def body_on(bench, kit, ids):
    """Plates on the studs of whatever carries the wheels, as a vehicle's body would sit."""
    cells, level = set(), 0
    for index in ids:
        placement = kit.build.placements[index]
        if placement.allow_overlap:
            continue
        m, t = placement.matrix, placement.position
        for sx, sy, sz, *_ in bench.shapes.get(placement.part).studs:
            cells.add((int((m[0] * sx + m[1] * sy + m[2] * sz + t[0]) // 20),
                       int((m[6] * sx + m[7] * sy + m[8] * sz + t[2]) // 20)))
            level = round(-(m[3] * sx + m[4] * sy + m[5] * sz + t[1]) / 8)
    xs, zs = [x for x, _ in cells], [z for _, z in cells]
    kit.fill({(x, z) for x in range(min(xs), max(xs) + 1) for z in range(min(zs), max(zs) + 1)}, level, "Red",
             kind="plate", layers=2)


@pytest.mark.parametrize(("name", "style"), [(name, style) for name, helper in HELPERS.items()
                                             for style in helper.styles])
def test_every_style_builds_clean_with_real_parts(bench, strict, name, style):
    built = 0
    for arguments in cases(name, style):
        kit = fresh(bench, ground=name not in ("wheels", "chassis"))
        call = bind(kit)[name]
        try:
            if name == "roof":
                wide, deep = arguments.pop("width"), arguments.pop("depth")
                placed = call(0, ring_of_wall(kit, wide, deep), 0, wide, deep, **arguments)
            elif name == "deck":
                placed = call(4, 1, 4, arguments.pop("width"), arguments.pop("depth"), **arguments)
            elif name == "wheels":
                placed = call(0, 0, 0, **arguments)
                body_on(bench, kit, placed)
            elif name == "chassis":
                placed = call(4, 0, 4, **arguments)
                body_on(bench, kit, placed)
            else:
                placed = call(4, 1, 4, **arguments)
        except KitError as error:
            assert any(reason in str(error) for reason in MAY_REFUSE), (arguments, str(error))
            continue
        report = bench.checker.check(kit.build)
        assert report.ok, (arguments, [issue.message for issue in report.errors][:2])
        # No solid plastic in the same place and no joint without evidence. (The test's ground is
        # loose plates, so the one-model rule is tried on a bonded ground in the test below.)
        refused = [issue.message for issue in strict.checker.check(kit.build).errors
                   if issue.kind in ("material", "joint")]
        assert not refused, (arguments, refused[:2])
        assert placed and all(bench.palette.allows(kit.build.placements[i].part, kit.build.placements[i].color)
                              for i in placed)
        built += 1
    assert built, f"{name} {style} refused every size it was asked for"


@pytest.mark.parametrize("name", sorted(HELPERS))
def test_every_helper_can_be_built_in_small_connected_steps(strict, name):
    """On a bonded ground each helper's first buildable case passes the publication rules and gets its instructions."""
    for style in HELPERS[name].styles[:3]:
        for arguments in cases(name, style)[:2]:
            kit = Kit(strict.library, strict.shapes, strict.palette, strict.finder)
            wheeled = name in ("wheels", "chassis")  # a vehicle stands on its own tyres, with a body on top
            if not wheeled:
                kit.fill({(x, z) for x in range(-12, 44) for z in range(-12, 44)}, 0, "Green", kind="plate", layers=2)
            call = bind(kit)[name]
            try:
                if name == "roof":
                    wide, deep = arguments.pop("width"), arguments.pop("depth")
                    walls = {(x, z) for x in range(wide) for z in range(deep)} - {
                        (x, z) for x in range(1, wide - 1) for z in range(1, deep - 1)}
                    kit.fill(walls, 2, "White", layers=2)
                    call(0, 8, 0, wide, deep, **arguments)
                elif name == "deck":
                    call(4, 2, 4, arguments.pop("width"), arguments.pop("depth"), **arguments)
                elif wheeled:
                    body_on(strict, kit, call(4, 0, 4, **arguments))
                else:
                    call(4, 2, 4, **arguments)
            except KitError as error:
                assert any(reason in str(error) for reason in MAY_REFUSE), (arguments, str(error))
                continue
            report = strict.checker.check(kit.build)
            assert report.ok, (style, arguments, [issue.message for issue in report.errors][:2])
            steps = report.plan.steps
            assert report.plan.step_count > 1 and max(steps.count(step) for step in set(steps)) <= 5


@pytest.mark.parametrize("style", sorted(windows.STYLES))
def test_each_window_fills_the_opening_its_style_states(bench, style):
    wide, tall, deep = windows.size(style)
    kit = fresh(bench)
    call = bind(kit)
    if deep == 1:
        call["wall"](0, 1, 0, wide + 2, tall + 6, color="Tan", openings=[(1, 3, wide, tall)])
    placed = call["window"](1, 4 if deep == 1 else 1, 0, style=style)  # a deep window stands on the ground here
    report = bench.checker.check(kit.build)
    assert report.ok, [issue.message for issue in report.errors][:2]
    boxes = [box for index in placed if not kit.build.placements[index].allow_overlap
             for box in world_boxes(bench.shapes.get(kit.build.placements[index].part), kit.build.placements[index])]
    assert round(max(b[3] for b in boxes) / 20 - min(b[0] for b in boxes) / 20) == wide
    assert round((max(-b[1] for b in boxes) - min(-b[4] for b in boxes)) / 8) == tall


@pytest.mark.parametrize("style", sorted(name for name, look in doors.STYLES.items() if look.kind != "part"
                                         and look.kind != "pair"))
def test_each_door_fills_the_opening_its_style_states(bench, style):
    look = doors.STYLES[style]
    kit = fresh(bench)
    call = bind(kit)
    call["wall"](0, 1, 0, look.wide + 2, look.tall + 3, color="Tan", openings=[(1, 0, look.wide, look.tall)])
    call["door"](1, 1, 0, style=style)
    report = bench.checker.check(kit.build)
    assert report.ok, [issue.message for issue in report.errors][:2]


def extent(bench, kit, ids):
    boxes = [box for index in ids for box in world_boxes(bench.shapes.get(kit.build.placements[index].part),
                                                         kit.build.placements[index])]
    return [min(box[axis] for box in boxes) for axis in range(3)], [max(box[axis + 3] for box in boxes) for axis in range(3)]


@pytest.mark.parametrize("style", sorted(HELPERS["wheels"].styles))
@pytest.mark.parametrize("width", [4, 6])
def test_wheels_sit_evenly_either_side_of_the_body_and_reach_the_ground_their_note_states(bench, style, width):
    from pip_agent.helpers.cars import STYLES
    look = STYLES[style]
    kit = fresh(bench, ground=False)
    placed = bind(kit)["wheels"](0, look.drop, 0, style=style, width=width)
    wheels = [index for index in placed if kit.build.placements[index].allow_overlap]
    low, high = extent(bench, kit, wheels)
    body = {"holder": 4, "caster": 2}.get(look.mount, width)  # studs across the body the axle sits under
    assert abs((low[0] + high[0]) / 40 - body / 2) < 0.3, "the two wheels are not centered on the body"
    assert abs(-high[1] / 8) < 0.6, "the tyres do not stand on the ground the note promises"
    carriers = [index for index in placed if not kit.build.placements[index].allow_overlap]
    for index in carriers:  # every stud of a carrier is on the grid, so a body can sit on it
        placement = kit.build.placements[index]
        m, t = placement.matrix, placement.position
        for sx, sy, sz, *_ in bench.shapes.get(placement.part).studs:
            wx, wz = m[0] * sx + m[1] * sy + m[2] * sz + t[0], m[6] * sx + m[7] * sy + m[8] * sz + t[2]
            assert (wx - 10) % 20 == 0 and (wz - 10) % 20 == 0, (placement.part, wx, wz)


@pytest.mark.parametrize("style", sorted(HELPERS["chassis"].styles))
def test_a_chassis_floor_is_at_its_deck_and_it_stands_on_a_baseplate(bench, style):
    from pip_agent.helpers.vehicles import STYLES, deck
    look = STYLES[style]
    kit = fresh(bench)
    placed = bind(kit)["chassis"](4, 1, 4, style=style, facing="left")
    kit.fill({(x, z) for x in range(4, 4 + look.length) for z in range(4, 4 + look.wide)}, 1 + deck(style), "Red")
    report = bench.checker.check(kit.build)
    assert report.ok, [issue.message for issue in report.errors][:2]
    floor = [index for index in placed if not kit.build.placements[index].allow_overlap]
    low, high = extent(bench, kit, floor)
    assert round(-low[1] / 8, 2) == 1 + deck(style)  # the top of the floor, where the body starts
    wheels = [index for index in placed if kit.build.placements[index].allow_overlap
              and kit.build.placements[index].part not in ("3022",)]
    assert abs(-extent(bench, kit, wheels)[1][1] / 8 - 1) < 0.6  # tyres on the baseplate's top


@pytest.mark.parametrize("facing", FACINGS)
def test_truck_tyres_clear_the_deck_and_still_fit_the_axle(strict, facing):
    from pip_agent.vehicle import WheelReview
    kit = fresh(strict, ground=False)
    bind(kit)["chassis"](0, 0, 0, style="truck", facing=facing)
    parts = kit.build.placements
    measured = strict.checker._assembly.measure(parts)
    for a, b, note in kit.build.links:
        if note in ("wheel on its axle", "tyre on its rim"):
            assert tuple(sorted((a, b))) in measured.fits
    findings = WheelReview(strict.library).review(parts, {}, measured.fits, str, "road")
    assert not any(item.code == "vehicle.wheel_space" for item in findings)
    assert strict.checker.check(kit.build).ok


@pytest.mark.parametrize("facing", FACINGS)
def test_truck_instructions_install_both_axle_bricks_before_the_wheels(strict, facing):
    kit = fresh(strict, ground=False)
    bind(kit)["chassis"](0, 0, 0, style="truck", facing=facing)
    report = strict.checker.check(kit.build)
    assert report.ok
    steps = dict(zip(report.plan.order, report.plan.steps))
    placements = kit.build.placements
    axles = [i for i, p in enumerate(placements) if p.part == "60485"]
    assert len(axles) == 2
    for axle in axles:
        attached = [b if a == axle else a for a, b, _ in kit.build.links if axle in (a, b)]
        carriers = [steps[i] for i in attached if placements[i].part == "32064a"]
        wheels = [steps[i] for i in attached if placements[i].part == "56904"]
        assert len(carriers) == len(wheels) == 2
        assert max(carriers) < min(wheels)


@pytest.mark.parametrize("side", [-1, 1])
def test_pinned_hanger_recipe_measures_every_seat(strict, side):
    from dataclasses import replace
    from pathlib import Path
    from pip_agent import lean

    recipe = (Path(lean.__file__).parent / "recipes/pinned_hanger.py").read_text()
    # A 12-stud horizontal main axle above a 1x2 studded deck plate.
    script = recipe + f"""
c = place_ldu('3708', 0, ({50*side},-192,0), (0,1,0,0,0,1,1,0,0))
d = place_ldu('3023b', 4, ({60*side},0,0))
ids = pinned_hanger(c, d, ({50*side},-192,0), (0,1), 12, ({60*side},0,0))
assert len(ids) == 10
assert pinned_hanger(c, d, ({50*side},-192,0), (0,1), 12, ({60*side},0,1000)) == []
"""
    result = strict.runner.run(script)
    assert result.build is not None, result.error
    assert len(result.build.placements) == 10
    assert len(result.build.required_joints) == 9
    report = strict.checker.check(result.build)
    assert report.ok, report.errors
    assert report.plan and "9 of 9 required joints have measured seats." in report.notes

    # Drop the main cable out of its cross block while the hanger still stands on the deck.
    cable = result.build.placements[0]
    x, y, z = cable.position
    result.build.placements[0] = replace(cable, position=(x, y - 40, z))
    broken = strict.checker.check(result.build)
    assert not broken.ok
    assert [issue.placements for issue in broken.errors if issue.kind == "joint"] == [(0, 2)]


@pytest.mark.parametrize("side,slope", [(-1, -0.14), (1, -0.14), (-1, 0.14), (1, 0.14)])
def test_cable_splice_recipe_seats_both_axles(strict, side, slope):
    from pip_agent.recipes import recipe_code

    script = recipe_code("cable splice recipe") + f"""
x = {50*side}
v = {slope}
w = math.sqrt(1-v*v)
a = place_ldu('3737', 4, (x,0,0), (0,1,0,0,0,1,1,0,0))
center = (x,160*v,100+160*w)
b = place_ldu('50451', 4, center, (0,1,0,v,0,w,w,0,-v))
first = (a,(x,0,0),(0,1),10)
second = (b,center,(v,w),16)
assert cable_splice(first,(b,(x,center[1],center[2]+60),(v,w),16),{side}) == []
ids = cable_splice(first,second,{side})
assert len(ids) == 7
"""
    result = strict.runner.run(script)
    assert result.build is not None, result.error
    assert len(result.build.placements) == 7
    assert len(result.build.required_joints) == 6
    report = strict.checker.check(result.build)
    assert report.ok, report.errors
    assert "6 of 6 required joints have measured seats." in report.notes


@pytest.mark.parametrize("facing", FACINGS)
@pytest.mark.parametrize("style", HELPERS["vehicle_fitting"].styles)
def test_vehicle_fitting_occupies_the_advertised_space(strict, style, facing):
    from pip_agent.helpers.fittings import STYLES

    kit = fresh(strict, ground=False)
    kit.place("3031", "Black", 4, 1, 6)
    ids = bind(kit)["vehicle_fitting"](4, 2, 6, style=style, facing=facing)
    report = strict.checker.check(kit.build)
    assert report.ok, report.errors
    low, high = extent(strict, kit, ids)
    look = STYLES[style]
    w, d = (look.depth, look.width) if facing in ("left", "right") else (look.width, look.depth)
    # Rounded parts and handles have a small inset within their occupied stud cells.
    assert [low[0], low[2], high[0], high[2]] == pytest.approx([80, 120, 80 + 20 * w, 120 + 20 * d], abs=3)
    assert high[1] == pytest.approx(-16, abs=1)
    assert -low[1] / 8 == pytest.approx(2 + look.height, abs=0.55)


@pytest.mark.parametrize("molded", [True, False])
def test_wheel_arch_recipe_seats_both_sides_and_keeps_the_tires_clear(molded):
    from pip_agent.app import Workbench
    from pip_agent.recipes import recipe_code

    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road"))
    script = recipe_code("wheel arch recipe") + f"""
carrier = place_ldu('18975', 72, (0,-16,0))
for side in (-1, 1):
    turn = (0,0,-side,0,1,0,side,0,0)
    pin = place_ldu('3749', 19, (40*side,-6,0), (side,0,0,0,1,0,0,0,side))
    rim = place_ldu('18976', 0, (50*side,-6,0), turn)
    tire = place_ldu('18977', 0, (56*side,-6,0), turn)
    require_joints(carrier, pin, rim, tire)
    wheel_arch(carrier, (0,-6,0), side, molded={molded})
"""
    result = bench.runner.run(script)
    assert result.build is not None, result.error
    parts = [p.part for p in result.build.placements]
    assert parts.count("18974") == (2 if molded else 0)
    assert parts.count("3020") == (0 if molded else 2)
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    assert not report.warnings and not report.clearance_unresolved
    assert report.plan


def test_molded_skull_recipe_measures_the_mount_and_uses_supplier_geometry():
    from pip_agent.app import Workbench
    from pip_agent.recipes import recipe_search, recipe_code

    names, _, _ = recipe_search("Add a skull piece to the front", "0 Hot rod", "")
    assert "molded skull recipe" in names
    workbench = Workbench.open(dict(assembly_rules=True, pip_recovery=True))
    script = recipe_code("molded skull recipe") + """
support = place_ldu('15573', 1, (60,-112,50))
mount_skull(support, (60,-112,50))
"""
    result = workbench.runner.run(script)
    assert result.build is not None, result.error
    assert result.build.placements[-1].part == "gds-90596"
    assert result.build.required_joints == {(0, 1), (1, 2)}
    report = workbench.checker.check(result.build)
    assert report.ok, report.errors


def test_pinned_roof_braces_measure_both_ends_and_share_one_elbow_pin():
    from pip_agent.app import Workbench
    from pip_agent.recipes import PINNED_PYLON, recipe_code

    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, max_parts=29))
    model = bench.runner.run(recipe_code(PINNED_PYLON) + "\npinned_pylon()").build
    report = bench.checker.check(model)
    assert report.ok and report.plan and len(model.placements) == 29
    assert len(model.required_joints) == 13
    pairs = bench.checker.measured_joint_pairs(model.placements)
    assert model.required_joints <= pairs
    elbow, = [i for i, part in enumerate(model.placements) if part.part == "6558"]
    assert {model.placements[a+b-elbow].part for a, b in pairs if elbow in (a, b)} == {"32278", "32525", "3702"}
