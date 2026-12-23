"""Premium research, provider accounting, and independent checks of each new mount."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pip_agent_support import (
    CABIN,
    FakeClient,
    FakeRenderer,
    InlineRunner,
    World,
    reply,
    tool_use,
)

from pip_agent import recipes
from pip_agent.app import Options, Workbench, research_client, start_build
from pip_agent.examples.premium_library import (
    PremiumFinder,
    catalog,
    read_reference,
    reference,
)
from pip_agent.ldraw import default_library_dir
from pip_agent.premium import AIRCRAFT_GUIDANCE, FLOAT_GUIDANCE, suggested_helpers
from pip_agent.provider import Budget, ProviderError, price_usage
from pip_agent.recipes.memory import KEYWORDS, application, matching_recipes
from pip_agent.research import ACTIONS, Research, fit_part_facts
from pip_agent.session import Session
from pip_agent.tools import ToolError


@pytest.fixture(autouse=True)
def private_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PIP_AGENT_CACHE", str(tmp_path / "cache"))


def test_recovered_catalog_has_credits_and_excludes_held_out_sets():
    excluded = set((Path(__file__).parents[1] / "scripts/omr-excluded-examples.txt").read_text().splitlines())
    entries = catalog()
    assert len(entries) == 16732
    assert sum(e.kind == "model" for e in entries.values()) == 1261
    for identity, entry in entries.items():
        assert entry.set not in excluded
        ex = read_reference(identity)
        assert (
            ex.source
            and ex.author
            and ex.licence.startswith(("CC BY-SA 4.0", "Redistributable under CCAL", "Licenced under CC BY 4.0"))
        )
        assert len(ex.script) == entry.chars
        assert not entry.checked
    with pytest.raises(KeyError):
        read_reference("../../app")


def test_synonyms_and_set_numbers_find_sections_with_provenance(tmp_path):
    finder = PremiumFinder(tmp_path, api_key="")
    assert "dragon" in finder.shortlist("wyvern")[0].title.lower()
    beacon = finder.shortlist("lighthouse lantern")
    assert any(e.set == "lighthouse" for e in beacon)
    assert all(e.set.startswith("6043-") for e in finder.shortlist("set 6043"))
    head = read_reference("6043-1/6043-dragon-head-ldr")
    item = reference(head)
    assert item["id"].startswith("archive/")
    assert item["source_url"].startswith("https://library.ldraw.org/omr/")
    atlas = reference(read_reference("lighthouse/model"))
    assert "/examples/library/lighthouse/model.py" in atlas["source_url"] and "/main/" not in atlas["source_url"]
    assert finder.find("set 6043").examples
    assert finder.find("wyvern").examples
    assert "dragon" in finder.shortlist("dragon wing hinge with spread wings")[0].title.lower()
    limited = PremiumFinder(tmp_path, api_key="", piece_limit=10)
    assert all(e.parts <= 10 for e in limited.shortlist("dragon"))
    assert all(ex.entry.parts <= 10 for ex in limited.find("dragon").examples)
    assert not finder.shortlist("make a small white and green model")
    assert not finder.find("a phoenix taking flight").examples
    train = finder.find("Vintage black steam locomotive with red wheels and a boiler")
    assert "locomotive" in train.examples[0].entry.title.lower()


def test_aircraft_search_disambiguates_bushings_and_finds_water_landings(tmp_path):
    finder = PremiumFinder(tmp_path, api_key="")
    for query in ("a yellow bush plane with two silver floats and a high wing", "floatplane", "plane on pontoons"):
        results = finder.find(query).examples
        assert any("seaplane" in e.entry.title.lower() for e in results)
        assert "seaplane" in finder.shortlist(query)[0].search_description.lower()
    assert "bush" in finder.shortlist("Technic axle bush")[0].search_description.lower()
    explicit = finder.shortlist("3178 bush plane on floats")
    assert explicit and all(entry.set == "3178-1" for entry in explicit)
    limited = PremiumFinder(tmp_path, api_key="", piece_limit=60)
    examples = limited.find("sea plane").examples
    assert examples and all(e.entry.parts <= 60 for e in examples)


def test_light_aircraft_suggestions_respect_subject_and_constraints():
    recipe = "light aircraft recipe"
    for prompt in ("a bush plane", "a floatplane", "seaplane", "propeller aircraft", "bushplane on skis"):
        assert suggested_helpers(prompt, {}) == [recipe]
        assert recipe in matching_recipes(prompt, None)
    for prompt in ("a tiny bush plane", "a jet plane", "seaplane helicopter", "airliner", "a propeller boat"):
        assert recipe not in suggested_helpers(prompt, {})
    assert not suggested_helpers("a floatplane", {"reference_piece_limit": 100})
    assert not suggested_helpers("a floatplane", {"inventory_csv": "restricted"})
    for query in ("radial engine", "propeller", "pontoon floats", "high wing"):
        assert recipe in matching_recipes(query, None)
    for query in ("hinged plane", "dragon wing", "propeller boat", "bird wings", "car engine"):
        assert recipe not in matching_recipes(query, None)
    assert "hinged plane recipe" not in matching_recipes("bush plane", None)
    assert recipe not in matching_recipes("aircraft propeller", 12)
    assert "swept wings recipe" not in matching_recipes("floatplane wings", None)


@pytest.mark.parametrize(
    "brief,expected,water",
    [
        ("Yellow bush plane with two silver floats", True, True),
        ("Red propeller airplane with wheels", True, False),
        ("Seaplane with at most 80 pieces", False, False),
        ("Passenger jet", False, False),
    ],
)
def test_aircraft_context_reaches_only_eligible_premium_briefs(tmp_path, brief, expected, water):
    world = World(tmp_path / "world", assembly=True)
    bench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    options = Options(premium=True, model="claude-opus-5-6", method="lean-v2", pip_recovery=True, max_parts=None)
    client = FakeClient([
        reply(tool_use("build", code=CABIN, notes="")),
        reply({"type": "text", "text": "READY"}),
        reply(tool_use("finish", title="Fixture", summary="Done.")),
    ])
    start_build(brief, tmp_path / "run", options, workbench=bench, client=client)
    meta = Session.load(tmp_path / "run").meta
    assert ("light aircraft recipe" in meta["active_recipes"]) is expected
    assert (AIRCRAFT_GUIDANCE in client.requests[0]["system"]) is expected
    assert (FLOAT_GUIDANCE in client.requests[0]["system"]) is water


def test_large_inspection_batches_retain_dimensions_and_inventory_for_each_id():
    details = "At rot=0 the footprint is 4 studs\n" + "stud coordinates " * 120
    reports = [f"{i}: Plate\n{details}\nAvailable in 2 colors: Blue (1) × 3, Red (4)" for i in range(11)]
    reports.append(f"60474: Round plate\n{details}\nNOT AVAILABLE in the parts catalog: do not use it.")
    reports.append("Search 'round':\n" + "results " * 300)
    fitted = fit_part_facts(reports, 9000)
    assert sum(map(len, fitted)) <= 9000
    assert len(fitted) == len(reports)
    for i, record in enumerate(fitted[:11]):
        assert record.startswith(f"{i}: Plate\nAt rot=0")
        assert "Stocked color IDs: 1 × 3, 4" in record
    assert "NOT AVAILABLE" in fitted[11]
    assert fitted[-1].startswith("Search 'round'")
    assert fit_part_facts(reports[:1], 9000) == reports[:1]


@pytest.mark.parametrize("query", [
    "gear mounted on axle or pin decorative steampunk",
    "side mounted round eye and face disc",
    "bird talons gripping branch",
    "owl head with facial disc eyes and beak sideways studs",
])
def test_generic_mounts_and_synonyms_do_not_trigger_specialist_recipes(query):
    assert matching_recipes(query, None) == []


@pytest.mark.parametrize(("query", "name"), [
    ("diorama props on studs", "attached diorama details"),
    ("bird driver", "bird driver"),
    ("axle coupling for a cable splice", "cable splice"),
    ("motor under the hood", "engine compartment"),
    ("bone skull ornament", "molded skull"),
    ("pins mounting a suspension hanger", "pinned hanger"),
])
def test_specialist_recipes_still_match_their_subjects(query, name):
    assert name + " recipe" in matching_recipes(query, None)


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
    assert suggested_helpers("Suspension bridge with tiny cars", {}) == ["suspension span recipe"]
    assert not suggested_helpers("A tiny suspension bridge", {})
    assert not suggested_helpers("dragon with wings", {"inventory_csv": "constrained"})
    assert not suggested_helpers("dragon with wings", {"reference_piece_limit": 250})
    for name in recipes.PREMIUM_ONLY:
        text, images = application(name)
        assert text and images and all(image.is_file() for image in images)
        assert recipes.CATALOG[name].interface
        assert name not in recipes.recipe_search(name, "", "")[0]


def test_full_loop_can_research_again_and_try_a_joint_without_replacing_the_current_build(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    bench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    run = tmp_path / "run"
    options = Options(premium=True, method="lean-v2", model="claude-opus-5-6", pip_recovery=True, max_parts=None)
    fixture = "place('3001', 'Red', 0, 0, 0)"
    client = FakeClient(
        [
            reply(
                tool_use("find_refs", queries=["suspension bridge cables"]),
                tool_use("look_up", "parts", parts=["3001"]),
            ),
            reply(tool_use("extract_ref", ids=["suspension span recipe"])),
            reply(tool_use("build", code=CABIN, notes="")),
            reply({"type": "text", "text": "READY"}),
            reply(
                tool_use("look_up", "parts", parts=["3001"]),
                tool_use("find_refs", queries=["dragon head set 6043"]),
            ),
            reply(tool_use("extract_ref", ids=["6043-1/6043-dragon-head-ldr"])),
            reply(tool_use("test_component", fixture=fixture, code="place('3001', 'Red', 0, 9, 0)")),
            reply(tool_use("test_component", fixture=fixture, code="place('3001', 'Red', 0, 3, 0)")),
            reply(tool_use("finish", title="Cabin", summary="Done.")),
        ]
    )
    result = start_build("A small cabin", run, options, workbench=bench, client=client)
    meta = Session.load(run).meta
    assert result.status == "published" and meta["revision"] == meta["rendered_revision"] == 1
    assert len(meta["research"]["searches"]) == 2
    assert [trial["ok"] for trial in meta["research"]["trials"]] == [False, True]
    assert meta["active_recipes"] == ["suspension span recipe"]
    assert any(item["id"].endswith("6043-dragon-head-ldr") for item in meta["example_selection"]["presented"])
    assert ACTIONS <= {t["name"] for t in client.requests[4]["tools"]}
    before = client.requests[2]["messages"][0]["content"]
    assert any("mainlines(" in b.get("text", "") for b in before)
    assert sum(b.get("type") == "image" for b in before) == 2
    assert any(
        "Looked up" in b.get("text", "") and "cables" in b.get("text", "")
        for b in client.requests[1]["messages"][0]["content"]
    )
    content = client.requests[-1]["messages"][0]["content"]
    assert sum(b["type"] == "image" for b in content) == 5
    assert "measured support contacts" in str(content)
    assert Session.load(run).script.strip() == CABIN.strip()


def test_research_can_inform_a_visual_revision_without_losing_the_report(tmp_path):
    world = World(tmp_path / "world")
    bench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    client = FakeClient(
        [
            reply(tool_use("build", code=CABIN, notes="")),
            reply({"type": "text", "text": "Raise the walls."}),
            reply(tool_use("find_refs", queries=["cabin wall"])),
            reply(tool_use("patch", edits=[{"old": "range(2)", "new": "range(3)"}], notes="")),
            reply(tool_use("finish", title="A cabin", summary="Done.")),
        ]
    )
    options = Options(premium=True, method="lean-v2", model="claude-opus-5-6", pip_recovery=True, max_parts=None)
    result = start_build("A small cabin", tmp_path / "run", options, workbench=bench, client=client)
    assert result.status == "published"
    for i in (2, 3):
        names = {t["name"] for t in client.requests[i]["tools"]}
        assert ACTIONS <= names and "patch" in names and "finish" not in names
    content = client.requests[3]["messages"][0]["content"]
    assert any(
        all(s in b.get("text", "") for s in ("Raise the walls.", "BUILD OK", "cabin wall")) for b in content
    )


def test_premium_rejects_the_experimental_sonnet_model():
    options = Options(premium=True, model="claude-sonnet-5-5", pip_recovery=True)
    with pytest.raises(ValueError, match="Premium requires a new Opus"):
        options.resolved("lean-v2")


def test_premium_search_uses_opus_at_low_effort():
    options = Options(
        premium=True, method="lean-v2", model="claude-opus-5-6", pip_recovery=True, api_key="test"
    ).resolved("lean-v2")
    ranker = research_client(options)
    try:
        _, body = ranker._request("rank", [], [], 1500)
        assert body["model"] == options.model == "claude-opus-5-6"
        assert body["output_config"]["effort"] == "low"
        assert "fallbacks" not in body
        assert options.effort == "medium"
    finally:
        ranker._http.close()


@pytest.mark.parametrize("answer", ["[[1]]", "garbage", "[[-1]]", "[[true]]", "[[20]]", "[]"])
def test_ranking_is_bounded_accounted_once_and_can_fall_back(tmp_path, answer):
    block = (
        {"type": "text", "text": answer}
        if answer == "garbage"
        else tool_use("rank_references", rows=json.loads(answer))
    )
    ranker = FakeClient([reply(block)])
    model = "claude-opus-5-6"
    ranker.model = ranker._replies[0].model = model
    budget = Budget(1, "claude-opus-5-6")
    session = Session.create(
        tmp_path / "run", system="private builder instructions", tools=[], model=budget.model, settings={}
    )
    events = []
    research = Research(session, None, budget, lambda kind, data: events.append((kind, data)), ranker)
    args = {"queries": ["dragon head"]}
    matches = research.finder.shortlist("dragon head")
    research.act("find_refs", args, 3)
    data = research.state["searches"][0]
    expected = 1 if answer == "[[1]]" else 0
    assert data["engine"] == (model if expected else "local")
    assert matches[expected].id in data["results"][0]["ids"]
    assert budget.spent == price_usage(model, {"input_tokens": 1000, "output_tokens": 200})
    assert len(session.meta["usage"]) == len(budget.calls) == len(events) == 1
    assert events[0][1]["step"] == 3 and events[0][1]["usage"]["purpose"] == "reference ranking"
    assert [tool["name"] for tool in ranker.requests[0]["tools"]] == ["rank_references"]
    assert "private builder instructions" not in json.dumps(ranker.requests)
    with pytest.raises(ToolError):
        research.act("extract_ref", {"ids": ["../secret"]}, 4)


def test_offline_ranking_and_invalid_requests(tmp_path):
    class Offline:
        model = "claude-opus-5-6"

        def send(self, *args, **kw):
            raise ProviderError("offline")

    session = Session.create(
        tmp_path / "run", system="", tools=[], model="claude-opus-5-6", settings={"inventory_csv": "bin"}
    )
    budget = Budget(1, session.meta["model"])
    research = Research(session, None, budget, None, Offline())
    found = research.act("find_refs", {"queries": ["suspension bridge"]}, 1)
    assert "10214" in found.text and "recipe" not in found.text and budget.spent == Decimal(0)
    for queries in ([], ["x"] * 5, [2], "dragon", [""]):
        with pytest.raises(ToolError):
            research.act("find_refs", {"queries": queries}, 2)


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
    code = recipes.recipe_code("light aircraft recipe") + f"""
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
high_wing(10,41,11,span={span},paint=1,braces={braced},roundels={span in (48,64)})
"""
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
def test_worked_examples_and_rendered_trials_share_a_verified_mount(
    tmp_path, real_bench, name, fixture, component
):
    session = Session.create(tmp_path / "run", system="", tools=[], model="claude-opus-5-6", settings={})
    session.meta["active_recipes"] = [name]
    research = Research(session, real_bench.toolbox(session), Budget(1, session.meta["model"]), None, None)
    code = f"# include: {name}\n{component}"
    outcome = research.act("test_component", {"fixture": fixture, "code": code}, 1)
    assert not outcome.is_error, outcome.text[:500]
    assert len(outcome.images) == 2 and session.meta["revision"] == 0
    assert not session.script
    expanded = recipes.script_with_recipes(code, [name])
    assert expanded.startswith(recipes.recipe_code(name).strip())
    assert recipes.script_with_recipes(expanded, [name], fold=True) == code
