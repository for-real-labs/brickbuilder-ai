"""Run every contributed measured-target example through Pip's search and physical checker."""

import json
from pathlib import Path

import pytest

from pip_agent import recipes
from pip_agent.app import Workbench
from pip_agent.ldraw import default_library_dir
from src.utils.pip_source_model import import_source


CASES = Path(__file__).parent / "fixtures" / "pip_recipe_targets"
RULES = Path(recipes.__file__).parent
STEMS = sorted(path.name.removesuffix(".target.json") for path in RULES.glob("*.target.json"))


def test_every_target_has_a_recipe_and_a_complete_example():
    assert {path.name for path in CASES.iterdir() if path.is_dir()} == set(STEMS)
    for stem in STEMS:
        assert (RULES / f"{stem}.py").is_file(), f"Missing recipe for {stem}.target.json"
        for filename in ("case.json", "broken.ldr", "repaired.ldr"):
            assert (CASES / stem / filename).is_file(), f"Missing example {stem}/{filename}"


@pytest.fixture(scope="module")
def bench():
    if not (default_library_dir() / "LDConfig.ldr").is_file():
        pytest.skip("needs the LDraw parts library")
    return Workbench.open({"assembly_rules": True})


@pytest.mark.parametrize("stem", STEMS)
def test_measured_recipe_example(stem, bench):
    directory = CASES / stem
    case = json.loads((directory / "case.json").read_text())
    broken = (directory / "broken.ldr").read_text()
    repaired = (directory / "repaired.ldr").read_text()
    recipe = stem.replace("_", " ") + " recipe"
    request = case["request"]

    # Exercise real catalogue lookup, including competition with other contributed rules.
    names, _, _ = recipes.recipe_search(request, broken, "")
    assert recipe in names
    target = recipes.edit_target(names, request, broken, bench.checker)
    assert target and target["target"].startswith(f"Edit target for this request: {case['expected_section']}.")
    assert recipes.CATALOG[recipe].target.instruction in target["target"]

    # A disappearing trigger counts only if the repaired model still builds with its named sections.
    script, _ = import_source(repaired.encode(), max_parts=1500)
    run = bench.runner.run(script)
    assert run.build, run.error
    report = bench.checker.check(run.build)
    assert report.ok, report.errors
    sections = recipes.CATALOG[recipe].target.sections(report.modules)
    assert sections and sections[0] == case["expected_section"]
    assert recipes.edit_target([recipe], request, repaired, bench.checker) is None
    assert recipes.edit_target([recipe], case["other_request"], broken, bench.checker) is None


def test_waterline_bow_and_mast_join_an_extended_hull_without_repair(bench):
    code = recipes.recipe_code("waterline bow recipe") + """
waterline_bow(0, 0, 0)
lattice_mast(7, 8, 13)
fill(rect(0, 17, 16, 21), 0, "Dark_Red", kind="plate")
fill(rect(0, 17, 16, 21), 1, "Dark_Red", layers=2)
for x in range(0, 16, 2):
    place("3020", "Dark_Bluish_Grey", x, 7, 16, rot=90)
"""
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    assert {"64651", "95347", "3957b"} <= {p.part for p in result.build.placements}


def test_compact_bow_supports_an_angled_crane_without_repair(bench):
    code = recipes.recipe_code("waterline bow recipe") + """
ice_surround(-3, 0, -2, 16, 25, 10)
compact_bow(0, 2, 0)
inclined_boom(3, 2, 16)
"""
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    parts = result.build.placements
    assert {"54383", "54384", "41769", "41770", "3937", "3938"} <= {p.part for p in parts}
    boom = next(p for p in parts if p.part == "3795" and p.color == 19)
    assert abs(boom.matrix[3]) == pytest.approx(2 ** -0.5)
    assert boom.position[1] < next(p.position[1] for p in parts if p.part == "3938")


def test_gallery_leaves_open_bays_below_a_supported_rail(bench):
    code = recipes.recipe_code("waterline bow recipe") + """
fill(rect(0, 0, 2, 12), 0, "Red", kind="plate", layers=2)
open_gallery(1, 2, 0)
"""
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    parts = result.build.placements
    assert [p.position[2] for p in parts if p.part == "3005"] == [10, 90, 170, 230]
    assert len([p for p in parts if p.part == "3633"]) == 3


def test_recipe_usage_requires_embedded_code():
    recipe = "waterline bow recipe"
    directive = f"# include: {recipe}\n"
    script = recipes.script_with_recipes(directive + "arbitrary_call()\n", [recipe])
    assert recipes.included_recipes(script) == [recipe]
    assert recipes.included_recipes(directive) == []


