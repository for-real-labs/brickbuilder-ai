"""Bench and opt-in paid worker trials for the Sián chassis experiment."""
import os
from collections import Counter
from dataclasses import replace
from hashlib import sha256

import pytest

from fable_agent.examples.full_vehicle import (
    BRACED_SIAN, SIAN, VEHICLES, find_vehicle, load_vehicle, sian_for_reduction,
)
from fable_agent.kit import Build, to_ldraw
from fable_agent.ldraw import default_library_dir
from src.utils.pip_source_model import import_source, read_source_build
from src.utils.prompt_parts_limit import prompt_parts_limit
from src.utils.supplier_catalog import get_supplier_catalog

RESIZE = "make it smaller, less than 1000 pieces"
VARIANTS = (
    ("Build a red Lamborghini Sián with the reinforced chassis and its gold wheels.", {27: 4}, ()),
    ("Give the braced chassis Sián silver rims (light bluish gray); keep the body lime.", {297: 71}, ()),
    ("A Sián with the reinforced chassis. Remove the two side mirrors but keep the rest stock.", {}, ("mirrors",)),
    ("On the original-style chassis Lamborghini Sián, remove the engine cover and keep the deck.", {}, ("engine cover",)),
    ("A blue Lamborghini Sián with a strengthened chassis and light bluish gray rims.", {27: 1, 297: 71}, ()),
)


def _poses(rows):
    return Counter((p.part, p.color, p.position, p.matrix) for p in rows)


def test_reinforced_lookup_and_retained_exterior():
    assert all(find_vehicle(prompt, None) == BRACED_SIAN for prompt, _, _ in VARIANTS)
    assert find_vehicle("a stock Lamborghini Sián", None) == SIAN
    assert find_vehicle("Aventador with a reinforced chassis", None) is None
    assert find_vehicle(VARIANTS[0][0], BRACED_SIAN.pieces - 1) is None
    rows = load_vehicle(BRACED_SIAN).rows
    stock = load_vehicle(SIAN).rows
    assert not (_poses(stock) - _poses(rows))
    assert _poses(p for p in rows if p.module != "chassis") == _poses(p for p in stock if p.module != "chassis")
    additions = _poses(rows) - _poses(stock)
    positions = {(p.part, *[round(v, 1) for v in p.position]) for p in rows}
    for part, _, (x, y, z), _ in additions:
        assert abs(x) < 1 or (part, round(-x, 1), round(y, 1), round(z, 1)) in positions
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in rows))


def test_reduction_requires_the_matching_full_car_and_budget():
    limit = prompt_parts_limit(RESIZE)
    assert limit == 999
    for example in (BRACED_SIAN, SIAN):
        _, geometry = import_source((VEHICLES / (example.set_id + ".mpd")).read_bytes(), 5000)
        assert sian_for_reduction(RESIZE, limit, geometry) == example
    assert sian_for_reduction("Build a smaller Lamborghini Sián under 1000 pieces", limit) == SIAN
    assert sian_for_reduction("a smaller Mustang", limit) is None
    assert sian_for_reduction("make the wheel smaller", limit, geometry) is None
    assert sian_for_reduction(RESIZE, 30, geometry) is None
    assert sian_for_reduction(RESIZE, None, geometry) is None
    changed = load_vehicle(SIAN).rows.copy()
    changed[0] = replace(changed[0], color=15)
    assert sian_for_reduction(RESIZE, limit, to_ldraw(Build(changed))) is None


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs LDraw parts")
def test_scaled_shell_has_four_wheels_smaller_dimensions_and_replayable_instructions():
    from fable_agent.app import Workbench
    from fable_agent.examples.sian_scale import compact_sian
    from fable_agent.instruction_replay import replay

    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, software_rendering=True, vehicle="road",
                                max_parts=999))
    build = compact_sian(load_vehicle(BRACED_SIAN), bench)
    report = bench.checker.check(build)
    bench.checker.check_chassis_clearance(build, report)
    assert report.ok and report.clearance_unresolved == 0
    assert len(build.placements) < 1000
    assert report.bounds[3] - report.bounds[0] <= 300
    assert report.bounds[5] - report.bounds[2] <= 610
    inventory = Counter((p.part, p.color) for p in build.placements)
    assert inventory["56898", 0] == inventory["56904", 297] == 4
    get_supplier_catalog().validate(inventory)
    text = to_ldraw(build, plan=report.plan)
    assert replay(text, build.placements, report.plan.order, bench.checker.measured_joint_pairs(build.placements))


@pytest.mark.skipif(os.environ.get("PIP_LIVE_VEHICLE") != "1", reason="opt-in billed vehicle trials")
@pytest.mark.parametrize("resize", (False, True), ids=("five-variants", "five-identical-resize-requests"))
def test_live_worker_five_consecutive_sian_builds(resize):
    from src.requests.fableToBricks import FABLE_AGENTS, PIP_AGENT, _run, guided_build_prompt

    donor = (VEHICLES / (BRACED_SIAN.set_id + ".mpd")).read_bytes()
    script, geometry = import_source(donor, 5000)
    rows = load_vehicle(BRACED_SIAN).rows
    trials = [(RESIZE, {}, ())] * 5 if resize else VARIANTS
    for prompt, paint, omit in trials:
        result = _run(prompt if resize else guided_build_prompt(prompt), FABLE_AGENTS[PIP_AGENT],
                      prompt_parts_limit(prompt), None, script if resize else None, os.environ["OPENAI_API_KEY"], None,
                      examples=not resize, example_query=prompt, pip_run=True, edit_source=geometry if resize else None)
        edit = result.vehicle_edit
        assert edit["set"] == BRACED_SIAN.set_id and edit["starter_sha256"] == sha256(donor).hexdigest()
        assert edit["reviewed"] and edit["source_parts"] == len(rows)
        assert "0 !BRICKBUILDER VEHICLE_INSTRUCTIONS_REPLAYED" in result.ldraw
        output = read_source_build(result.ldraw, 5000, instruction_upload=True).placements
        inventory = Counter((p.part, p.color) for p in output)
        get_supplier_catalog().validate(inventory)
        if resize:
            assert edit["scale"] == .4 and len(output) < 1000
            assert inventory["56898", 0] == inventory["56904", 297] == 4
        else:
            expected = [replace(p, color=paint.get(p.color, p.color)) for p in rows if p.module not in omit]
            assert _poses(output) == _poses(expected) != _poses(rows)
