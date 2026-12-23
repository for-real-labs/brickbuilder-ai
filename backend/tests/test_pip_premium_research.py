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
from pip_agent.research import ACTIONS, Research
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
        assert options.effort == "low"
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


def test_premium_respects_tighter_limits_and_explicit_inventory():
    options = Options(premium=True, method="lean-v2", model="claude-opus-5-6", pip_recovery=True,
                      budget_usd=0.40, max_seconds=90, max_steps=4, inventory_csv="limited")
    resolved = options.resolved("lean-v2")
    assert (resolved.budget_usd, resolved.max_seconds, resolved.max_steps) == (0.40, 90, 4)
    assert not resolved.open_palette


@pytest.mark.parametrize("premium", [False, True])
def test_pip_all_parts_reaches_checker_search_and_isolated_runner(tmp_path, premium):
    world = World(tmp_path / "world", skip={("3001", 4)})
    options = Options(model="claude-opus-5-6", pip_recovery=True, premium=premium).resolved("lean-v2")
    settings = {**world.settings(), "open_palette": options.open_palette}
    bench = Workbench.open(settings, renderer=FakeRenderer())
    assert not world.palette.allows("3001", 4)
    assert bench.palette.allows("3001", 4)
    assert bench.finder.search("3001", color=4)[0].part_id == "3001"
    assert not bench.palette.allows("3001", 16)
    outcome = bench.runner.run('place("3001", 4, 0, 0, 0)')
    assert outcome.build and bench.checker.check(outcome.build).ok
    session = Session.create(tmp_path / "run", system="", tools=[], model=options.model, settings=settings)
    info = bench.toolbox(session).call("inspect_part", {"part": "3001"})
    assert "All standard placeable" in info.text


def test_bird_studies_prioritize_body_and_wings_over_incidental_matches(tmp_path):
    finder = PremiumFinder(tmp_path, api_key="")
    found = finder.find("A detailed steampunk barn owl with amber eyes and wings spread wide on a tree branch")
    assert len(found.examples) == len({ex.entry.set for ex in found.examples}) == 3
    assert "owl" in found.examples[0].entry.title
    assert any("wings" in ex.entry.title for ex in found.examples)
    assert all(ex.entry.parts >= 20 for ex in found.examples)
    assert all(ex.entry.set.startswith("6043-") for ex in finder.find("set 6043 dragon").examples)


def test_archive_geometry_only_accepts_literal_placements(tmp_path):
    from pip_agent.reference_views import example_geometry

    bench = Workbench.open(World(tmp_path / "world").settings(), renderer=FakeRenderer())
    assert "3001.dat" in example_geometry(bench, 'place("3001", 4, 0, 0, 0)')
    for script in ('import os', 'place("3001", int("4"), 0, 0, 0)', 'kit.place("3001", 4, 0, 0, 0)'):
        with pytest.raises(ValueError):
            example_geometry(bench, script)


def test_mpd_study_is_visible_at_planning_only_without_an_extra_call(tmp_path):
    world = World(tmp_path / "world", assembly=True)
    bench = Workbench.open(world.settings(), runner=InlineRunner(world), renderer=FakeRenderer())
    model = tmp_path / "study.mpd"
    model.write_text("0 FILE main.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n")
    options = Options(premium=True, method="lean-v2", model="claude-opus-5-6", pip_recovery=True,
                      construction_models=(("Mount study", model),))
    client = FakeClient([
        reply(tool_use("build", code=CABIN, notes="")),
        reply({"type": "text", "text": "READY"}),
        reply(tool_use("finish", title="Cabin", summary="Done.")),
    ])
    result = start_build("A small cabin", tmp_path / "run", options, workbench=bench, client=client)
    assert result.status == "published" and len(client.requests) == 3
    first = client.requests[0]["messages"][0]["content"]
    assert sum(b["type"] == "image" for b in first) == 2
    assert "Mount study, 1 placements" in str(first)
    assert "3001.dat 0 0 0" in str(first)
    assert all("Mount study" not in str(r["messages"]) for r in client.requests[1:])


def test_automatic_studies_render_and_allow_direct_extraction(real_bench, tmp_path):
    from pip_agent.app import save_reference
    from pip_agent.premium import add_references

    settings = {"open_palette": True}
    session = Session.create(tmp_path / "session", system="", tools=[], model="claude-opus-5-6", settings=settings)
    add_references(session, "owl with wings", [], None, save_reference, None, tmp_path, bench=real_bench)
    blocks = session.meta["construction_studies"]
    assert sum(b["type"] == "image" for b in blocks) == 6
    assert len(settings["study_ids"]) == 3
    research = Research(session, None, Budget(1, session.meta["model"]), None, None)
    result = research.act("extract_ref", {"ids": [settings["study_ids"][0]]}, 1)
    assert "place" in result.text and "closest stocked part" not in result.text
    assert not research.state["searches"]
    with pytest.raises(ToolError):
        research.act("extract_ref", {"ids": ["6043-1/6043-dragon-head-ldr"]}, 1)


def test_late_search_still_returns_local_references_without_spending(tmp_path):
    session = Session.create(tmp_path / "run", system="", tools=[], model="claude-opus-5-6", settings={})
    client = FakeClient([])
    budget = Budget(1, session.meta["model"])
    research = Research(session, None, budget, None, client, deadline=0)
    assert "10214" in research.act("find_refs", {"queries": ["suspension bridge"]}, 1).text
    assert not client.requests and not budget.spent
