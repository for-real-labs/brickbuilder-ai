"""The publication rules of the v2 methods: solid plastic, declared joints and the building order."""

import random

import pytest
from pip_agent.joints import JointReview
from pip_agent.kit import BUILD_TOGETHER, to_ldraw
from pip_agent.ldraw import default_library_dir
from pathlib import Path

import numpy as np
from pip_agent import solids
from pip_agent.kit import Build, Placement
from pip_agent.material import MAX_REPORTED_PAIRS, MaterialReview
from pip_agent.sequence import MAX_PARTS_PER_STEP, NoSequence, SequencePlanner

from pip_agent_support import TECHNIC_PARTS, World

QUARTER = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)  # turns a part's x axis onto z


def kinds(issues):
    return [issue.kind for issue in issues]


def base(kit, width=8, depth=2):  # two studs deep: the stand-in plates bond along x only
    kit.fill([(x, z) for x in range(width) for z in range(depth)], 0, "Green", kind="plate", layers=2)


# ----- the rules are the Fable agents' own -----------------------------------

IDENTITY = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
QUARTER_Y = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
PLAIN = {"3022": {"x_studs": 2, "z_studs": 2, "height": 8}, "3021": {"x_studs": 3, "z_studs": 2, "height": 8},
         "3001": {"x_studs": 4, "z_studs": 2, "height": 24}}


def test_nothing_in_the_agent_is_loaded_from_another_service():
    """Pip has its own copy of everything it uses. Its code may credit where a copy came from, in
    comments and notices, but never imports, reads or calls the Nova service or its toolkit."""
    import pip_agent
    root = Path(pip_agent.__file__).parent
    foreign = ("nova-service", "nova_service", "ldraw_tools", "ldraw-nova", "setup_nova", "NOVA_SERVICE")
    checked = 0
    for source in root.rglob("*"):
        if source.suffix not in (".py", ".json", ".jsonl", ".toml", ".cfg", ".sh") or "__pycache__" in source.parts:
            continue
        checked += 1
        for number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
            if source.suffix == ".py" and line.lstrip().startswith("#"):
                continue  # a credit line: where the file or the example came from
            assert not any(name in line for name in foreign), f"{source.relative_to(root)}:{number}"
    assert checked > 50
    assert MAX_PARTS_PER_STEP == 5 and solids.EXPOSED_PARTS == {"4079", "3960", "4740"}


def test_pip_uses_native_geometry_without_the_external_toolkit():
    root = Path(__file__).resolve().parents[1]
    for folder in ("toolkit", "guides", "data/shadow"):
        assert not (root / "pip_agent" / folder).exists()
    for manifest in ("pyproject.toml", "requirements.txt", "uv.lock"):
        assert "pyldraw3" not in (root / manifest).read_text()
    assert (root.parent / "LICENSE").read_text().startswith("MIT License")


def hit(*placed) -> bool:
    groups = [solids.placed_solids(Placement(part, 0, position, matrix), PLAIN) for part, position, matrix in placed]
    return any(solids.intersects(a, b) for a in groups[0] for b in groups[1])


def test_measured_parts_collide_where_their_plastic_is_and_not_where_it_is_hollow():
    # Two curved corner tiles at the same height, one stud apart, then with clearance.
    assert hit(("27925", (-30, -96, 30), QUARTER_Y), ("27925", (-10, -96, 30), QUARTER_Y))
    assert not hit(("27925", (-30, -96, 30), QUARTER_Y), ("27925", (10, -96, 30), QUARTER_Y))
    # The lower side studs of a bracket brick run into a plate, at any rotation of the pair.
    assert hit(("22885", (-40, -120, 50), IDENTITY), ("3021", (-30, -88, 20), IDENTITY))
    assert not hit(("22885", (-40, -120, 50), IDENTITY), ("3021", (-30, -88, 10), IDENTITY))
    turn = np.array(QUARTER_Y).reshape(3, 3)
    assert hit(("22885", tuple(turn @ np.array([-40, -120, 50])), QUARTER_Y),
               ("3021", tuple(turn @ np.array([-30, -88, 20])), QUARTER_Y))
    # A stud's bore stays empty, and stacked bricks only touch.
    bore = solids.box((-11, 9, -13), (-9, 11, -11))
    assert not any(solids.intersects(solid, bore) for solid in solids.local_solids("22885", PLAIN))
    assert not hit(("3001", (0, 0, 0), IDENTITY), ("3001", (0, -24, 0), IDENTITY))
    assert solids.local_solids("3039", PLAIN) == [] and len(solids.local_solids("4079", PLAIN)) == 13


def test_touching_is_allowed_and_a_scaled_placement_is_refused():
    unit = solids.box((0, 0, 0), (1, 1, 1))
    assert not solids.intersects(unit, solids.box((1, 0, 0), (2, 1, 1)))
    assert solids.intersects(unit, solids.box((.5, 0, 0), (2, 1, 1)))
    rounded = (.469472, 0, -.882948, 0, 1, 0, .882948, 0, .469472)  # six decimals, as a script writes it
    assert solids.placed_solids(Placement("3022", 0, (0, 0, 0), rounded), PLAIN)
    for matrix in ((1.00001, 0, 0, 0, 1.00001, 0, 0, 0, 1.00001), (1, .00001, 0, 0, 1, 0, 0, 0, 1)):
        with pytest.raises(ValueError, match="unscaled"):
            solids.placed_solids(Placement("3022", 0, (0, 0, 0), matrix), PLAIN)


def test_a_surface_that_passes_through_a_solid_is_found():
    wall = solids.box((0, 0, 0), (10, 10, 10))
    through = np.array([[[5, 5, -5], [5, 5, 15], [5, 15, 5]]], dtype=float)
    beside = through + np.array([20, 0, 0])
    assert solids.faces_enter(through, wall) and not solids.faces_enter(beside, wall)
    assert not solids.faces_enter(np.empty((0, 3, 3)), wall)


# ----- solid plastic --------------------------------------------------------


def test_an_overlap_declared_intended_is_still_an_error_when_solid_plastic_meets(tmp_path):
    for assembly, expected in ((False, []), (True, ["material"])):
        world = World(tmp_path / str(assembly), assembly=assembly)
        kit = world.kit()
        base(kit)
        kit.place("3001", "Red", 0, 2, 0)
        kit.place("3001", "White", 1, 2, 0, allow_overlap=True)  # the same row, one stud along
        report = world.checker.check(kit.build)
        assert kinds(report.errors) == expected
    assert "allow_overlap does not cover this" in report.errors[0].message
    assert "3001 Red at x=0 y=2 z=0" in report.errors[0].message and report.plan is None


def test_duplicate_unprofiled_parts_are_rejected_even_across_colors_and_modules(tmp_path):
    from pip_agent.kit import yaw_matrix
    world = World(tmp_path, assembly=True)
    turn = yaw_matrix(17)
    first = Placement("3039", 0, (0, 0, 0), turn, "left", allow_overlap=True)
    same = Placement("3039", 4, (0, 0.0000001, 0), turn, "right", allow_overlap=True)
    report = world.checker.check(Build([first, same]))
    assert report.plan is None
    assert [issue.placements for issue in report.errors if issue.kind == "duplicate"] == [(0, 1)]


