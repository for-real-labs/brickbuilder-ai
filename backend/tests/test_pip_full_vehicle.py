"""Production vehicle lookup and isolated physical regressions against historical examples."""
import os
from decimal import Decimal
from hashlib import sha256

import json
import re
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from pip_agent.examples.full_vehicle import (
    BRACED_SIAN, MUSTANG, SIAN, VehicleExample, catalog_vehicles, find_vehicle, load_vehicle, vehicle_candidates,
)
from pip_agent.examples.vehicle_parts import PARTS, pack_vehicle_parts
from pip_agent.ldraw import default_library_dir
from pip_agent.prompts import build_request

FIXTURE = Path(__file__).parent / "fixtures" / "pip-mustang"
BUGGY = VehicleExample("1096-1", "Race Buggy", ("dune buggy",), 19, catalog="Brickwith")
BLUE_RACER = VehicleExample("4309-1", "Blue Racer", (), 31, catalog="Brickwith")
MIDNIGHT = VehicleExample("8149-1", "Midnight Streak", (), 42, catalog="Brickwith")
PROMPTS = ("red convertible Mustang", "make me a red 1967 Ford Mustang convertible",
           "blue 1967 Mustang convertible with white stripes")


@pytest.fixture
def vehicle_fixtures(monkeypatch):
    from pip_agent import vehicle_edit
    from pip_agent.examples import full_vehicle, vehicle_accessories, vehicle_workshop

    cars = FIXTURE.parent / "pip-car-regressions"
    monkeypatch.setattr(full_vehicle, "VEHICLES", cars)
    monkeypatch.setattr(vehicle_accessories, "VEHICLES", cars)
    monkeypatch.setattr(vehicle_edit, "VEHICLES", cars)
    monkeypatch.setattr(vehicle_workshop, "VEHICLES", FIXTURE)
    caches = (full_vehicle.load_vehicle, vehicle_accessories._catalog, vehicle_workshop.workshop)
    for cache in caches:
        cache.cache_clear()
    yield
    for cache in caches:
        cache.cache_clear()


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
    from pip_agent.kit import to_ldraw

    monkeypatch.setattr("pip_agent.examples.full_vehicle.VEHICLES", FIXTURE)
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
    assert all(find_vehicle(prompt, None) == MUSTANG for prompt in PROMPTS)
    assert MUSTANG.catalog == "Brickwith"
    assert find_vehicle("blue 10265-1", MUSTANG.pieces) == MUSTANG
    assert find_vehicle("red convertible Mustang", MUSTANG.pieces - 1) is None
    assert find_vehicle("red 2020 Mustang", None) is None
    assert find_vehicle("a P-51 Mustang fighter", None) is None
    assert find_vehicle("a garage with a Mustang", None) is None
    assert find_vehicle("a yellow VW Beetle", 100) is None
    assert find_vehicle("a garage with a VW Beetle", None) is None
    beetle = find_vehicle("a yellow VW Beetle", None)
    assert len(load_vehicle(beetle).rows) == beetle.pieces
    assert "Part limit" not in build_request("car", has_reference=False, max_parts=None)
    assert "70 parts" in build_request("car", has_reference=False, max_parts=70)


def test_edits_use_original_ids_and_descendants(vehicle_fixtures):
    donor = load_vehicle(MUSTANG)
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
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_workshop import workshop
    from pip_agent.vehicle_models import MODELS
    from src.utils.supplier_catalog import get_supplier_catalog

    assert all("mustang" not in model.title.lower() for model in MODELS)
    donor = load_vehicle(MUSTANG)
    rules = workshop(MUSTANG.set_id)
    assert rules["convertible_trim"] == [890, 893, 894, 897, 898, 1113]
    original = rules["model"]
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
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_workshop import apply_workshop_plan, match_revision, section_removal_query, workshop
    from src.utils.supplier_catalog import get_supplier_catalog

    assert not section_removal_query("remove the rear seat and install a roll bar")
    assert section_removal_query("make it a two seater and remove the raised hood scoop")
    donor = load_vehicle(MUSTANG)
    rules = workshop(donor.example.set_id)
    bench = Workbench.open(dict(pip_recovery=True, vehicle="road", max_parts=5000, software_rendering=True))
    mount, = rules["required_mounts"]["1113"]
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