def test_wheelhouse_portholes_and_tapered_funnel_use_their_real_seats(bench):
    script = """# include: waterline bow recipe
fill(rect(0, 0, 12, 10), 0, "Red", kind="plate", layers=2)
glazed_wheelhouse(2, 2, 2)
deck_funnel(3, 11, 3)
"""
    names = ["waterline bow recipe"]
    frozen = recipes.script_with_recipes(script, names)
    assert recipes.script_with_recipes(frozen, names) == frozen
    assert recipes.script_with_recipes(frozen, names, fold=True) == script
    assert recipes.script_with_recipes(script, []) == script
    result = bench.runner.run(frozen)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    disks = [p for p in result.build.placements if p.part == "98138"]
    assert len(disks) == len(result.build.required_joints) == 4
    assert {p.matrix[1] for p in disks} == {-1, 1}
    cone = next(p for p in result.build.placements if p.part == "3943b")
    cap = next(p for p in result.build.placements if p.part == "3941")
    assert cone.position[1] - cap.position[1] == 24  # The cap's underside is at the cone's top.


def test_complete_working_cutter_layout_is_one_assembly_without_repair(bench):
    code = """# include: waterline bow recipe
ice_surround(-3, 0, -2, 16, 55, 10)
working_hull(0, 2, 0, stripe=("White", "Blue"))
fill(rect(1, 15, 9, 21), 13, "White")
glazed_wheelhouse(1, 16, 15)
radar_mast(4, 25, 17)
working_deckhouse(2, 13, 25, 6, 14)
deck_funnel(3, 21, 26)
deck_funnel(3, 21, 34)
inclined_boom(2, 13, 22)
inclined_boom(6, 13, 22)
rescue_launch(1, 13, 40)
"""
    result = bench.runner.run(recipes.script_with_recipes(code, ["waterline bow recipe"]))
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    assert len(result.build.placements) < 600
    assert len(result.build.required_joints) == 14


@pytest.mark.parametrize("length", [38, 51, 64])
def test_icebreaker_foredeck_bridge_and_plaque_seats(bench, length):
    code = f"""# include: waterline bow recipe
ice_surround(-3, 0, -2, 16, {length+4}, 10, plaque=True)
working_hull(0, 2, 0, length={length}, bow="icebreaking")
winged_bridge(1, 13, 14)
radar_mast(4, 28, 16)
working_deckhouse(2, 13, 21, 6, 14)
deck_funnel(3, 21, 22)
inclined_boom(3, 21, 29)
"""
    result = bench.runner.run(recipes.script_with_recipes(code, ["waterline bow recipe"]))
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    parts = result.build.placements
    stem = [p for p in parts if p.part == "54383" and p.color == 4]
    grates = [p for p in parts if p.part == "2412b" and p.color == 71 and p.position[2] == 220]
    assert len(grates) == 2 and abs(grates[0].position[0] - grates[1].position[0]) == 60
    louvers = [p for p in parts if p.part == "2877" and p.color == 15 and p.position[2] >= 31 * 20]
    assert len(louvers) == 4
    assert len(stem) == 9
    assert stem[0].position[2] - stem[-1].position[2] == 100  # Five studs of stem rake.
    assert sum(p.part == "3633" and p.color == 15 for p in parts) == 2  # White bridge wings.
    panels = [p for p in parts if p.part == "3037" and p.color == 0]
    assert len(panels) == 2
    assert abs(panels[0].position[2] - panels[1].position[2]) == 80


@pytest.mark.parametrize(("recipe", "script"), [
    ("attached diorama details recipe", """
module('Diorama')
terrain = place('3020', 0, 0, 0, 0)
arc_seat(terrain, 3, 1, 0, 4, overhang=True)
"""),
    ("sculpted diorama figures recipe", """
module('Figure')
front_face_detail(0, 0, 0, 15, 0)
"""),
])
def test_diorama_recipe_example_has_measured_joints(recipe, script, bench):
    result = bench.runner.run(recipes.recipe_code(recipe) + script)
    assert result.build, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    assert result.build.required_joints