def test_a_part_turned_off_the_grid_is_checked_for_solid_plastic(tmp_path):
    world = World(tmp_path, assembly=True)
    kit = world.kit()
    base(kit)
    kit.place("3001", "Red", 0, 2, 0)
    kit.place("3020", "White", 1, 2, 0, rot=30)  # the ordinary overlap check skips free rotations
    report = world.checker.check(kit.build)
    assert "material" in kinds(report.errors)
    assert any("free rotation" in note for note in report.notes)


def test_parts_that_stack_or_sit_side_by_side_are_not_collisions(tmp_path):
    world = World(tmp_path, assembly=True)
    kit = world.kit()
    base(kit)
    for x in (0, 4):
        kit.place("3001", "Red", x, 2, 0)
    kit.place("3001", "White", 2, 5, 0)  # bridges the two
    kit.place("3070b", "Black", 2, 8, 0)
    report = world.checker.check(kit.build)
    assert report.ok and not report.warnings


def test_only_plain_boxes_are_given_solid_walls_and_a_tile_keeps_its_groove(tmp_path):
    world = World(tmp_path)
    profiles = MaterialReview(world.library, world.shapes)._profiles
    assert profiles.get("3001") == {"x_studs": 4, "z_studs": 2, "height": 24}
    assert profiles.get("3020") == {"x_studs": 4, "z_studs": 2, "height": 8}
    assert profiles.get("3070b")["height"] == 6  # walls stop above the groove cut under a tile
    assert profiles.get("3039") is None and profiles.get("3659") is None and profiles.get("missing") is None


def test_the_review_finds_exactly_the_pairs_a_test_of_every_pair_finds(tmp_path):
    world = World(tmp_path)
    review = MaterialReview(world.library, world.shapes)
    chooser = random.Random(7)
    for _ in range(6):
        kit = world.kit()
        for _ in range(24):
            kit.place(chooser.choice(["3001", "3020", "3004", "3022"]), "Red", chooser.randrange(12),
                      chooser.randrange(8), chooser.randrange(12), rot=chooser.choice([0, 90, 30]), allow_overlap=True)
        placements = kit.build.placements
        placed = [solids.placed_solids(placement, review._profiles) for placement in placements]
        expected = {(i, j) for i in range(len(placed)) for j in range(i + 1, len(placed))
                    if any(solids.intersects(a, b) for a in placed[i] for b in placed[j])}
        found = {tuple(sorted(pair)) for pair in review.collisions(placements)}
        assert expected and (found == expected if len(expected) < MAX_REPORTED_PAIRS
                             else found <= expected and len(found) == MAX_REPORTED_PAIRS)


# ----- joints that are measured ---------------------------------------------

UPRIGHT = (0.0, -1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)  # turns a part's x axis to point up


def test_the_library_gives_each_part_its_pegs_and_holes(tmp_path):
    world = World(tmp_path, extra={**TECHNIC_PARTS, "odd": (
        "0 Odd\n"
        "1 16 0 0 0 3 0 0 0 5 0 0 0 9 4-4cyli.dat\n"       # an oval: not a round fit
        "1 16 0 0 0 4 0 0 0 5 0 0 0 4 1-8cyli.dat\n"       # an eighth of a turn: a fillet, not a peg
        "0 BFC INVERTNEXT\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 peghole.dat\n")})  # a hole turned inside out again
    library = world.library
    bar, = library.cylinders("30374")
    assert (bar.inside, bar.base, bar.axis, bar.length, bar.radius) == (False, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 80.0, 4.0)
    clip, = library.cylinders("4085c")
    assert clip.inside and (clip.radius, clip.length, clip.axis) == (4.0, 8.0, (0.0, 1.0, 0.0))
    hole, = library.cylinders("3700")
    assert hole.inside and (hole.radius, hole.length, hole.base, hole.axis) == (6.0, 20.0, (0.0, 10.0, 10.0),
                                                                                (0.0, 0.0, -1.0))
    pin, = library.cylinders("3673")
    assert not pin.inside and (pin.radius, pin.length, pin.axis) == (6.0, 20.0, (1.0, 0.0, 0.0))
    turned, = library.cylinders("odd")
    assert not turned.inside and library.cylinders("3001") == ()


def fitted(tmp_path, turn, position):
    """A clip plate on the base and a bar placed by its LDraw origin; the pairs the finder joins."""
    from pip_agent.fits import FitFinder
    world = World(tmp_path, extra=TECHNIC_PARTS)
    kit = world.kit()
    clip = kit.place("4085c", "Red", 0, 0, 0)
    x, y, z = kit.build.placements[clip].position
    bar = kit.place_ldu("30374", "Black", (x + position[0], y + position[1], z + position[2]), turn,
                        allow_overlap=True)
    return FitFinder(world.library).find(kit.build.placements), (clip, bar)


def test_a_bar_is_joined_to_a_clip_only_where_it_really_sits_in_it(tmp_path):
    # The clip's grip is 14 units in front of its plate, upright, from the plate's top down 8.
    # LDraw's y points down, so a bar that starts 40 above the plate's top runs down through the grip.
    found, pair = fitted(tmp_path / "in", UPRIGHT, (0, -40, -14))
    assert found == {pair}
    assert fitted(tmp_path / "beside", UPRIGHT, (3, -40, -14))[0] == set()       # off the grip's line
    assert fitted(tmp_path / "across", IDENTITY, (-40, 4, -14))[0] == set()      # lying across it
    assert fitted(tmp_path / "below", UPRIGHT, (0, 20, -14))[0] == set()         # on the line, but past it


def test_a_peg_fits_only_a_hole_of_its_own_size_and_never_another_peg(tmp_path):
    from pip_agent.fits import FitFinder
    world = World(tmp_path, extra=TECHNIC_PARTS)
    kit = world.kit()
    brick = kit.place("3700", "Red", 0, 0, 0)
    x, y, z = kit.build.placements[brick].position
    thin = kit.place_ldu("30374", "Black", (x, y + 10, z + 20), (0, 0, 1, 0, 1, 0, -1, 0, 0), allow_overlap=True)
    pin = kit.place_ldu("3673", "Black", (x, y + 10, z + 10), (0, 0, 1, 0, 1, 0, -1, 0, 0), allow_overlap=True)
    twin = kit.place_ldu("3673", "Black", (x, y + 10, z + 10), (0, 0, 1, 0, 1, 0, -1, 0, 0), allow_overlap=True)
    found = FitFinder(world.library).find(kit.build.placements)
    assert found == {(brick, pin), (brick, twin)} and thin not in {index for pair in found for index in pair}