def test_experiment_sources_are_absent_from_both_production_libraries():
    from pip_agent.examples import LIBRARY, entries
    from pip_agent.examples.full_vehicle import VEHICLES

    exclusions = Path(__file__).resolve().parents[1] / "scripts/omr-excluded-examples.txt"
    folders = set(exclusions.read_text().splitlines())
    ids = {folder.split("-1", 1)[0] + "-1" for folder in folders}
    assert len(ids) == 44
    assert find_vehicle("Customize set 10265-1", None) == MUSTANG
    assert all(find_vehicle(f"Customize set {set_id}", None) is None for set_id in ids - {"10265-1"})
    assert folders.isdisjoint(entry.set for entry in entries())
    assert not any((LIBRARY / folder).exists() for folder in folders)
    assert {p.name for p in VEHICLES.glob("*.mpd") if p.name.split("-1", 1)[0] + "-1" in ids} == {MUSTANG.set_id + ".mpd"}
    assert find_vehicle("a dune buggy with a light bar", None) is None
    assert find_vehicle("a Le Mans prototype", None) is None


APPROVED_VEHICLES = {
    "10151-1", "8302-1",
    "10220-1", "10242-1", "10248-1", "2556-1", "30192-1", "31070-1", "41999-1",
    "40448-1", "4896-1", "5563-1", "5767-1", "75870-1", "75892-1", "8156-1", "8159-1", "8169-1",
}


def test_curated_vehicle_selection():
    assert {car.set_id.removesuffix("-brickwith") for car in catalog_vehicles()} == APPROVED_VEHICLES
    assert find_vehicle("Customize the Racers Ferrari F40", None).set_id == "30192-1-brickwith"
    assert find_vehicle("Repaint the Creator Expert F40", None).set_id == "10248-1-brickwith"
    assert find_vehicle("Build a Grand Prix Racer", None) is None
    assert find_vehicle("Build a Ferrari 458 Italia", None) is None


@pytest.mark.parametrize("query", [
    "red convertible car",
    "Can you make me a red convertible car under 500 pieces?",
    "red convertible car with less than 500 pieces",
    "Build a Vintage Car",
    "Repaint set 40448-1 blue",
])
def test_vintage_car_selects_the_approved_starting_model(query):
    source = find_vehicle(query, 183)
    assert source.open_top and source.set_id == "40448-1-brickwith"
    assert find_vehicle(query, 182) is None


def test_vintage_car_descriptive_alias_respects_other_subjects_and_models():
    assert find_vehicle("red convertible car like a Mustang", None) == MUSTANG
    assert find_vehicle("a diorama containing a red convertible car", None) is None
    assert find_vehicle("modern red convertible car", None) is None


@pytest.mark.parametrize(("prompt", "expected_set", "tire", "rim", "wheel_counts"), [
    ("Repaint Blue Fury white", "10151-1", "56898", "56904", [2, 4]),
    ("Add a vented intake to the Rod Rider", "8302-1", "30028b", "4624", [2]),
])
def test_hot_rods_keep_their_mounted_tires(prompt, expected_set, tire, rim, wheel_counts):
    car = find_vehicle(prompt, None)
    assert car.set_id == f"{expected_set}-brickwith"
    rows = load_vehicle(car).rows
    tires = [row for row in rows if row.part == tire]
    rims = {row.position for row in rows if row.part == rim}
    assert all(row.position in rims for row in tires)
    by_axle = Counter(round(row.position[2]) for row in tires)
    assert sorted(by_axle.values()) == wheel_counts


