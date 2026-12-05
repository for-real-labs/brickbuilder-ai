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
compact_bow(0, 0, 0)
inclined_boom(3, 7, 6)
"""
    result = bench.runner.run(code)
    assert result.build is not None, result.error
    report = bench.checker.check(result.build)
    assert report.ok, report.errors
    parts = result.build.placements
    assert {"50303", "41769", "41770", "3937", "3938"} <= {p.part for p in parts}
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