def test_a_part_held_by_a_pin_needs_no_declared_joint_and_its_overlap_is_expected(tmp_path):
    def build(world):
        kit = world.kit()
        base(kit)
        brick = kit.place("3700", "Red", 0, 2, 0)
        x, y, z = kit.build.placements[brick].position
        kit.place_ldu("3673", "Black", (x, y + 10, z + 10), QUARTER)  # no allow_overlap, no connect()
        return kit.build

    held = World(tmp_path / "v2", extra=TECHNIC_PARTS, assembly=True)
    report = held.checker.check(build(held))
    assert report.ok and report.plan is not None
    assert any("1 joints were measured" in note for note in report.notes)
    assert any("1 overlapping pairs are parts seated in or beside a measured joint" in note for note in report.notes)
    # The first-version methods measure nothing: the same pin is an overlap there, as before.
    plain = World(tmp_path / "v1", extra=TECHNIC_PARTS)
    assert "overlap" in kinds(plain.checker.check(build(plain)).errors)


def test_a_tyre_on_its_rim_and_a_wheel_on_its_pin_are_measured_by_how_they_sit(tmp_path):
    from pip_agent.fits import FitFinder
    from pip_agent_support import HELPER_PARTS
    world = World(tmp_path, extra={**HELPER_PARTS, **TECHNIC_PARTS})
    finder = FitFinder(world.library)
    side = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)  # the wheel's z axis, which it turns on, along model x
    rim = Placement("4624", 0, (40.0, -20.0, 0.0), side)
    tyre = Placement("87414", 0, (40.0, -20.0, 0.0), side)
    pin = Placement("3673", 0, (20.0, -20.0, 0.0), IDENTITY)        # its peg runs along x, through the rim's middle
    assert finder.find([rim, tyre, pin]) == {(0, 1), (0, 2)}        # tyre on rim, rim on pin; not tyre on pin
    off = Placement("87414", 0, (40.0, -20.0, 30.0), side)          # a tyre lying beside the wheel
    flat = Placement("87414", 0, (40.0, -20.0, 0.0), IDENTITY)      # around the same point, turned the wrong way
    low = Placement("3673", 0, (20.0, -10.0, 0.0), IDENTITY)        # a pin under the wheel's middle, not through it
    assert finder.find([rim, off]) == set() and finder.find([rim, flat]) == set() and finder.find([rim, low]) == set()
    assert finder.find([tyre, pin]) == set()                        # a tyre needs a rim


def test_parts_seated_on_the_same_part_may_share_coarse_space_but_are_not_joined_by_it(tmp_path):
    from pip_agent.fits import around_a_fit
    # A tyre and a pin holder are both fitted to the rim (1); a far part (9) is fitted to nothing shared.
    assert around_a_fit({(0, 1), (1, 2), (8, 9)}) == {(0, 1), (1, 2), (0, 2), (8, 9)}
    assert around_a_fit(set()) == set()

    from pip_agent_support import HELPER_PARTS
    world = World(tmp_path, extra={**HELPER_PARTS, **TECHNIC_PARTS}, assembly=True)
    side = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
    kit = world.kit()
    kit.fill([(x, z) for x in range(-2, 6) for z in range(-1, 1)], 0, "Green", kind="plate", layers=2)
    kit.place("3004", "Red", 0, 2, -1)          # a brick under it, so the tyre clears the ground
    brick = kit.place("3700", "Red", 0, 5, -1)  # its hole points along z
    x, y, z = kit.build.placements[brick].position
    pin = kit.place_ldu("3673", "Black", (x, y + 10, z + 10), QUARTER)          # in the hole, sticking out the front
    rim = kit.place_ldu("4624", "White", (x, y + 10, z + 22), IDENTITY)         # on the pin's line: turns on z
    tyre = kit.place_ldu("87414", "Black", (x, y + 10, z + 22), IDENTITY)
    report = world.checker.check(kit.build)
    assert report.ok, [issue.message for issue in report.errors]
    assert any("joints were measured" in note for note in report.notes)
    order = report.plan.order
    assert order.index(brick) < order.index(pin) < order.index(rim) < order.index(tyre)  # each on what holds it


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_every_wheel_the_helper_mounts_is_measured_on_the_real_parts():
    from pip_agent.app import Workbench
    from pip_agent.assembly import AssemblyReview
    from pip_agent.connectors import ConnectorReview
    from pip_agent.helpers import HELPERS, bind
    from pip_agent.kit import Kit, KitError
    bench = Workbench.open({"ldraw_dir": None, "catalog_path": None, "open_palette": False, "max_parts": 500})
    review = AssemblyReview(bench.library, bench.shapes,
                            ConnectorReview())
    for style in HELPERS["wheels"].styles:
        for width in (4, 6, 12):
            kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
            try:
                bind(kit)["wheels"](0, 8, 0, style=style, width=width)
            except KitError:
                continue
            placed = kit.build.placements
            declared = {(min(a, b), max(a, b)) for a, b, _ in kit.build.links}
            measured = review.measure(placed)
            unmeasured = {(placed[a].part, placed[b].part) for a, b in declared - measured.fits}
            assert not unmeasured, (style, width, unmeasured)
            # Nothing the helper mounts is called a misfit by the connector data.
            assert not measured.refuted and not measured.connectors.unseated(), (style, width)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_real_pins_bars_clips_and_hinges_are_measured():
    from pip_agent.fits import FitFinder
    from pip_agent.ldraw import LDrawLibrary
    library = LDrawLibrary()
    shown = lambda part: {("hole" if c.inside else "peg", round(c.radius, 1)) for c in library.cylinders(part)}  # noqa: E731
    assert ("peg", 4.0) in shown("30374") and ("hole", 4.0) in shown("4085c")       # a bar and a clip
    assert ("hole", 6.0) in shown("3700") and ("peg", 6.0) in shown("3673")         # a Technic hole and pin
    assert ("hole", 4.0) in shown("2429") and ("peg", 3.9) in shown("2430")         # a hinge base and its top
    finder = FitFinder(library)
    hinge = [Placement("2429", 0, (0.0, 0.0, 0.0), IDENTITY), Placement("2430", 0, (0.0, 0.0, 0.0), IDENTITY)]
    assert finder.find(hinge) == {(0, 1)}
    swung = [hinge[0], Placement("2430", 0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0))]
    assert finder.find(swung) == {(0, 1)}                                           # a hinge still holds when turned
    apart = [hinge[0], Placement("2430", 0, (40.0, 0.0, 0.0), IDENTITY)]
    assert finder.find(apart) == set()
    bricks = [Placement("3001", 0, (0.0, 0.0, 0.0), IDENTITY), Placement("3001", 0, (0.0, -24.0, 0.0), IDENTITY)]
    assert finder.find(bricks) == set()                                             # studs are the checker's own


# ----- declared joints ------------------------------------------------------


def test_a_declared_joint_between_parts_that_do_not_touch_is_an_error(tmp_path):
    for assembly in (False, True):
        world = World(tmp_path / str(assembly), assembly=assembly)
        kit = world.kit()
        base(kit)
        post = kit.place("3005", "Red", 0, 2, 0)
        sign = kit.place("3022", "White", 4, 9, 0)  # in the air, four studs away
        kit.connect(post, sign, "sign hangs on the post")
        report = world.checker.check(kit.build)
        assert report.ok is not assembly  # taken on trust before; now it needs evidence
    assert kinds(report.errors) == ["joint"] and "do not touch" in report.errors[0].message
    assert "sign hangs on the post" in report.errors[0].message


