"""Run every contributed measured-target example through Pip's search and physical checker."""

import json
from pathlib import Path

import pytest

from fable_agent import recipes
from fable_agent.app import Workbench
from fable_agent.ldraw import default_library_dir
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