@pytest.mark.parametrize("example", catalog_vehicles(), ids=lambda car: car.set_id)
def test_curated_car_loads_edits_and_exports_with_stock_and_credit(example):
    from pip_agent.kit import to_ldraw
    from src.utils.supplier_catalog import get_supplier_catalog

    assert find_vehicle(example.title, example.pieces) == example
    assert find_vehicle(example.set_id, example.pieces - 1) is None
    source = load_vehicle(example)
    plan = dict(reason="Keep the original bodywork", colors={}, remove_sections=[], remove_ids=[])
    build, _ = source.edit(plan, SimpleNamespace(colors=lambda: {0}), example.pieces)
    assert len(build.placements) == example.pieces
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in build.placements))
    model = to_ldraw(build)
    assert source.credit and source.credit in model
    notice = "Licensed under CC BY 4.0" if example.set_id.split("-")[0] in {"2556", "5563", "10151"} else "CCAL version 2.0"
    assert notice in model


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_curated_fittings_use_studs_on_the_registered_exports():
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_accessories import workshop_options

    bench = Workbench.open(dict(software_rendering=True))
    for car in catalog_vehicles():
        options = workshop_options(load_vehicle(car), bench)
        assert bool(options) == (car.set_id not in {"10242-1-brickwith", "40448-1-brickwith", "8169-1-brickwith"})


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
@pytest.mark.parametrize("query,limit", [
    ("red convertible car", None),
    ("red convertible car with less than 500 pieces", 499),
])
def test_pip_publishes_the_approved_red_convertible_without_changing_placements(tmp_path, query, limit):
    from pip_agent.app import Options, Workbench, start_build
    from pip_agent.examples import load
    from pip_agent.pip_routing import SOL
    from pip_agent.sandbox import execute_script
    from pip_agent.kit import Kit
    from pip_agent_support import FakeClient, FakeRenderer, reply
    from src.utils.pip_source_model import read_source_build
    from src.utils.prompt_parts_limit import prompt_parts_limit

    assert prompt_parts_limit(query) == limit
    plan = dict(reason="The approved donor already matches the brief.", colors={}, remove_sections=[], remove_ids=[], add=[])
    client = FakeClient([reply({"type": "text", "text": json.dumps(message)})
                         for message in (plan, {"confirm": True})])
    client.model = SOL
    options = Options(model=SOL, method="lean-v2", pip_recovery=True, examples=True, max_parts=limit)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road"), renderer=FakeRenderer())
    result = start_build(query, tmp_path, options, client=client, workbench=bench)

    assert result.status == "published"
    assert result.published["vehicle_start"] == "40448-1-brickwith"
    text = (tmp_path / result.published["path"] / "model.ldr").read_text()
    assert "VEHICLE_INSTRUCTIONS_REPLAYED" in text and "Orion Pobursky [OrionP]" in text
    output = read_source_build(text, 183, instruction_upload=True)
    source = load_vehicle(find_vehicle(query, 183))
    assert Counter(output.placements) == Counter(source.rows)

    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    execute_script(load("40448-1/brickwith").script, kit)

    def poses(placements):
        return Counter((p.part, p.color, tuple(round(value, 6) for value in (*p.position, *p.matrix)))
                       for p in placements)

    assert poses(output.placements) == poses(kit.build.placements)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_pip_publishes_painted_curated_car_and_replays_instructions(tmp_path):
    from pip_agent.app import Options, Workbench, start_build
    from pip_agent.pip_routing import SOL
    from pip_agent_support import FakeClient, FakeRenderer, reply
    from src.utils.pip_source_model import read_source_build

    query = "Repaint the Racers Ferrari F40 from red to blue"
    plan = dict(reason="Blue bodywork", colors={}, remove_sections=[], remove_ids=[], add=[],
                paintwork={"from": "red", "to": "blue"})
    client = FakeClient([reply({"type": "text", "text": json.dumps(message)}) for message in (plan, {"confirm": True})])
    client.model = SOL
    options = Options(model=SOL, method="lean-v2", pip_recovery=True, examples=True, max_parts=None)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road"), renderer=FakeRenderer())
    result = start_build(query, tmp_path, options, client=client, workbench=bench)

    assert result.status == "published"
    edit = result.published["vehicle_edit"]
    assert edit["set"] == "30192-1-brickwith" and edit["changes"]["recolored"] > 0
    text = (tmp_path / result.published["path"] / "model.ldr").read_text()
    assert "VEHICLE_INSTRUCTIONS_REPLAYED" in text
    source = load_vehicle(find_vehicle(query, None))
    output = read_source_build(text, 5000, instruction_upload=True)
    assert Counter((p.part, p.position, p.matrix) for p in output.placements) == Counter(
        (p.part, p.position, p.matrix) for p in source.rows)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_truncated_vehicle_plan_recovers_with_checked_skull_grille(tmp_path):
    from pip_agent.app import Options, Workbench, start_build
    from pip_agent.pip_routing import SOL
    from pip_agent_support import FakeClient, FakeRenderer, reply
    from src.utils.pip_source_model import read_source_build
    from src.utils.supplier_catalog import get_supplier_catalog

    prompt = "Build a blue Rod Rider with a skull grille, silver stacks and side exhausts"
    plan = dict(reason="Fit the skull grille and stacks", fitting="1", colors={}, remove_sections=[], remove_ids=[])
    client = FakeClient([
        reply({"type": "text", "text": '{"add": ['}, stop_reason="max_tokens"),
        reply({"type": "text", "text": json.dumps(plan)}),
        reply({"type": "text", "text": '{"confirm": true}'}),
    ])
    client.model = SOL
    options = Options(model=SOL, method="lean-v2", pip_recovery=True, examples=True)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road"), renderer=FakeRenderer())
    result = start_build(prompt, tmp_path, options, client=client, workbench=bench)
    assert result.status == "published" and result.published["vehicle_edit"]["reviewed"]
    assert client.requests[1]["max_tokens"] > client.requests[0]["max_tokens"]
    text = (tmp_path / result.published["path"] / "model.ldr").read_text()
    pieces = read_source_build(text, 5000, instruction_upload=True).placements
    parts = Counter((p.part, p.color) for p in pieces)
    assert len(pieces) == 57 and parts["15208", 179] == 1 and parts["98138", 0] == 2
    assert parts["3062b", 179] == 6 and parts["61072", 179] == 2 and parts["4624", 14] == 4
    assert "VEHICLE_INSTRUCTIONS_REPLAYED" in text and "Sirio" in text
    get_supplier_catalog().validate(parts)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_hot_rider_photo_customizes_the_model_team_hot_rod(tmp_path):
    from PIL import Image
    from pip_agent.app import Options, Workbench, start_build
    from pip_agent.pip_routing import SOL
    from pip_agent_support import FakeClient, FakeRenderer, reply
    from src.utils.pip_source_model import read_source_build
    from src.utils.supplier_catalog import get_supplier_catalog

    prompt = "Make a hot rider car that looks like this model"
    photo = tmp_path / "hot-rod.jpg"
    Image.new("RGB", (32, 32)).save(photo)
    caption = "Blue chopped coupe with a skull grille and gold wheels, similar to the smaller Rod Rider."
    plan = dict(reason="Fit the skull coupe bodywork", fitting="1", colors={}, remove_sections=[], remove_ids=[])
    client = FakeClient([reply({"type": "text", "text": text}) for text in
                         (caption, json.dumps(plan), '{"confirm":true}')])
    client.model = SOL
    options = Options(model=SOL, method="lean-v2", pip_recovery=True, examples=True,
                      example_query=prompt, image_example_query=True)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road"), renderer=FakeRenderer())
    run = start_build(prompt, tmp_path / "session", options, reference=photo, client=client, workbench=bench)
    assert run.status == "published"
    edit = run.published["vehicle_edit"]
    assert edit["set"] == "10151-1-brickwith" and edit["source_parts"] == 415 and edit["reviewed"]
    text = (tmp_path / "session" / run.published["path"] / "model.ldr").read_text()
    pieces = read_source_build(text, 5000, instruction_upload=True).placements
    parts = Counter((p.part, p.color) for p in pieces)
    assert parts["56904", 297] == 6 and parts["56898", 0] == 6
    assert parts["3062b", 179] == 8 and parts["15208", 179] == 2 and parts["41539", 1] == 1
    assert "VEHICLE_INSTRUCTIONS_REPLAYED" in text and "KnightOfTarenta" in text
    get_supplier_catalog().validate(parts)