def pinned(tmp_path, lift=0.0):
    world = World(tmp_path, extra=TECHNIC_PARTS, assembly=True)
    kit = world.kit()
    base(kit)
    brick = kit.place("3700", "Red", 0, 2, 0)
    x, y, z = kit.build.placements[brick].position
    pin = kit.place_ldu("3673", "Black", (x, y + 10 - lift, z), QUARTER, allow_overlap=True)
    kit.connect(brick, pin, "pin in the brick")
    return world.checker.check(kit.build)


def test_a_technic_pin_must_lie_in_a_hole_of_the_part_it_is_joined_to(tmp_path):
    seated = pinned(tmp_path / "in")
    assert seated.ok and any("1 declared joints: 1 measured as one part seated in the other, 0 others" in note
                             for note in seated.notes)
    beside = pinned(tmp_path / "off", lift=6)  # still touching the brick, but above the hole
    assert kinds(beside.errors) == ["joint"] and "in none of the other part's holes" in beside.errors[0].message


def test_a_side_touch_cannot_hold_a_declared_piece_in_the_air(tmp_path):
    world = World(tmp_path, assembly=True)
    kit = world.kit()
    kit.place("3005", "Red", 0, 0, 0)
    post = kit.place("3005", "Red", 0, 3, 0)
    sign = kit.place("3005", "White", 1, 3, 0)
    kit.connect(post, sign, "hang from the smooth side")
    report = world.checker.check(kit.build)
    assert report.plan is None and any(sign in issue.placements for issue in report.errors)


def test_a_declared_support_needs_contact_below_its_footprint():
    upper = [(0, 0, 0, 10, 8, 10)]
    assert SequencePlanner._rests_on(upper, [(0, 8, 0, 10, 16, 10)])
    assert not SequencePlanner._rests_on(upper, [(10, 8, 0, 20, 16, 10)])
    assert not SequencePlanner._rests_on(upper, [(0, 10, 0, 10, 18, 10)])


def test_a_joint_the_library_cannot_name_is_checked_for_touching_and_counted(tmp_path):
    world = World(tmp_path, assembly=True)
    kit = world.kit()
    base(kit)
    wall = kit.place("3001", "Red", 0, 2, 0)
    lamp = kit.place("3005", "White", 4, 2, 0)  # beside the wall, on the base
    kit.connect(wall, lamp, "clipped to the wall")
    report = world.checker.check(kit.build)
    assert report.ok and any("1 declared joints: 0 measured as one part seated in the other, 1 others checked "
                             "only for touching" in note for note in report.notes)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_real_pins_axles_and_holes_are_read_from_the_parts_library():
    from pip_agent.ldraw import LDrawLibrary
    library = LDrawLibrary()
    assert {port.kind for port in library.ports("3673")} == {"pin"}
    # Library releases use different primitives for this part's axle end.
    assert {"pin"} <= {port.kind for port in library.ports("43093")} <= {"pin", "axle"}
    assert [port.kind for port in library.ports("3700")] == ["pin_hole", "pin_hole"]
    assert library.ports("3001") == ()
    shaft, = library.ports("24316")
    assert shaft.kind == "axle" and shaft.length == 58
    assert {shaft.position[0], shaft.position[0] + shaft.axis[0] * shaft.length} == {-30, 28}
    assert [(port.kind, port.length) for port in library.ports("32062")] == [("axle", 40)]
    assert len(library.surface("3001")) > len(library.geometry("3001").triangles)  # studs included


# ----- building order -------------------------------------------------------


def wall(world):
    kit = world.kit()
    base(kit, 8, 2)
    kit.module("wall")
    for course in range(4):
        kit.fill([(x, z) for x in range(8) for z in range(2)], 2 + 3 * course, "Red")
    return kit.build


def test_instructions_are_steps_of_at_most_five_connected_pieces_from_the_ground_up(tmp_path):
    world = World(tmp_path, assembly=True)
    build = wall(world)
    report = world.checker.check(build)
    plan = report.plan
    assert report.ok and sorted(plan.order) == list(range(len(build.placements)))
    sizes = [plan.steps.count(step) for step in range(1, plan.step_count + 1)]
    assert max(sizes) <= 5 and min(sizes) >= 1 and plan.steps == tuple(sorted(plan.steps))
    heights = [-build.placements[index].position[1] for index in plan.order]
    assert heights == sorted(heights)  # LDraw's y points down: lowest pieces first
    # Each step is one height of one module, so a step never mixes courses.
    for step in range(1, plan.step_count + 1):
        assert len({build.placements[i].position[1] for i, s in zip(plan.order, plan.steps) if s == step}) == 1
    assert any(f"{plan.step_count} steps of at most 5" in note for note in report.notes)
    assert report.to_dict()["instruction_steps"] == plan.step_count
    text = to_ldraw(build, "Wall", plan)
    assert text.count("0 STEP") == plan.step_count
    assert [line.split()[-1] for line in text.splitlines() if line.startswith("1 ")] == [
        f"{build.placements[index].part}.dat" for index in plan.order]


def test_every_piece_is_added_to_something_already_built(tmp_path):
    world = World(tmp_path, assembly=True)
    build = wall(world)
    report = world.checker.check(build)
    # An independent look at the plan: rebuild the stud contacts and walk the order.
    from pip_agent.checks import hash_boxes, stud_contacts, world_boxes
    boxes = {i: world_boxes(world.shapes.get(p.part), p) for i, p in enumerate(build.placements)}
    joined = {frozenset((c.stud, c.receiver)) for c in stud_contacts(build.placements, world.shapes, boxes,
                                                                    hash_boxes(boxes))}
    ground = max(box[4] for own in boxes.values() for box in own)
    built = set()
    for index in report.plan.order:
        on_ground = any(box[4] >= ground - 0.5 for box in boxes[index])
        assert on_ground or any(frozenset((index, other)) in joined for other in built)
        built.add(index)


def test_a_piece_that_hangs_under_its_support_is_built_together_with_it(tmp_path):
    world = World(tmp_path, assembly=True)
    kit = world.kit()
    base(kit, 4, 2)
    kit.place("3004", "Red", 0, 2, 0)                 # a post
    beam = kit.place("3020", "White", 0, 5, 0)        # a plate on the post, reaching out over the base
    hanging = kit.place("3024", "Black", 3, 4, 0)     # held only by the beam above it
    report = world.checker.check(kit.build)
    assert report.ok
    plan = report.plan
    start = plan.order.index(beam)
    assert start in plan.together and plan.order[start + 1] == hanging
    assert plan.steps[start] == plan.steps[start + 1]
    lines = to_ldraw(kit.build, "Beam", plan).splitlines()
    marker = lines.index(BUILD_TOGETHER)
    assert lines[marker + 1].endswith("3020.dat") and lines[marker + 2].endswith("3024.dat")


