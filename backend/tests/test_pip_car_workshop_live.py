"""Repeat the structurally distinct car trials through the Pip worker with a real provider."""
from collections import Counter
import os

import pytest

from fable_agent.examples.full_vehicle import EXAMPLES, find_vehicle, load_vehicle
from src.utils.pip_source_model import read_source_build
from src.utils.supplier_catalog import get_supplier_catalog


BRIEFS = {
    "a raised three-stud wing with a smooth blade": "1096 30035 4308 4947 6400 6742 7602 7801 8149 8642 8661 8662",
    "a crossbar with two amber warning lights": "1517 3056 4309 4949 6406 6743 7611 8193 8644 8663",
    "a raised engine air intake with a slotted grille": "1631 31027 4838 604 6501 7452 7612 8123 8304 8658 8664",
    "a raised, lidded tool box to carry equipment": "30030 4016 4939 620 6503 7453 7613 7802 8131 8641",
    "the complete roof and its mounting pillars": "10265",
}
CASES = [(f"{number}-1", brief) for brief, numbers in BRIEFS.items() for number in numbers.split()]


def test_trial_matrix_covers_every_catalog_car_once():
    ids = [number for number, _ in CASES]
    assert len(ids) == len(set(ids)) == 44
    assert set(ids) == {e.set_id.removesuffix("-brickwith") for e in EXAMPLES if e.catalog == "Brickwith"}


@pytest.mark.skipif(os.getenv("PIP_LIVE_CAR_FLEET") != "1", reason="opt-in billed Pip fleet trial")
@pytest.mark.parametrize(("set_id", "feature"), CASES, ids=[number for number, _ in CASES])
def test_live_custom_car(set_id, feature):
    from src.requests.fableToBricks import _run
    from src.utils.build_design_guidance import guided_build_prompt
    from src.utils.building_agents import FABLE_AGENTS, PIP_AGENT

    source = load_vehicle(find_vehicle(set_id, None))
    subject = f"{source.example.title} (set {set_id})"
    prompt = f"Customize the {subject}. Add {feature} and keep the chassis and wheels."
    if set_id == "10265-1":
        prompt = f"Make a 1967 Ford Mustang convertible. Remove {feature} and keep the windshield and rear seats."
    elif set_id == "8123-1":
        prompt = f"Build one custom car from {subject}. Keep car-1, remove car-2, and add {feature}."
    result = _run(guided_build_prompt(prompt), FABLE_AGENTS[PIP_AGENT], None, None, None,
                  os.environ["OPENAI_API_KEY"], None, examples=True, example_query=prompt, pip_run=True)
    receipt = result.vehicle_edit
    assert receipt["reviewed"] and receipt["set"] == source.example.set_id and result.preview
    build = read_source_build(result.ldraw, 5000)
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in build.placements))

    def geometry(rows):
        return Counter((p.part, tuple(round(v, 4) for v in (*p.position, *p.matrix))) for p in rows)

    before, after = geometry(source.rows), geometry(build.placements)
    assert sum((before & after).values()) >= 8
    assert sum((before - after).values()) + sum((after - before).values()) >= 2
    assert "0 STEP" in result.ldraw and (build.guide or "VEHICLE_INSTRUCTIONS_REPLAYED" in result.ldraw)
    if "wing" in feature:
        assert any(part in {"63864", "2431", "3069b"} for part, _ in (after - before))
    elif "intake" in feature:
        assert any(part == "2412b" for part, _ in (after - before))
    elif "warning lights" in feature:
        amber = lambda rows: Counter((p.part, p.position) for p in rows if p.color in (46, 57))
        assert sum((amber(build.placements) - amber(source.rows)).values()) >= 2
    elif "roof" in feature:
        assert "roof" in receipt["plan"]["remove_sections"]