def test_bodywork_changes_only_eligible_stocked_opaque_parts():
    from pip_agent.kit import Build, Placement
    from pip_agent.vehicle_edit import paint_bodywork

    colors = {1: SimpleNamespace(name="Blue", transparent=False),
              4: SimpleNamespace(name="Red", transparent=False),
              40: SimpleNamespace(name="Trans_Black", transparent=True)}
    molds = {"3024": "Plate 1 x 1", "111": "Tile 1 x 1", "222": "Wheel Rim", "333": "Windscreen"}
    bench = SimpleNamespace(library=SimpleNamespace(colors=lambda: colors, description=molds.__getitem__),
                            palette=SimpleNamespace(allows=lambda part, color: part != "111"))
    rows = [Placement(part, 4, (i * 20, 0, 0), tuple(np.eye(3).flat), "body") for i, part in enumerate(molds)]
    original = Build(rows, credits={"original builder"})
    result, count = paint_bodywork(original, {"from": "red", "to": "blue"}, bench)
    assert count == 1 and result.placements == [replace(rows[0], color=1), *rows[1:]]
    assert original.placements == rows and result.credits == original.credits
    for invalid in ({"from": 4, "to": 40}, {"from": 4, "to": True}, {"from": 4, "to": 16},
                    {"from": 4, "to": 4}, {"from": 4}, {"from": 1, "to": 4}):
        with pytest.raises(ValueError):
            paint_bodywork(original, invalid, bench)