def test_free_standing_pieces_are_an_error_because_they_share_no_building_order(tmp_path):
    for assembly in (False, True):
        world = World(tmp_path / str(assembly), assembly=assembly)
        kit = world.kit()
        kit.place("3001", "Red", 0, 0, 0)
        kit.place("3001", "White", 8, 0, 0)
        report = world.checker.check(kit.build)
        assert (kinds(report.errors), kinds(report.warnings)) == ((["separate"], []) if assembly else ([], ["separate"]))
    assert "One connected model is needed" in report.errors[0].message
    assert report.errors[0].placements == (1,)
    assert "meant to be separate" not in report.errors[0].message


def test_a_model_no_order_can_build_is_reported_with_the_pieces_left_over(tmp_path, monkeypatch):
    world = World(tmp_path, assembly=True)
    build = wall(world)

    def blocked(self, build, contacts, boxes, fits):
        raise NoSequence("Remaining pieces are disconnected or require a blocked placement", (3, 4))

    monkeypatch.setattr(SequencePlanner, "plan", blocked)
    report = world.checker.check(build)
    assert kinds(report.errors) == ["sequence"] and report.plan is None
    assert report.unplaced == (3, 4)
    assert "blocked placement" in report.errors[0].message and "#3 " in report.errors[0].message