def test_named_cutter_example_builds_all_its_equipment_on_stocked_parts(bench):
    name = "polar class cutter recipe"
    names = recipes.recipe_search("Build a Polar-class cutter, WAGB-10", "", "")[0]
    assert set(names) == {name, "waterline bow recipe"}
    script = f"# include: {name}\npolar_class_display(0,0,0)"
    code = recipes.script_with_recipes(script, names)
    assert recipes.script_with_recipes(code, names, fold=True) == script
    assert recipes.script_with_recipes("# include: waterline bow recipe\n" + script, names) == code
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    parts = result.build.placements
    # The derricks share a longitudinal station, with their two pivots six studs apart.
    hinges = [p.position for p in parts if p.part == "3937"]
    assert len(hinges) == 2 and hinges[0][1:] == hinges[1][1:]
    assert abs(hinges[0][0] - hinges[1][0]) == 120
    assert sum(p.part == "2449" and p.color == 4 for p in parts) == 2
    assert sum(p.part in {"6564", "6565"} and p.color == 4 for p in parts) == 18
    assert any(p.part == "4162" and p.position[0] < 0 for p in parts)
    assert report.parts < 750


def test_polar_sea_option_without_plinth_or_aircraft(bench):
    name = "polar class cutter recipe"
    code = recipes.script_with_recipes(
        f'# include: {name}\npolar_class_display(2,0,-3,pennant="11",plinth=False,aircraft=None)', [name])
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    assert "Ice field and display plaque" not in report.modules
    assert all(p.part != "15068" or p.color != 0 for p in result.build.placements)


@pytest.mark.parametrize("length", (38, 51, 64))
def test_sloped_hull_is_one_connected_model_without_the_display_base(bench, length):
    code = recipes.recipe_code("waterline bow recipe") + f'\nworking_hull(3,0,-2,length={length},bow="sloped")'
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors


def test_engine_compartment_worked_calls_can_be_placed_as_shown(bench):
    code = 'fill(rect(0,0,6,8), 0, "Black", kind="plate")\n' + recipes.recipe_code("engine compartment recipe")
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors


@pytest.fixture(scope="module")
def road_bench(bench):
    return Workbench.open({"assembly_rules": True, "pip_recovery": True, "vehicle": "road"})


def test_open_roadster_leaves_a_supported_driver_pad(road_bench):
    code = recipes.script_with_recipes(
        '# include: open cockpit recipe\nx, y, z = open_roadster(3, 0, 2)\n'
        'module("Driver")\nplace("3001", "Light_Bluish_Grey", x, y, z)',
        ["open cockpit recipe"])
    result = road_bench.runner.run(code)
    assert result.build is not None, result.error
    report = road_bench.checker.check(result.build)
    assert report.ok, report.errors


def test_open_cockpit_recipe_matches_driver_briefs_without_search_service():
    name = "open cockpit recipe"
    brief = "A character driving a bright red supercar"
    assert name in recipes.recipe_search(brief, "", "")[0]
    assert name not in recipes.recipe_search("A parked supercar", "", "")[0]
    assert name not in recipes.recipe_search(brief, "0 Existing model", "")[0]


@pytest.mark.parametrize("surveillance", [False, True])
def test_pigeon_driver_scene_has_a_verified_build_order(road_bench, surveillance):
    names, _, _ = recipes.recipe_search("A grey pigeon driving a red supercar", "", "")
    assert {"bird driver recipe", "open cockpit recipe"} <= set(names)
    script = f"# include: bird driver recipe\nbird_driver_scene(1, 0, 3, surveillance={surveillance})"
    result = road_bench.runner.run(recipes.script_with_recipes(script, names))
    assert result.build is not None, result.error
    report = road_bench.checker.check(result.build)
    assert report.ok, report.errors
    assert len(report.plan.order) == report.parts
    assert ("Head cameras and radar" in report.modules) == surveillance
    assert ("Low-profile surveillance dashboard" in report.modules) == surveillance
    parts = result.build.placements

    def origins(module):
        return [p.position for p in parts if p.module.startswith(module)]

    # LDraw Y decreases upwards. The belly sits inside the sill and the beak
    # and tail extend past opposite ends of the wings along the length of the car.
    belly = origins("Low breast")
    sill = origins("Cockpit sill")
    head = origins("Domed head")
    tail = origins("Tapered tail")
    wings = origins("Barred wings")
    assert min(s[1] for s in sill) < max(b[1] for b in belly)
    assert min(h[2] for h in head) < min(b[2] for b in belly)
    assert max(t[2] for t in tail) > max(w[2] for w in wings)
    assert len({p.color for p in parts if p.module.startswith("Barred wings")}) >= 3


def test_bonded_plates_bridge_the_last_row_with_expanded_palette(bench):
    result = bench.runner.run('fill(rect(0, 0, 16, 55), 0, "Dark_Blue", kind="plate", layers=2)')
    assert result.build, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