def test_structural_edit_intent_accepts_explicit_paint_only():
    from pip_agent.vehicle_edit import _structural_request

    assert _structural_request("Make a custom support vehicle with a storage box")
    assert _structural_request("Paint it and add a rear wing")
    assert _structural_request("Remove the old wheels")
    assert not _structural_request("Repaint the wing blue")
    assert _structural_request("red convertible car")
    assert not _structural_request("red convertible car", open_top=True)
    assert _structural_request("red convertible car with a rear wing", open_top=True)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_fleet_fittings_use_real_donor_studs_and_stock_parts(vehicle_fixtures):
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_accessories import workshop_options
    from src.utils.supplier_catalog import get_supplier_catalog

    bench = Workbench.open(dict(software_rendering=True))
    catalog = get_supplier_catalog()
    for car in (BUGGY, MIDNIGHT, BLUE_RACER):
        source = load_vehicle(car)
        fittings = workshop_options(source, bench)
        assert fittings, car.set_id
        for fitting in fittings.values():
            plan = dict(reason="Fit vehicle bodywork", remove_sections=[], remove_ids=[], colors={}, add=[])
            build, changes = source.edit(fitting.apply(source, plan), bench.library, None)
            catalog.validate(Counter((p.part, p.color) for p in build.placements))
            assert changes["added"] >= 2 and changes["recolored"] == 0
            with pytest.raises(ValueError, match="support was removed"):
                fitting.apply(source, {**plan, "remove_ids": [fitting.support]})


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_centered_wing_and_raked_body_clearance(vehicle_fixtures):
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_accessories import workshop_options
    from pip_agent.kit import Build

    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road", software_rendering=True))
    source = load_vehicle(MIDNIGHT)
    fit = next(f for f in workshop_options(source, bench).values() if f.jumper)
    plan = dict(reason="Centered race wing", colors={}, remove_sections=[], remove_ids=[], add=[])
    build, _ = source.edit(fit.apply(source, plan), bench.library, None)
    assert any(p.part == "15573" for p in build.placements)
    assert abs(build.placements[-1].position[0]) < .01
    assert bench.checker.check(build).ok

    source = load_vehicle(BLUE_RACER)
    raked = Build(source.rows)
    good = bench.checker.check(raked)
    bench.checker.check_chassis_clearance(raked, good)
    assert good.ok and good.size[1] > 0
    assert any("chassis-aligned" in n for n in good.notes)
    # Two identical body plates occupy the same volume even when the entire car is pitched.
    plate = next(p for p in source.rows if p.part == "3022")
    bad = Build([*source.rows, plate])
    report = bench.checker.check(bad)
    bench.checker.check_chassis_clearance(bad, report)
    assert any(e.kind == "overlap" for e in report.errors)


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_freeform_slope_feedback_measures_underside_from_part_origin(vehicle_fixtures):
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_accessories import seating_feedback
    from pip_agent.kit import IDENTITY

    source = load_vehicle(BUGGY)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road", software_rendering=True))
    slope = dict(part="15068", c=14, xyz=[0, -32, 40], mat=IDENTITY)
    plan = dict(reason="Lower the rear body", colors={}, remove_ids=[15, 16, 18], remove_sections=[], add=[slope])
    floating, _ = source.edit(plan, bench.library, None)
    assert not bench.checker.check(floating).ok
    feedback = seating_feedback(floating, bench)
    assert "underside Y=0" in feedback and "XYZ [0.0, -16.0, 40.0]" in feedback
    seated, _ = source.edit({**plan, "add": [{**slope, "xyz": [0, -16, 40]}]}, bench.library, None)
    assert bench.checker.check(seated).ok


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_last_physical_correction_gets_a_separate_visual_review(tmp_path, vehicle_fixtures, monkeypatch):
    monkeypatch.setattr("pip_agent.examples.full_vehicle.EXAMPLES", (BUGGY,))
    from pip_agent.app import Options, Workbench, start_build
    from pip_agent.pip_routing import SOL
    from pip_agent_support import FakeClient, FakeRenderer, reply

    def response(value):
        return reply({"type": "text", "text": json.dumps(value)})

    proposal = dict(reason="Mount a raised wing", remove_sections=[], remove_ids=[], colors={}, add=[])
    client = FakeClient([response(proposal) for _ in range(4)] +
                        [response({**proposal, "fitting": "0"}), response({"confirm": True})])
    client.model = SOL
    prompt = "Give the dune buggy a custom race wing"
    options = Options(model=SOL, method="lean-v2", pip_recovery=True, examples=True,
                      max_parts=None, example_query=prompt)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road"), renderer=FakeRenderer())
    run = start_build(prompt, tmp_path / "run", options, client=client, workbench=bench)
    assert run.status == "published" and run.published["vehicle_edit"]["reviewed"]
    assert run.steps == 6


