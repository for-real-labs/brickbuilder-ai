"""Historical OMR control and normal retrieval of the catalog-only hardtop."""
import json
import os
import re
from collections import Counter, defaultdict
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from fable_agent.examples.full_vehicle import EXAMPLES, MUSTANG, find_vehicle, load_vehicle
from fable_agent.examples.vehicle_parts import PARTS, pack_vehicle_parts
from fable_agent.ldraw import default_library_dir
from fable_agent.prompts import build_request

FIXTURE = Path(__file__).parent / "fixtures" / "pip-mustang"
PROMPTS = ("red convertible Mustang", "make me a red 1967 Ford Mustang convertible",
           "blue 1967 Mustang convertible with white stripes")


def physical_rows(mpd):
    """Only count physical placements in the main model; expand portable part names to original IDs."""
    aliases = {}
    for part in PARTS.glob("*.dat"):
        match = re.search(r"^0 Name: (.+)$", part.read_text(), re.M)
        if match:
            aliases[part.name] = match[1].lower().replace("\\", "/")
    rows = []
    section, files = "model", 0
    for line in mpd.splitlines():
        if line.lower().startswith("0 file "):
            files += 1
            if files > 1:
                break
        if line.startswith("0 // "):
            section = line[5:]
        fields = line.split(None, 14)
        if len(fields) == 15 and fields[0] == "1":
            ref = fields[-1].lower().replace("\\", "/")
            rows.append((section, aliases.get(ref, ref), int(fields[1]),
                         tuple(map(float, fields[2:14]))))
    return Counter(rows)


def test_replay_saved_experiment_from_full_nested_donor(monkeypatch):
    from fable_agent.kit import to_ldraw

    monkeypatch.setattr("fable_agent.examples.full_vehicle.VEHICLES", FIXTURE)
    source = load_vehicle(replace(MUSTANG, set_id="10265-1", pieces=1357, catalog=None))
    assert len(source.rows) == 1357 and max(map(len, source.paths)) > 2
    plan = json.loads((FIXTURE / "reference-plan.json").read_text())
    build, counts = source.edit(plan, SimpleNamespace(colors=lambda: {4}), None)
    assert counts == {"removed": 67, "recolored": 340, "added": 0}
    packed = pack_vehicle_parts(to_ldraw(build))
    assert "0 FILE bbv-10265-1-40.dat" in packed  # wheel assembly, including tyre
    def poses_by_part(mpd):
        grouped = defaultdict(list)
        for section, part, color, pose in physical_rows(mpd).elements():
            grouped[section, part, color].append(pose)
        return {key: np.array(sorted(poses)) for key, poses in grouped.items()}

    actual, expected = poses_by_part(packed), poses_by_part((FIXTURE / "reference.mpd").read_text())
    assert actual.keys() == expected.keys()
    for key, poses in actual.items():
        assert poses.shape == expected[key].shape
        # LDraw text rounds coordinates after composing the nested source transforms.
        np.testing.assert_allclose(poses[:, :3], expected[key][:, :3], rtol=0, atol=1.1e-5)
        np.testing.assert_allclose(poses[:, 3:], expected[key][:, 3:], rtol=0, atol=1e-7)
    assert pack_vehicle_parts(packed) == packed
    from src.utils.pip_source_model import import_source
    script, geometry = import_source(packed.encode(), 5000)
    assert script.count("place_ldu(") == 1290
    assert Counter(k[:3] for k in physical_rows(geometry).elements()) == Counter(
        k[:3] for k in physical_rows(packed).elements())


def test_lookup_and_actual_source_honor_request_and_limits():
    assert all(find_vehicle(prompt, None) == EXAMPLES[0] for prompt in PROMPTS)
    assert MUSTANG.catalog == "Brickwith"
    assert find_vehicle("blue 10265-1", MUSTANG.pieces) == MUSTANG
    assert find_vehicle("red convertible Mustang", MUSTANG.pieces - 1) is None
    assert find_vehicle("red 2020 Mustang", None) is None
    assert find_vehicle("a P-51 Mustang fighter", None) is None
    assert find_vehicle("a garage with a Mustang", None) is None
    beetle = find_vehicle("a yellow VW Beetle", None)
    assert len(load_vehicle(beetle).rows) == beetle.pieces
    assert "Part limit" not in build_request("car", has_reference=False, max_parts=None)
    assert "70 parts" in build_request("car", has_reference=False, max_parts=70)


