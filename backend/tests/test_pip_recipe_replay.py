"""Public construction recipes remain replayable by saved Standard edits."""

import pytest
from pip_agent import recipes
from pip_agent.app import Workbench
from pip_agent.ldraw import default_library_dir
from pip_agent.recipes.memory import KEYWORDS, application, matching_recipes
from pip_agent_support import FakeRenderer


def test_recipe_aliases_and_mounting_examples():
    assert set(KEYWORDS) == {name.removesuffix(" recipe") for name in recipes.CATALOG}
    for q in ("bridge", "suspension crossing", "catenary cables", "suspended deck"):
        assert "suspension span recipe" in matching_recipes(q, None)
    for q in ("hinged wyvern wings", "a bat with ribbed wings"):
        assert "swept wings recipe" in matching_recipes(q, None)
    for q in ("cable stayed bridge", "micro bridge", "arch bridge"):
        assert "suspension span recipe" not in matching_recipes(q, None)
    assert "swept wings recipe" not in matching_recipes("dragon teeth and claws", None)
    assert "waterline bow recipe" not in matching_recipes("curled tail", None)
    assert "swept wings recipe" not in matching_recipes("wing", 100)
    assert "suspension span recipe" not in matching_recipes("suspension bridge", 100)
    for name in recipes.PREMIUM_ONLY:
        text, images = application(name)
        assert text and images and all(image.is_file() for image in images)
        assert recipes.CATALOG[name].interface
        assert name not in recipes.recipe_search(name, "", "")[0]


@pytest.fixture(scope="module")
def real_bench():
    if not (default_library_dir() / "LDConfig.ldr").is_file():
        pytest.skip("needs an LDraw parts library")
    return Workbench.open(
        {"assembly_rules": True, "pip_recovery": True, "max_parts": None}, renderer=FakeRenderer()
    )


@pytest.mark.parametrize("tower", [56, 70, 84])
@pytest.mark.parametrize("color", [0, 4])
def test_suspension_span_mounts_and_connects_across_a_bonded_deck(real_bench, tower, color):
    code = (
        recipes.recipe_code("suspension span recipe")
        + f"""
t={tower}
B=t+46
for z in range(-B,B,2):
    place('2445',71,-6,0,z)
place('60479',71,-6,0,B)
for x in [-6,0]:
    place('3666',71,x,1,-B)
for z in range(-B+1,B+1,2):
    place('2445',71,-6,1,z)
for z in [-t,t]:
    for h in range(18):
        for x in [-5,3]:
            place('3003',71,x,2+h*3,z)
mainlines(2,t,{color})
"""
    )
    run = real_bench.runner.run(code)
    assert run.build is not None, run.error
    report = real_bench.checker.check(run.build)
    assert report.ok and report.size[2] == 2 * tower + 93
    assert report.section_contacts and run.build.required_joints


@pytest.mark.parametrize("span,braced", [(48, False), (56, True), (64, True), (72, True)])
def test_aircraft_mounts_bond_across_an_offset_fuselage(real_bench, span, braced):
    # A test fixture, deliberately offset from the default origin in both horizontal axes.
    code = (
        recipes.recipe_code("light aircraft recipe")
        + f"""
float_gear(10,0,2)
place("3460",1,6,19,14)
fill(rect(7,4,13,26)-rect(7,14,13,15),19,1,kind="plate")
fill(rect(7,4,13,26),20,1,kind="plate",layers=3)
place("3031",1,8,23,3)
fill(rect(7,4,13,26)-rect(8,4,12,7),23,1,kind="plate")
radial_motor(10,24,3,rim=1)
fill(rect(7,4,13,26),24,1,layers=2)
fill(rect(7,11,13,19),30,1,layers=3)
fill(rect(7,11,13,19),39,1,kind="plate",layers=2)
high_wing(10,41,11,span={span},paint=1,braces={braced},roundels={span in (48, 64)})
"""
    )
    run = real_bench.runner.run(code)
    assert run.build is not None, run.error
    report = real_bench.checker.check(run.build)
    assert report.ok and not report.warnings, report.to_dict()
    assert report.size[0] == span and report.to_dict()["instruction_review"] == "order_found"
    parts = run.build.placements
    assert sum(p.part == "32278" for p in parts) == (2 if braced else 0)
    assert sum(p.part == "14769" for p in parts) == (2 if span in (48, 64) else 0)
    assert {p.position[0] for p in parts if p.part == "3795" and p.module == "Spreader"} == {200}
    assert {p.position for p in parts if p.part == "3679"} == {(200, -216, 12)}
    assert {p.color for p in parts if p.part == "79393"} == {1}


@pytest.mark.parametrize(
    "name,fixture,component",
    [
        ("light aircraft recipe", "place('3710',14,-2,23,1)", "radial_motor(0,24,1)"),
        ("swept wings recipe", "place('3020',2,8,0,0)", "skywings(10,1,0)"),
        ("hinged plane recipe", "place('3020',2,0,0,0)", "f=hinged_plane(0,1,0)\nf('3710',2,1.5,1,2)"),
    ],
)
def test_worked_examples_replay_on_the_fixture(real_bench, name, fixture, component):
    code = f"# include: {name}\n{component}"
    expanded = recipes.script_with_recipes(code, [name])
    assert expanded.startswith(recipes.recipe_code(name).strip())
    assert recipes.script_with_recipes(expanded, [name], fold=True) == code
    result = real_bench.runner.run(f"{fixture}\n{expanded}")
    assert result.build is not None, result.error