def test_retained_mounts_prefer_an_installed_bracket_and_ignore_removed_members():
    from pip_agent.examples.vehicle_workshop import retained_mounts

    mounts = {"1": [2, 3], "2": [4]}
    assert retained_mounts(mounts, {2, 4}) == set()  # bracket 3 is installed
    assert retained_mounts(mounts, {1, 2, 3, 4}) == set()
    assert retained_mounts(mounts, {2, 3, 4}) == {2, 4}


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
def test_convertible_trim_cut_preserves_rear_brick_installation():
    from pip_agent.app import Workbench
    from pip_agent.examples.vehicle_workshop import apply_workshop_plan, workshop
    from src.utils.supplier_catalog import get_supplier_catalog

    source = load_vehicle(MUSTANG)
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, vehicle="road", software_rendering=True))
    plan = {"reason": "Remove the roof and exposed catches", "colors": {"272": 4},
            "remove_sections": ["roof"], "remove_ids": [859, 860, 862, 890, 1095, 1113], "add": []}
    car, edits, rows = apply_workshop_plan(source, workshop(MUSTANG.set_id), plan, None, bench, None,
                                           "A red Mustang convertible")
    assert edits["retained_stock_mounts"] == [859, 862]
    assert len(car.placements) == 1328 and all("roof" not in source.paths[i] for i in rows)
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in car.placements))
    report = bench.checker.check(car)
    assert report.ok, report.errors
    assert report.plan.source == car.guide.text