def test_pieces_that_nothing_joins_have_no_building_order(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.place("3001", "Red", 0, 0, 0)
    kit.place("3001", "White", 8, 0, 0)  # nothing joins the two
    from pip_agent.checks import world_boxes
    boxes = {i: world_boxes(world.shapes.get(p.part), p) for i, p in enumerate(kit.build.placements)}
    with pytest.raises(NoSequence) as refused:
        SequencePlanner(world.shapes).plan(kit.build, [], boxes)
    assert refused.value.remaining == (1,)


def test_an_order_is_checked_on_its_own_and_a_wrong_one_is_refused(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    base(kit, 4, 2)
    post = kit.place("3004", "Red", 0, 2, 0)
    cap = kit.place("3004", "White", 0, 5, 0)   # on the post
    from pip_agent.checks import hash_boxes, stud_contacts, world_boxes
    boxes = {i: world_boxes(world.shapes.get(p.part), p) for i, p in enumerate(kit.build.placements)}
    contacts = stud_contacts(kit.build.placements, world.shapes, boxes, hash_boxes(boxes))
    planner = SequencePlanner(world.shapes)
    joints, foundation = planner._joints(kit.build, contacts), planner._foundation(kit.build, boxes)
    order = list(planner.plan(kit.build, contacts, boxes).order)
    assert order.index(post) < order.index(cap) and joints.above[post] == {cap} and joints.below[cap] == {post}
    planner._verify(order, joints, foundation)
    swapped = [index for index in order if index != post]
    swapped.insert(swapped.index(cap) + 1, post)  # the cap before the post that holds it
    with pytest.raises(NoSequence, match="before anything that holds it"):
        planner._verify(swapped, joints, foundation)
    with pytest.raises(NoSequence, match="exactly once"):
        planner._verify(order[:-1], joints, foundation)
    with pytest.raises(NoSequence, match="on the ground must be placed"):
        planner._verify([cap, *[index for index in order if index != cap]], joints, foundation)
    with pytest.raises(NoSequence, match="no pieces"):
        planner.plan(world.kit().build, [], {})


def test_a_piece_is_not_placed_over_one_that_would_be_closed_in(tmp_path):
    from pip_agent.sequence import _trapped
    # A stack of three: with the bottom and the top built, the middle one could no longer go in.
    above, below = [{1}, {2}, set()], [set(), {0}, {1}]
    assert _trapped(2, {0}, above, below) == {1} and _trapped(0, {2}, above, below) == {1}
    assert _trapped(1, {0}, above, below) == set() and _trapped(2, {0, 1}, above, below) == set()


def test_a_piece_is_slid_onto_an_axle_before_pieces_sit_on_both_sides_of_its_place():
    from pip_agent.sequence import _Joints, _shaft_stacks, _trapped_on_shaft
    # Axle 0 carries three parts: 1 at 10 LDU along it, 2 at 30 and 3 at 50.
    stacks = _shaft_stacks({0: [(10.0, 1), (30.0, 2), (50.0, 3)]})
    assert _trapped_on_shaft(3, {0, 1}, stacks) == {2}  # the far one now would close in the middle one
    assert _trapped_on_shaft(2, {0, 1}, stacks) == set() and _trapped_on_shaft(3, {0, 1, 2}, stacks) == set()
    assert _trapped_on_shaft(3, {1}, stacks) == set()  # the axle itself is not in yet: nothing is on it
    assert _trapped_on_shaft(0, {1, 3}, stacks) == {2}  # nor may the axle go in through two parts and miss one
    # The order found respects it, and one that does not is refused.
    joints = _Joints([{1, 2, 3}, {0}, {0}, {0}], [set()] * 4, [set()] * 4, stacks)
    order = SequencePlanner._order(Build([Placement("3001", 0, (0, 0, 0), IDENTITY)] * 4), joints, {0})
    assert order.index(2) < max(order.index(1), order.index(3))
    SequencePlanner._verify(order, joints, {0})
    with pytest.raises(NoSequence, match="closed in"):
        SequencePlanner._verify([0, 1, 3, 2], joints, {0})


def test_what_rests_on_the_ground_is_seated_first_and_a_tyre_is_not_a_foundation(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.place("3001", "Red", 0, 0, 0)
    kit.place("3001", "White", 2, 3, 0)
    from pip_agent.checks import world_boxes
    boxes = {i: world_boxes(world.shapes.get(p.part), p) for i, p in enumerate(kit.build.placements)}
    planner = SequencePlanner(world.shapes)
    assert planner._foundation(kit.build, boxes) == {0}
    narrow = {0: [(0.0, -24.0, 0.0, 4.0, 0.0, 40.0)], 1: boxes[1]}  # touches down on a strip, like a tyre
    assert planner._foundation(kit.build, narrow) == set()
    assert planner._foundation(kit.build, {}) == set()


def test_without_a_plan_the_script_steps_are_written_as_before(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    kit.place("3001", "Red", 0, 0, 0)
    kit.step()
    kit.place("3001", "White", 0, 3, 0)
    assert to_ldraw(kit.build, "Two").count("0 STEP") == 2 and BUILD_TOGETHER not in to_ldraw(kit.build, "Two")


def test_joint_review_measures_a_turned_part_by_the_box_that_holds_it(tmp_path):
    world = World(tmp_path)
    kit = world.kit()
    first = kit.place("3001", "Red", 0, 0, 0)
    second = kit.place("3020", "White", 4, 0, 0, rot=45)
    kit.connect(first, second, "hinged")
    found = JointReview(world.library, world.shapes).review(kit.build, {}, set())
    assert found.touching == 1 and not found.apart and not found.missed and found.seated == 0
    assert JointReview._gap([], [(0, 0, 0, 1, 1, 1)]) == 0.0


def test_truck_deck_cuts_into_the_old_wheels_and_clears_the_wider_axle(tmp_path):
    # The side tyre from the saved truck and the three 2 x 6 plates across its chassis in step 3.
    # The lightweight library keeps this publication regression running in CI without LDraw installed.
    from pip_agent_support import _shaped
    world = World(tmp_path, assembly=True, extra={
        "56898": _shaped("Tyre with Offset Tread", [(-50, -22, -18, -40, -8, 18)]),
        "3795": _shaped("Plate 2 x 6", [(-60, 0, -20, 60, 8, 20)]),
    })
    plates = [Placement("3795", 0, (60, -72, z), IDENTITY) for z in (160, 200, 240)]
    for x, expected in ((-10, True), (-20, False)):
        tyre = Placement("56898", 0, (x, -54, 200), QUARTER_Y, allow_overlap=True)
        report = world.checker.check(Build([tyre, *plates]))
        assert any(issue.kind == "material" for issue in report.errors) is expected


def test_bevelled_axle_is_measured_tip_to_tip_and_an_open_barrel_is_not_an_axle(tmp_path):
    barrel = "1 16 87.5 0 0 0 -175 0 1 0 0 0 0 1 axlehol8.dat"
    left = "1 16 -90 0 0 0 1 0 1 0 0 0 0 -1 axleend2.dat"
    right = "1 16 90 0 0 0 -1 0 1 0 0 0 0 1 axleend2.dat"
    parts = {name: "\n".join(["0 Test part", *refs]) + "\n" for name, refs in
             {"shaft": [left, barrel, right], "open": [barrel, right],
              "offset": [left.replace("-90 0 0", "-90 3 0"), barrel, right]}.items()}
    world = World(tmp_path, extra=parts)
    shaft, = world.library.ports("shaft")
    assert shaft.kind == "axle" and shaft.length == 180 and shaft.position == (90, 0, 0)
    assert world.library.ports("open") == world.library.ports("offset") == ()


def test_one_ended_axle_stops_at_profile_root_and_requires_a_matching_bevel(tmp_path):
    barrel = "1 16 38 0 0 0 -75.5 0 1 0 0 0 0 1 axlehol8.dat"
    bevel = "1 16 -40 0 0 0 1 0 1 0 0 0 0 -1 axleend2.dat"
    edges = ["1 16 38 0 0 0 -1 0 1 0 0 0 0 1 " + name for name in ("axlehol2.dat", "axlehol9.dat")]
    parts = {"shaft": [barrel, bevel, *edges], "incomplete": [barrel, bevel, edges[0]],
             "misaligned": [barrel, bevel, edges[0], edges[1].replace("38 0 0", "38 2 0")]}
    world = World(tmp_path, extra={name: "\n".join(["0 Test", *rows]) for name, rows in parts.items()})
    shaft, = world.library.ports("shaft")
    assert (shaft.kind, shaft.length, shaft.position, shaft.axis) == ("axle", 78, (38, 0, 0), (-1, 0, 0))
    assert world.library.ports("incomplete") == world.library.ports("misaligned") == ()


def test_shaped_axle_must_reach_the_far_edge_of_a_bearing(tmp_path):
    from pip_agent.fits import FitFinder
    world = World(tmp_path, extra={
        "shaft": "0 Axle\n1 16 0 0 0 1 0 0 0 40 0 0 0 1 axle.dat\n",
        "bearing": "0 Bearing\n1 16 0 0 0 1 0 0 0 20 0 0 0 1 axlehole.dat\n",
    })
    finder = FitFinder(world.library)
    shaft = Placement("shaft", 0, (0, 0, 0), IDENTITY)
    assert finder.find([shaft, Placement("bearing", 0, (0, 20, 0), IDENTITY)]) == {(0, 1)}
    assert not finder.find([shaft, Placement("bearing", 0, (0, 30, 0), IDENTITY)])


def test_placing_a_backing_from_below_requires_a_clear_path_past_every_built_part():
    boxes = {0: [(0, 0, 0, 20, 8, 20)], 1: [(0, -8, 0, 20, 0, 20)],
             2: [(19, 60, 19, 40, 68, 40)], 3: [(20, 8, 0, 40, 16, 20)]}
    assert SequencePlanner._clear_below(0, {1, 3}, boxes)
    assert not SequencePlanner._clear_below(0, {1, 2}, boxes)
    assert not SequencePlanner._clear_below(0, {4}, boxes)


def test_through_axle_bricks_get_an_earlier_instruction_step_than_either_wheel(tmp_path):
    from pip_agent_support import HELPER_PARTS
    from pip_agent.assembly import AssemblyReview

    # Exercise the shape fallback without the connector registry. The rim has no named hole.
    parts = {"4624": HELPER_PARTS["4624"],
             "32064a": "0 Axle carrier\n1 16 0 0 10 1 0 0 0 0 1 0 -20 0 axlehole.dat\n",
             "3707": "0 Technic Axle 8\n1 16 80 0 0 0 -160 0 1 0 0 0 0 1 axle.dat\n"}
    world = World(tmp_path, extra=parts)
    # Put the rims first and all origins at the same height to exercise ordering and step breaks.
    build = Build([Placement("4624", 0, (x, 0, 0), QUARTER) for x in (-70, 70)]
                  + [Placement("3707", 0, (0, 0, 0), IDENTITY)]
                  + [Placement("32064a", 0, (x, 0, 0), QUARTER) for x in (-50, 50)])
    measured = AssemblyReview(world.library, world.shapes).measure(build.placements)
    assert measured.fits == {(0, 2), (1, 2), (2, 3), (2, 4)}
    stack = measured.connectors.shafts[2]
    assert [part for _, part in sorted(stack)] == [0, 3, 4, 1]
    plan = SequencePlanner(world.shapes).plan(build, [], {}, measured.fits, measured.connectors.shafts)
    steps = dict(zip(plan.order, plan.steps))
    assert max(steps[3], steps[4]) < min(steps[0], steps[1])


def test_axle_end_reachable_from_the_body_waits_for_its_supports(tmp_path):
    world = World(tmp_path)
    # A base (0) reaches both an end wheel (1) and the chassis (2). Only the chassis leads to
    # the inner supports (3, 4) without capping the axle (5). The other end wheel is 6.
    build = Build([Placement("3001", 0, (0, 0, 0), IDENTITY)] * 7)
    fits = {(0, 1), (0, 2), (2, 3), (3, 5), (4, 5), (1, 5), (5, 6)}
    boxes = {0: [(0, 0, 0, 40, 24, 40)]}
    shafts = {5: [(-70, 1), (-50, 3), (50, 4), (70, 6)]}
    plan = SequencePlanner(world.shapes).plan(build, [], boxes, fits, shafts)
    steps = dict(zip(plan.order, plan.steps))
    assert plan.order[0] == 0
    assert max(steps[3], steps[4]) < min(steps[1], steps[6])


def test_pip_builds_loose_backing_and_side_cover_at_the_bench(tmp_path):
    from pip_agent.checks import StudContact

    world = World(tmp_path, assembly=True)
    build = Build()
    build.placements = [Placement("3001", 0, (0, 0, 0), IDENTITY) for _ in range(5)]
    # One backing is mounted, one is held only by the cover. The face tile also spans a second cover.
    side = (0, 0, -1)
    contacts = [StudContact(i, j, side) for i, j in [(0, 1), (2, 1), (0, 3), (2, 3), (1, 4), (3, 4)]]
    plan = SequencePlanner(world.shapes).plan(build, contacts, {})
    assert plan.order == (0, 2, 1, 3, 4)
    assert plan.together == {1}
    assert plan.steps == (1, 2, 2, 3, 4)
    assert to_ldraw(build, "Side cover", plan).count(BUILD_TOGETHER) == 1


def test_stud_motion_rejects_opposing_insertions_and_premature_covers():
    from pip_agent.stud_order import BlockedStudPlacement, StudMounts

    side = (0, 0, -1)
    mounts = StudMounts(3, [(0, 1, side), (1, 2, side)])
    with pytest.raises(BlockedStudPlacement):
        mounts.verify([0, 2, 1], {}, [{1, 2}, {0, 2}, {0, 1}], {0, 2})
    cover = StudMounts(3, [(0, 2, side), (1, 2, side)])
    neighbors = [{2}, {2}, {0, 1}]
    with pytest.raises(BlockedStudPlacement):
        cover.verify([0, 2, 1], {}, neighbors, {0})
    with pytest.raises(BlockedStudPlacement):
        cover.arrange([0, 2, 1], neighbors, {0}, 1, lambda *_: set(), lambda _: {})


def test_a_bench_cover_cannot_trap_a_future_right_angle_mount():
    from pip_agent.stud_order import StudMounts

    side, up = (0, 0, -1), (0, -1, 0)
    mounts = StudMounts(6, [(0, 1, up), (0, 5, up), (1, 2, side), (2, 3, side),
                            (5, 4, side), (4, 3, side)])
    neighbors = [set(contacts) for contacts in mounts.motion]
    order, groups = mounts.arrange(list(range(6)), neighbors, {0}, 5, lambda *_: set(), lambda _: {})
    assert order == [0, 1, 2, 5, 4, 3]
    assert groups == {}


def test_a_recessed_backing_plate_can_be_seated_at_the_bench_before_the_mudguard():
    from pip_agent.stud_order import StudMounts
    up = (0, -1, 0)
    # The cap (3) spans a built support (0), a mudguard (1) and its recessed plate (2).
    mounts = StudMounts(4, [(0, 3, up), (1, 3, up), (2, 3, up), (1, 2, up)])
    neighbors = [set(edges) for edges in mounts.motion]
    order, groups = mounts.arrange([0, 3, 1, 2], neighbors, {0}, 5, lambda *_: set(), lambda _: {})
    assert order == [0, 2, 1, 3] and groups == {1: 3}


@pytest.mark.parametrize(
    "mount, clear_from_above", [((0, -1, 0), False), ((0, 0, -1), True), ((0, -1, 0), True)],
)
def test_trapped_backing_needs_a_clear_downward_bench_mount(mount, clear_from_above):
    from pip_agent.stud_order import BlockedStudPlacement, StudMounts

    up = (0, -1, 0)
    # One cap (2) can take its backing (1) from below. The other cap (4) must
    # bring its backing (3) along because the finished model blocks its underside.
    studs = [(0, 2, up), (1, 2, up), (0, 4, mount), (3, 4, up)]
    # Only a shared upward-facing stud seat requires the new vertical fallback.
    if mount != up:
        studs.append((2, 4, up))
    above_checks = []

    def above(part, placed):
        above_checks.append((part, frozenset(placed)))
        return clear_from_above

    mounts = StudMounts(5, studs, lambda part, fixed: part == 1 or 0 not in fixed, above_clear=above)
    neighbors = [set(contacts) for contacts in mounts.motion]
    if mount != up or not clear_from_above:
        with pytest.raises(BlockedStudPlacement):
            mounts.arrange([0, 2, 1, 4, 3], neighbors, {0}, 5, lambda *_: set(), lambda _: {})
        return
    order, groups = mounts.arrange([0, 2, 1, 4, 3], neighbors, {0}, 5, lambda *_: set(), lambda _: {})
    assert order == [0, 2, 1, 3, 4]
    assert groups == {3: 2} and above_checks == [(3, {0, 1, 2})]


def test_blocked_stud_order_identifies_only_the_unplaced_parts():
    from pip_agent.stud_order import BlockedStudPlacement, StudMounts

    mounts = StudMounts(3, [])
    with pytest.raises(BlockedStudPlacement) as error:
        mounts.arrange([0, 1, 2], [{1}, {0}, set()], {0}, 5, lambda *_: set(), lambda _: {})
    assert error.value.remaining == (2,)


def test_retry_can_seat_one_hanging_plate_while_keeping_the_other_backing_on_the_bench():
    from pip_agent.checks import StudContact
    from pip_agent.instruction_replay import replay
    from pip_agent.kit import IDENTITY

    # Two covers (3 and 5) share backing 4. The base at 0 blocks an upward insertion
    # of 4. The outboard plate 1 has room to reach the underside of cover 3.
    levels = [0, 2, 1, 3, 2, 3, 2, 0]
    across = [0, 40, 80, 120, 0, 200, 240, 300]
    build = Build([Placement("3005", 4, (x, -24 * level, 0), IDENTITY) for x, level in zip(across, levels)])
    boxes = {}
    for i, p in enumerate(build.placements):
        x, y, z = p.position
        boxes[i] = [(x, y, z, x + 20, y + 24, z + 20)]
    studs = [(0, 2), (2, 6), (6, 5), (4, 5), (4, 3), (1, 3)]
    contacts = [StudContact(a, b, (0, -1, 0)) for a, b in studs]
    fits = {(3, 5), (2, 7)}
    joints = SequencePlanner._joints(build, contacts, fits)
    baseline = [0, 7, 2, 6, 5, 3, 1, 4]  # two loose foundation pieces first

    def plan(retry):
        return SequencePlanner(None, retry_order=retry)._finish_order(
            build, baseline, joints, {0, 7}, {}, contacts, boxes, {})

    with pytest.raises(NoSequence):
        plan(False)
    repaired = plan(True)
    assert repaired.order[:3] == (0, 2, 7)  # the second foot now attaches when it is placed
    assert replay(to_ldraw(build, plan=repaired), build.placements, repaired.order, set(studs) | fits) == 7
    boxes[1] = boxes[4]  # the base now obstructs both underside paths
    with pytest.raises(NoSequence):
        plan(True)


def test_gear_spacing_checks_only_parallel_gears_in_the_same_plane(tmp_path):
    from pip_agent.mechanics import mechanical_warnings

    world = World(tmp_path, extra={"small": "0 Technic Gear 8 Tooth\n",
                                   "large": "0 Technic Gear 24 Tooth with Single Axle Hole\n"})

    def check(x, z=0, turn=IDENTITY):
        rows = [Placement("small", 4, (0, 0, 0), IDENTITY), Placement("large", 4, (x, 0, z), turn)]
        return list(mechanical_warnings(world.library, rows, set(), set(), {}))

    assert not check(40) and not check(45, 20) and not check(45, turn=QUARTER) and not check(100)
    for spacing in (35, 45):
        warning, = check(spacing)
        assert warning.kind == "gear_spacing" and "2 studs" in warning.message


def test_rigid_beams_need_a_second_path_around_a_friction_pin(tmp_path):
    from pip_agent.mechanics import mechanical_warnings

    world = World(tmp_path, extra={"beam": "0 Technic Beam 5\n", "pin": "0 Technic Pin with Friction\n",
                                   "pivot": "0 Technic Pin\n"})
    rows = [Placement(part, 4, (0, 0, 0), IDENTITY) for part in ("beam", "beam", "pin", "pin", "pivot")]
    one = {(0, 2), (1, 2)}
    assert kinds(mechanical_warnings(world.library, rows, one, set(), {})) == ["single_pin"]
    assert not list(mechanical_warnings(world.library, rows, one | {(0, 3), (1, 3)}, set(), {}))
    assert not list(mechanical_warnings(world.library, rows, one, {frozenset((0, 1))}, {}))
    assert not list(mechanical_warnings(world.library, rows, {(0, 4), (1, 4)}, set(), {}))


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_measured_technic_retention_and_gear_support():
    from pip_agent.assembly import AssemblyReview
    from pip_agent.ldraw import LDrawLibrary
    from pip_agent.mechanics import mechanical_warnings
    from pip_agent.shape import ShapeLibrary

    library = LDrawLibrary()
    review = AssemblyReview(library, ShapeLibrary(library))

    def check(*seats, axle="3706"):
        rows = [Placement(axle, 0, (0, 0, 0), QUARTER)]
        rows.extend(Placement(part, 4, (0, -10 if part == "3700" else 0, z), IDENTITY) for part, z in seats)
        measured = review.measure(rows)
        return kinds(mechanical_warnings(library, rows, measured.fits, set(), measured.connectors.shafts))

    bearing = ("3700", 0)
    assert check(bearing) == ["loose_axle"]
    assert check(bearing, ("3713", 20)) == ["loose_axle"]
    assert check(bearing, ("3713", 20), ("3713", -20)) == []
    assert check(("3700", -20), ("3713", 0), ("3700", 20)) == []
    assert check(bearing, ("3713", 20), axle="24316") == []
    assert check(bearing, ("3713", -18), axle="24316") == ["loose_axle"]
    assert check(("3647", 20)) == ["rotor_support"]
    assert check(bearing, ("3647", 50)) == ["loose_axle", "rotor_support"]
    assert check(bearing, ("3647", 20), ("3713", -20)) == []


def test_top_heavy_overhang_warns_without_rejecting_the_build(tmp_path):
    world = World(tmp_path, assembly=True)
    kit = world.kit()
    kit.place("3005", "Red", 0, 0, 0)
    kit.place("3001", "Red", 0, 3, 0)
    report = world.checker.check(kit.build)
    assert report.ok and kinds(report.warnings) == ["tipping"]
    assert report.to_dict()["balance"]["margin_studs"] < 0
    kit.place("3005", "Red", 3, 0, 0)
    report = world.checker.check(kit.build)
    assert report.ok and not report.warnings
    assert report.balance.margin_studs > 0


def test_balance_uses_part_mass_and_the_actual_support_polygon(tmp_path):
    from types import SimpleNamespace
    from pip_agent.balance import estimate_balance

    world = World(tmp_path)
    rows = [Placement("3005", 4, point, IDENTITY) for point in [(0, 0, 0), (80, 0, 0), (0, 0, 80)]]
    rows.append(Placement("3005", 1, (80, -24, 80), QUARTER))
    for mass, expected in ((None, "volume"), (1, "catalog")):
        palette = SimpleNamespace(weight_kg=lambda part, color: mass)
        estimate = estimate_balance(rows, world.shapes, palette)
        assert estimate.margin_studs > 0 and estimate.mass_source == expected
    heavy = SimpleNamespace(weight_kg=lambda part, color: 20 if color == 1 else 1)
    assert estimate_balance(rows, world.shapes, heavy).margin_studs < 0


def test_gravity_preview_keeps_parts_on_one_body_and_places_the_floor(tmp_path):
    from xml.etree import ElementTree as ET
    from pip_agent.gravity import rigid_model

    world = World(tmp_path)
    rows = [Placement("3005", 4, (0, 0, 0), IDENTITY), Placement("3001", 4, (30, -24, 10), QUARTER)]
    scene = ET.fromstring(rigid_model(rows, world.shapes, world.palette))
    body, = scene.findall("worldbody/body")
    assert body.find("freejoint") is not None
    assert len(body.findall("geom")) == 2
    assert float(body.get("pos").split()[2]) == pytest.approx(24 * 0.0004)


def test_gravity_preview_distinguishes_an_overhang_from_a_braced_model(tmp_path):
    from pip_agent.gravity import rigid_model, simulate

    world = World(tmp_path)
    rows = [Placement("3005", 4, (0, 0, 0), IDENTITY), Placement("3001", 4, (30, -24, 10), IDENTITY)]
    result = simulate(rigid_model(rows, world.shapes, world.palette))
    assert result["simulated_seconds"] == 5 and result["rotation_degrees"] > 10
    rows.append(Placement("3005", 4, (60, 0, 0), IDENTITY))
    assert simulate(rigid_model(rows, world.shapes, world.palette))["rotation_degrees"] < 2


def test_turntable_panel_replays_on_bench_and_exports_each_part_once(tmp_path):
    from pip_agent.checks import StudContact
    from pip_agent.edit_review import placement_counts
    from pip_agent.turntable import turntable_plan
    from src.utils.pip_source_model import flat_view

    world = World(tmp_path)
    planner = SequencePlanner(world.shapes, retry_order=True)
    parts = [Placement(part, 4, (x, y, 0), IDENTITY) for part, x, y in (
        ("3680", 0, -8), ("3679", 0, -8), ("3024", 0, -16), ("3024", 20, -16), ("3023", 10, -24))]
    build = Build(parts)
    boxes = {i: [(x-10, y, -10, x+10, y+8, 10)] for i, (_, (x, y, _)) in
             enumerate((p.part, p.position) for p in parts)}
    boxes[4] = [(-10, -24, -10, 30, -16, 10)]
    contacts = [StudContact(i, j, (0, -1, 0)) for i, j in [(1, 2), (2, 4), (3, 4)]]
    plan = turntable_plan(planner, build, boxes, contacts, {(0, 1)})
    assert plan and len(plan.panels) == 1 and set(plan.panels[0].order) == {2, 3, 4}
    model = to_ldraw(build, plan=plan)
    assert "0 FILE Panel-1.ldr" in model and model.count("0 STEP") == plan.step_count
    assert placement_counts(model) == placement_counts(to_ldraw(build))
    assert "Panel-1.ldr" not in flat_view(model)
    # A second anchor to the building or a blocked approach rules out a separate panel.
    assert turntable_plan(planner, build, boxes, contacts, {(0, 1), (0, 3)}) is None
    boxes[0].append((15, -40, -5, 25, -32, 5))
    assert turntable_plan(planner, build, boxes, contacts, {(0, 1)}) is None