def test_edits_use_original_ids_and_descendants():
    donor = load_vehicle(EXAMPLES[0])
    palette = SimpleNamespace(colors=lambda: {1, 4})
    base = {"reason": "Paint the body blue", "colors": {"272": 1}, "remove_sections": [], "remove_ids": []}
    build, counts = donor.edit(base, palette, None)
    assert counts["recolored"] > 340
    assert build.placements == [replace(p, color=1 if p.color == 272 else p.color) for p in donor.rows]
    for change in ({"remove_ids": [-1]}, {"remove_ids": [True]}, {"remove_sections": ["whole car"]},
                   {"colors": {"272": 16}}, {"add": None}):
        with pytest.raises(ValueError):
            donor.edit({**base, **change}, palette, None)
    with pytest.raises(ValueError, match="limit"):
        donor.edit(base, palette, 1000)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_complete_catalog_hardtop_replays_as_registered():
    from fable_agent.app import Workbench
    from fable_agent.examples.vehicle_workshop import workshop
    from fable_agent.vehicle_models import MODELS
    from src.utils.supplier_catalog import get_supplier_catalog

    assert all("mustang" not in model.title.lower() for model in MODELS)
    donor = load_vehicle(MUSTANG)
    original = workshop(MUSTANG.set_id)["model"]
    assert [(p.part, p.color, p.position, p.matrix) for p in donor.rows] == [
        (p.part, p.color, p.position, p.matrix) for p in original.placements]
    detachable = donor.removals({"remove_ids": [], "remove_sections": ["roof"]})
    assert len(detachable) == 49
    assert sum(donor.rows[i].module == "rear glass" for i in detachable) == 2
    assert all("windshield" not in donor.paths[i] for i in detachable)
    inventory = Counter((p.part, p.color) for p in original.placements)
    get_supplier_catalog().validate(inventory)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road",
                                max_parts=1500, software_rendering=True))
    report = bench.checker.check(original)
    assert report.ok, report.errors
    assert report.plan.source == original.guide.text
    assert (report.parts, report.lots, report.plan.step_count, report.plan.motions) == (1381, 338, 1463, 1481)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_current_revision_edit_and_stocked_body_colors():
    from fable_agent.app import Workbench
    from fable_agent.examples.vehicle_workshop import apply_workshop_plan, match_revision, section_removal_query, workshop
    from src.utils.supplier_catalog import get_supplier_catalog

    assert not section_removal_query("remove the rear seat and install a roll bar")
    assert section_removal_query("make it a two seater and remove the raised hood scoop")
    donor = load_vehicle(EXAMPLES[0])
    rules = workshop(donor.example.set_id)
    bench = Workbench.open(dict(pip_recovery=True, vehicle="road", max_parts=5000, software_rendering=True))
    mount = next(iter(rules["required_mounts"].values()))
    base = {"reason": "Red convertible", "colors": {"272": 4},
            "remove_sections": ["roof"], "remove_ids": [mount], "add": []}
    blueplan = {**base, "colors": {"272": 1}}
    blue, edits, original = apply_workshop_plan(donor, rules, blueplan, None, bench, None, PROMPTS[2])
    assert edits["removed"] == 49 and edits["recolored"] == 331 and len(blue.placements) == 1332
    assert original[mount][1].part == "33909" and edits["retained_stock_mounts"] == [mount]
    parts = Counter((p.part, p.color) for p in blue.placements)
    get_supplier_catalog().validate(parts)
    body = Counter(p.color for parent, p in original.values() if donor.rows[parent].color == 272)
    assert body[1] == 331 and sum(body.values()) >= 339
    assert "red Plate 2 x 2 Corner" not in blue.guide.text
    with pytest.raises(ValueError, match="hardtop"):
        apply_workshop_plan(donor, rules, {**blueplan, "remove_sections": []}, None, bench, None, PROMPTS[2])
    with pytest.raises(ValueError, match="body paint"):
        apply_workshop_plan(donor, rules, base, None, bench, None, PROMPTS[2])
    revision = match_revision(blue.guide.text, donor, rules)
    assert revision is not None and len(revision) == len(blue.placements)
    plan = {"remove_sections": ["seat rear", "cowl hood air intake"], "remove_ids": [],
            "add": [], "colors": {}, "reason": "Remove rear seating and the raised scoop"}
    edited, stats, rows = apply_workshop_plan(donor, rules, plan, revision, bench, None, "")
    assert stats["removed"] == 39
    retained = {uid: row for uid, row in revision.items()
                if not set(donor.paths[row[0]]).intersection(plan["remove_sections"])}
    assert rows.keys() == retained.keys()
    changed = [uid for uid in rows if rows[uid] != retained[uid]]
    assert set(changed) == {i for pair in rules["flat_panel"]["edges"] for i in pair}
    assert all(rows[i][1].part == "69729" and rows[i][1].color == retained[i][1].color for i in changed)
    assert match_revision(edited.guide.text, donor, rules) is not None
    assert sum(donor.rows[i].module == "seats" for i, _ in rows.values()) == 52
    assert edited.guide.matches(edited.placements) and len(edited.guide.operations) < len(blue.guide.operations)


@pytest.mark.skipif(os.environ.get("PIP_LIVE_VEHICLE") != "1", reason="opt-in billed generation")
@pytest.mark.parametrize("prompt", PROMPTS)
def test_live_worker_converts_catalog_hardtop_and_replays_orderable_export(prompt):
    from src.requests.fableToBricks import _run
    from src.utils.build_design_guidance import guided_build_prompt
    from src.utils.building_agents import FABLE_AGENTS, PIP_AGENT
    from src.utils.pip_source_model import read_source_build
    from src.utils.supplier_catalog import get_supplier_catalog
    calls = []
    def event(kind, data):
        if kind in ("turn", "example_query"):
            calls.append(data["usage"])
    result = _run(guided_build_prompt(prompt), FABLE_AGENTS[PIP_AGENT], None, None, None,
                  os.environ["OPENAI_API_KEY"], event, examples=True, example_query=prompt,
                  pip_run=True, image_example_query=True)
    assert 0 < sum(Decimal(c["estimated_cost_usd"]) for c in calls) <= Decimal(".40")
    assert result.vehicle_edit["source"] == "Brickwith hardtop"
    assert result.vehicle_edit["set"] == MUSTANG.set_id and result.vehicle_edit["source_parts"] == MUSTANG.pieces
    assert "roof" in result.vehicle_edit["plan"]["remove_sections"]
    build = read_source_build(result.ldraw, 5000)
    assert build.guide and len(build.placements) > 1250
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in build.placements))