@pytest.mark.skipif(os.environ.get("PIP_LIVE_VEHICLE") != "1", reason="opt-in billed generation")
@pytest.mark.parametrize("prompt", PROMPTS)
def test_live_worker_converts_catalog_hardtop_and_replays_orderable_export(prompt):
    from src.requests.pipToBricks import _run
    from src.utils.build_design_guidance import guided_build_prompt
    from src.utils.building_agents import PIP_CONFIGS, PIP_AGENT
    from src.utils.pip_source_model import read_source_build
    from src.utils.supplier_catalog import get_supplier_catalog
    calls = []
    def event(kind, data):
        if kind in ("turn", "example_query"):
            calls.append(data["usage"])
    result = _run(guided_build_prompt(prompt), PIP_CONFIGS[PIP_AGENT], None, None, None,
                  os.environ["OPENAI_API_KEY"], event, examples=True, example_query=prompt,
                  pip_run=True, image_example_query=True)
    assert 0 < sum(Decimal(c["estimated_cost_usd"]) for c in calls) <= Decimal(".40")
    assert result.vehicle_edit["source"] == "Brickwith hardtop"
    assert result.vehicle_edit["set"] == MUSTANG.set_id and result.vehicle_edit["source_parts"] == MUSTANG.pieces
    assert "roof" in result.vehicle_edit["plan"]["remove_sections"]
    build = read_source_build(result.ldraw, 5000)
    assert build.guide and len(build.placements) > 1250
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in build.placements))


SIAN_REQUESTS = (
    ("Build a Lamborghini Sián FKP 37 in its original lime finish with gold rims.", {}, ()),
    ("For set 42115, switch the four gold rims to light bluish gray and keep the original lime body.",
     {297: 71}, ()),
    ("Make me a red Lamborghini Sian with the original gold wheels.", {27: 4}, ()),
    ("Build a Sián FKP 37 with the engine cover removed. Keep the rear deck and lime body in place.",
     {}, ("engine cover",)),
    ("Build a Lamborghini Sián FKP 37 without the two side mirrors. Keep the rest of the car stock.",
     {}, ("mirrors",)),
    ("A blue FKP 37 with light bluish gray wheel rims, please.", {27: 1, 297: 71}, ()),
)


def test_sian_lookup_and_brickwith_inventory():
    from src.utils.supplier_catalog import get_supplier_catalog

    for prompt, _, _ in SIAN_REQUESTS:
        assert find_vehicle(prompt, SIAN.pieces) == SIAN
    assert find_vehicle("Build set 42115", None) == SIAN
    reinforced = "Build a Sián with a reinforced chassis"
    assert find_vehicle(reinforced, None) == BRACED_SIAN
    assert BRACED_SIAN in vehicle_candidates(reinforced, BRACED_SIAN.pieces)
    assert SIAN not in vehicle_candidates(reinforced, BRACED_SIAN.pieces)
    assert find_vehicle(reinforced, BRACED_SIAN.pieces - 1) is None
    assert find_vehicle("Lamborghini Sián", SIAN.pieces - 1) is None
    assert find_vehicle("Lamborghini Countach", None) is None
    assert find_vehicle("A showroom for a Sián", None) is None
    assert find_vehicle("1967 Ford Mustang", None) == MUSTANG
    source = load_vehicle(SIAN)
    assert {"bonnet", "dashboard", "engine cover", "mirrors", "seats", "wheels"} <= source.sections
    assert len(source.rows) == SIAN.pieces
    # The four OMR wheel arches and the paired bonnet fairings locate the original exterior.
    arches = {p.position for p in source.rows if p.part == "24118" and p.color == 27}
    assert arches == {(x, -120, z) for x in (-300, 300) for z in (-800, -20)}
    bonnet = sorted((p.part, p.position) for p in source.rows if p.part in {"67142", "68196"})
    assert [p for p, _ in bonnet] == ["67142", "67142", "68196", "68196"]
    np.testing.assert_allclose([pos for _, pos in bonnet], [
        (-100, -146.88, -1015.32), (120, -146.88, -1015.32),
        (-120, -146.97, -1015.38), (100, -146.97, -1015.38),
    ], atol=0.01)
    get_supplier_catalog().validate(Counter((p.part, p.color) for p in source.rows))


@pytest.mark.skipif(not (default_library_dir() / "LDConfig.ldr").is_file(), reason="needs an LDraw parts library")
@pytest.mark.parametrize("example", (SIAN, BRACED_SIAN), ids=("published", "reinforced"))
def test_registered_sian_passes_road_checks_and_replays_stored_steps(example):
    from pip_agent.app import Workbench
    from pip_agent.examples.full_vehicle import VEHICLES
    from pip_agent.instruction_replay import replay
    from pip_agent.kit import Build

    rows = load_vehicle(example).rows
    bench = Workbench.open(dict(assembly_rules=True, pip_recovery=True, software_rendering=True,
                                vehicle="road", max_parts=None))
    build = Build(rows)
    report = bench.checker.check(build)
    bench.checker.check_chassis_clearance(build, report)
    assert report.ok, report.errors
    assert report.clearance_unresolved == 0
    asset = (VEHICLES / (example.set_id + ".mpd")).read_text(encoding="utf-8")
    assert replay(asset, rows, range(len(rows)), bench.checker.measured_joint_pairs(rows)) == asset.count("0 STEP")


@pytest.mark.skipif(os.environ.get("PIP_LIVE_VEHICLE") != "1", reason="opt-in billed generation")
def test_live_worker_recreates_stock_sian_then_generates_five_consecutive_variations():
    from pip_agent.examples.full_vehicle import VEHICLES
    from src.requests.pipToBricks import _run
    from src.utils.build_design_guidance import guided_build_prompt
    from src.utils.building_agents import PIP_CONFIGS, PIP_AGENT
    from src.utils.pip_source_model import read_source_build
    from src.utils.supplier_catalog import get_supplier_catalog

    source = load_vehicle(SIAN)
    digest = sha256((VEHICLES / (SIAN.set_id + ".mpd")).read_bytes()).hexdigest()
    stock = Counter((p.part, p.color, p.position, p.matrix) for p in source.rows)
    for prompt, paint, omit in SIAN_REQUESTS:
        result = _run(guided_build_prompt(prompt), PIP_CONFIGS[PIP_AGENT], None, None, None,
                      os.environ["OPENAI_API_KEY"], None, examples=True, example_query=prompt,
                      pip_run=True, image_example_query=True)
        edit = result.vehicle_edit
        assert edit["set"] == SIAN.set_id and edit["starter_sha256"] == digest and edit["reviewed"], prompt
        assert "0 !BRICKBUILDER VEHICLE_INSTRUCTIONS_REPLAYED" in result.ldraw
        rows = read_source_build(result.ldraw, 5000, instruction_upload=True).placements
        expected = Counter((p.part, paint.get(p.color, p.color), p.position, p.matrix)
                           for p in source.rows if p.module not in omit)
        exported = Counter((p.part, p.color, p.position, p.matrix) for p in rows)
        assert exported == expected, prompt
        assert (exported != stock) == bool(paint or omit), prompt
        get_supplier_catalog().validate(Counter((p.part, p.color) for p in rows))


def test_registered_mounts_survive_repaints_but_not_moved_or_replaced_parts():
    from pip_agent.examples.vehicle_joints import retained_mounts

    rows = list(load_vehicle(MUSTANG).rows)
    rows[0] = replace(rows[0], color=4)
    assert (0, 1) in retained_mounts(rows)
    original = rows[0]
    rows[0] = replace(original, position=(10000, 0, 0))
    assert (0, 1) not in retained_mounts(rows)
    rows[0] = replace(original, part="3001" if original.part != "3001" else "3002")
    assert (0, 1) not in retained_mounts(rows)


def test_registered_motion_requires_same_path_and_obstacle():
    from pip_agent.examples.vehicle_joints import reviewed_pair, reviewed_paths
    from pip_agent.examples.vehicle_workshop import workshop

    model = workshop(MUSTANG.set_id)["model"]
    rows = list(model.placements)
    original = reviewed_paths(rows)
    installed = {}
    for op in model.guide.operations:
        fixed = installed.setdefault(op.scope, set())
        if fixed and op.members:
            moving, obstacle = next(iter(op.members)), min(fixed)
            assert reviewed_pair(original, moving, obstacle, op.motion)
            changed = replace(op.motion, distance=op.motion.distance + 1000)
            assert not reviewed_pair(original, moving, obstacle, changed)
            rows[obstacle] = replace(rows[obstacle], position=(10000, 0, 0))
            assert not reviewed_pair(reviewed_paths(rows), moving, obstacle, op.motion)
            return
        fixed.update(op.members)
    pytest.fail("Expected a registered installation with a prior obstacle")
