"""Visual evidence in sculpt mode must stay anchored to the actual assembled model."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from pip_premium.candidate import plan, review, sculpt
from pip_premium.candidate.sightlines import Detail, Sightlines, intent
from pip_premium.focus_plan import text
from pip_premium.geometry import placement
from pip_premium.render import render


def panel(color, z):
    return placement(f"1 {color} 0 0 {z} 1 0 0 0 1 0 0 0 1 3024.dat")


@pytest.fixture
def studio():
    # A precise, untextured plane, one stud by one plate. No external parts
    # library is needed to test depth, color filtering and subpixel area.
    v = np.array([(0, -8, 0), (20, -8, 0), (0, 0, 0), (20, 0, 0)], dtype=float)
    faces = v[[[0, 1, 2], [1, 2, 3]]]
    lib = SimpleNamespace(
        mesh=lambda name: (faces, np.full(2, 16)),
        bounds=lambda name: v[[0, 3]],
        colors={4: ("red", (200, 0, 0)), 1: ("blue", (0, 0, 200)), 40: ("glass", (120, 120, 120))},
        opacity={40: 0.25},
    )
    return SimpleNamespace(lib=lib)


@pytest.fixture
def feature():
    return Detail(name="red inset", box=(0, 1, 1, 1, 0, 1), colors=[4])


def test_blueprint_discards_only_bad_visual_hints_and_keeps_design_across_edits(feature):
    advice = {
        "envelope": 0,
        "proportions": "long and low",
        "construction": "discard this early recipe",
        "landmarks": ["two accents", "curved end", "flush walls"],
    }
    assert plan.Blueprint(**advice).details == []
    assert plan.Blueprint(**advice, details="wrong").details == []
    for bad in [
        {"box": [0] * 6},
        [],
        {"name": "bad", "box": [0, 0, 1, 1, 0, 2050]},
        {"name": "bad", "box": [0, 0, 1, 1, 1, 1]},
        {"name": "bad", "box": [0, 0, 1, 1, 0, 1], "colors": [True]},
    ]:
        blueprint = plan.Blueprint.model_validate_json(
            json.dumps({**advice, "details": [bad, feature.model_dump()]})
        )
        assert blueprint.details == [feature]
    task = plan.Task(name="case", brief="vessel", box=(0, 0, 1, 2, 0, 1), checks=["first"])
    layout = plan.Plan(modules=[task], rules="basis")
    blueprint.apply(SimpleNamespace(scales=[(5, 8, 7)]), layout)
    module = plan.Plan.model_validate_json(layout.model_dump_json()).modules[0]
    assert module.details == [feature] and module.checks == blueprint.landmarks
    assert intent(None) == ""
    ref = SimpleNamespace(vision="an outline", content=[text("red only"), {"type": "image"}])
    refs = SimpleNamespace(stock={}, features=[], studio=SimpleNamespace(ws=SimpleNamespace(references={})))
    content, _ = sculpt.context(ref, refs, layout)
    for edited in (sculpt.edit_context(content), sculpt.repair_context(content, "f.oval()", "Visual repair")):
        assert edited[:-1] == ref.content
        assert "red inset" in edited[-1]["text"] and "curved end" in edited[-1]["text"]
        assert advice["construction"] not in edited[-1]["text"]


@pytest.mark.parametrize(
    ("obstacle", "total", "glass"), [(None, 0.4, 0), (1, 0, 0), (4, 0, 0), (40, 0.3, 0.3)]
)
def test_measurement_respects_depth_glass_and_3d_bounds_without_changing_pixels(
    studio, feature, obstacle, total, glass
):
    parts = [panel(4, 30)]
    if obstacle:
        parts.append(panel(obstacle, 10))
    other = Detail(name="blue", box=feature.box, colors=[1])
    sight = Sightlines([feature, other], parts)
    for name, yaw in [("front", 0), ("rear", 180)]:
        expected = render(studio.lib, parts, yaw, 0, 360, showcase=True, glazing=True)
        actual = render(
            studio.lib, parts, yaw, 0, 360, showcase=True, glazing=True, observe=sight.camera(name)
        )
        assert actual.tobytes() == expected.tobytes()
        sight.views[-1].image = actual
    assert sight.views[0].area == pytest.approx([total, 0], abs=0.005)
    assert sight.views[0].behind == pytest.approx([glass, 0], abs=0.005)
    assert sight.views[1].area == pytest.approx([0.4, 0], abs=0.005)
    assert sight.best(0).area[0] == pytest.approx(0.4, abs=0.005)
    if obstacle:
        assert "rear" in sight.report()
    assert sight.closeups().size == (512, 224)


def test_reviews_show_focal_crops_and_bound_out_of_frame_requests(studio, feature):
    parts = [panel(4, 30), panel(40, 10)]
    task = SimpleNamespace(parts=parts)
    outside = Detail(name="outside", box=(2000, 2000, 2048, 2048, 1, 2048))
    goals = SimpleNamespace(details=[feature, outside])
    _, blocks = review.inspection(studio, task, goals)
    assert "red inset" in blocks[0]["text"] and "outside: 0.00" in blocks[0]["text"]
    assert blocks[1]["type"] == "image"
    final = review._views(studio, parts, [feature])
    assert [item["type"] for item in final] == ["image"] * 8 + ["text", "image"]
    assert "red inset" in final[-2]["text"]
    assert review.inspection(studio, task, None) == (review.proof(studio, task), [])


def test_whole_design_review_receives_compact_intent_and_customer_photo(studio, feature, monkeypatch):
    task = SimpleNamespace(parts=[panel(4, 30)], option=1)
    module = SimpleNamespace(checks=["two accents"], details=[feature], brief="omit old code")
    ref = SimpleNamespace(vision="subject", content=[text("user"), {"type": "image"}], focus=lambda m: [])
    session = SimpleNamespace(sculpt=True, allocate=lambda *args: None, event=lambda **kw: None)

    def send(meter, query, *args):
        blocks = query["messages"][0]["content"]
        assert "red inset" in blocks[1]["text"] and "sq studs" in blocks[1]["text"]
        assert blocks[2:4] == ref.content
        assert "red inset" in blocks[-2]["text"] and "two accents" in blocks[-2]["text"]
        assert module.brief not in str(blocks)
        vote = SimpleNamespace(
            type="tool_use", name="select_row", input={"row": 1, "approved": True, "feedback": "keep inset"}
        )
        return SimpleNamespace(content=[vote], stop_reason="tool_use")

    monkeypatch.setattr(review, "send", send)
    assert review.select(session, studio, ref, module, [], [task], 0, concept=True) == (task, "keep inset")


def test_open_glazing_compares_only_when_requested_and_leaves_designer_choices_alone():
    from pip_premium.candidate.solid import Solid

    program = "def design(f):\n    f.roof(0,0,3,6,1)\n    f.visor(0,13,3,6,1)"
    assert [k for k, _ in sculpt.profiles(program)] == ["raked glazing"]
    options = list(sculpt.profiles(program, open_glazing=True))
    assert [k for k, _ in options] == ["skylight", "raked glazing"]
    assert not list(sculpt.profiles(options[0][1], open_glazing=True))
    canopy = "def design(f):\n    f.canopy(0,0,3,4,10,1)"
    assert not list(sculpt.profiles(canopy))
    assert next(sculpt.profiles(canopy, open_glazing=True))[0] == "open screen"
    with pytest.raises(ValueError):
        Solid(None).screen(0, 0, 0, 5)
    refs = SimpleNamespace(
        stock={"92583": [40], "3823": [40], "65632": [47], "2431": [4]},
        features=[],
        studio=SimpleNamespace(ws=SimpleNamespace(references={})),
    )
    module = SimpleNamespace(studies=[], open_glazing=False)
    ref = SimpleNamespace(content=[text("glass case")], vision="glazing")

    def palette():
        return sculpt.context(ref, refs, SimpleNamespace(modules=[module], rules="glass"))[0][-1]["text"]

    assert "f.skylight(" not in palette() and "f.screen(" not in palette()
    module.open_glazing = True
    assert "f.skylight(" in palette() and "f.screen(" in palette()
    refs.stock.clear()
    assert "f.skylight(" not in palette() and "f.screen(" not in palette()


@pytest.mark.parametrize(
    ("axis", "coordinate", "bounds"),
    [
        ("x", 0.5, (1, 0, 2, 1)),
        ("z", 1.5, (0, 0.25, 1, 0)),
        ("h", 0.5, (0, 2, 1, 0)),
    ],
)
def test_measure_outline_intersects_faces_and_preserves_builder_axes(axis, coordinate, bounds):
    from pip_premium.candidate.outline import Outline

    # Two sloping triangles from (0, 1, 0) to a ridge at (1, 3, 1).
    # A cut need not contain any mesh vertex. All coordinates below are LDU.
    vertices = np.array([(0, 0, 0), (20, 0, 0), (0, -8, 40), (20, -8, 40)], dtype=float)
    mesh = vertices[[[0, 1, 2], [1, 3, 2]]]
    lib = SimpleNamespace(mesh=lambda _: (mesh,))
    parts = [panel(4, 20)]
    stations = [(coordinate, 0, 0, 1, 1), (10, 0, 0, 1, 1)]
    outline = Outline(axis=axis, stations=stations)
    actual, empty = outline.measured(lib, parts)
    assert actual == pytest.approx(bounds)
    assert empty is None
    assert f"{axis.upper()}10 empty" in outline.advice(lib, parts)


def test_measure_outline_includes_turns_coplanar_faces_and_repeated_placements(studio):
    from pip_premium.candidate import build
    from pip_premium.candidate.outline import Outline

    parts = [panel(4, 0), panel(1, 40), placement("1 1 60 -16 40 0 0 1 0 1 0 -1 0 0 3024.dat")]
    target = Outline(axis="z", stations=[(0, 0, 0, 1, 1), (2, 0, 0, 1, 1)])
    assert target.measured(studio.lib, parts) == [(0, 0, 1, 1), (0, 0, 3, 3)]
    task = SimpleNamespace(parts=parts)
    hints = build._shape_advice(studio, SimpleNamespace(outline=target), task)
    assert "maxH 3.0 vs 1" in hints[0]["text"] and "maxX 3.0 vs 1" in hints[0]["text"]
    assert not build._shape_advice(studio, SimpleNamespace(outline=target), SimpleNamespace(parts=parts[:2]))
    assert not build._shape_advice(studio, None, task)


def test_blueprint_can_reorient_scale_without_rotating_user_limits_or_requiring_artistic_hints():
    advice = {
        "envelope": 0,
        "swap_xz": True,
        "proportions": "slim with a high crown",
        "construction": "form the raised center",
        "landmarks": ["peak", "waist", "base"],
    }
    good = {"axis": "z", "stations": [[0.5, 2, 0, 2, 3], [11.5, 0, 0, 6, 8]]}
    for bad in (
        "wrong",
        {**good, "axis": "y"},
        {**good, "stations": good["stations"][::-1]},
        {**good, "stations": [[1, 2, 0, 2, 1]] * 9},
        {**good, "stations": [[1, 2, 0, 0, 1], [9, 2, 0, 2, 1]]},
    ):
        assert plan.Blueprint(**advice, outline=bad).outline is None
    blueprint = plan.Blueprint(**advice, outline=good)
    task = plan.Task(name="case", brief="tower", box=(0, 0, 2, 3, 0, 1), checks=["first"])
    layout = plan.Plan(modules=[task], rules="prior", max_span_ldu={"width": 120})
    blueprint.apply(SimpleNamespace(scales=[(12, 6, 8)]), layout)
    saved = plan.Plan.model_validate_json(layout.model_dump_json())
    assert saved.modules[0].box == (0, 0, 6, 12, 0, 8)
    assert saved.max_span_ldu == {"width": 120}
    assert saved.modules[0].outline == blueprint.outline
    ref = SimpleNamespace(vision="tower", content=[text("height"), {"type": "image"}])
    refs = SimpleNamespace(stock={}, features=[], studio=SimpleNamespace(ws=SimpleNamespace(references={})))
    content, examples = sculpt.context(ref, refs, saved)
    brief = sculpt.drawing_context(content, examples)
    assert brief[:-1] == ref.content
    assert "Shape targets [Z,minX,minH,spanX,spanH]" in brief[-1]["text"]
    assert "11.5,0,0,6,8" in brief[-1]["text"]


def test_new_outline_keeps_specialist_filtering_and_measures_the_selected_design(monkeypatch, studio):
    from pip_premium.candidate import build
    from pip_premium.candidate.outline import Outline
    from pip_premium.focus_plan import StopBuild

    base = SimpleNamespace(parts=[panel(4, 0)])
    winner = SimpleNamespace(code="def design(f):\n    f.skin(...)", parts=[panel(1, 40)])
    outline = Outline(axis="z", stations=[(0, 0, 0, 1, 1), (2, 0, 0, 1, 1)])
    layout = SimpleNamespace(modules=[SimpleNamespace(outline=outline)])
    session = SimpleNamespace(sculpt=True, event=lambda **_: None, allocate=lambda *_: None)
    content = [
        text("keep finish"),
        {"type": "image", "source": "customer"},
        text("earlier concept\nMeasured construction tools\nf.skin available\nf.fan unrelated"),
    ]
    captured = []
    monkeypatch.setattr(build, "_explore", lambda *a, **kw: (winner, "narrow the top"))
    monkeypatch.setattr(review, "inspection", lambda *a: ({"type": "image", "source": "selected"}, []))
    monkeypatch.setattr(build, "used_mounts", lambda *a: [])
    monkeypatch.setattr(build, "_surface_option", lambda *a: None)

    def capture(session, query, *args):
        captured.extend(query["messages"][0]["content"])
        raise StopBuild("budget_build")

    monkeypatch.setattr(build, "send", capture)
    result = build._finish(session, studio, None, (content, []), "", [], layout, base, set(), None)
    assert result == [winner] and captured[:2] == content[:2]
    tools = captured[2]["text"]
    assert "f.skin available" in tools and "unrelated" not in tools
    assert "earlier concept" not in tools
    assert "Z0 empty" in captured[3]["text"] and "Z2 empty" not in captured[3]["text"]
    assert "narrow the top" in captured[-1]["text"]


def test_clear_overlay_distinguishes_open_air_and_front_to_back_order(studio):
    from pip_premium.candidate.materials import MaterialViews

    materials = MaterialViews()
    # Match the same camera across all four rows. The middle pixel
    # meets clear only, clear over solid, solid over clear, and solid.
    cases = [
        [panel(40, 0)],
        [panel(40, 0), panel(4, 30)],
        [panel(4, 0), panel(40, 30)],
        [panel(4, 0)],
    ]
    for row, parts in enumerate(cases, 1):
        picture = render(studio.lib, parts, 0, 0, 600, glazing=True, observe=materials.camera(row, "Front"))
        assert picture.tobytes() == render(studio.lib, parts, 0, 0, 600, glazing=True).tobytes()
        view = materials.tiles[row, "Front"]
        h, w = view.shape
        assert view[h // 2, w // 2] == (2, 3, 1, 1)[row - 1]
        assert view[0, 0] == 0 and max(h, w) <= 512
    # Less than one square stud of unbacked clear area.
    assert not materials.scores and materials.preview() is None
    assert materials.append_to(picture) is picture


def test_visible_revision_uses_one_ballot_and_retains_the_new_critique(studio, monkeypatch):
    tasks = [SimpleNamespace(parts=[panel(color, 0)], option=3) for color in (1, 4)]
    ref = SimpleNamespace(vision="painted panel", content=[text("original")], focus=lambda m: [])
    events = []
    session = SimpleNamespace(sculpt=True, allocate=lambda *a: None, event=lambda **e: events.append(e))
    sent = []

    def ballot(_, query, *args):
        sent.append(query)
        blocks = query["messages"][0]["content"]
        assert sum(b["type"] == "image" for b in blocks) == 2
        assert any("Same location" in b.get("text", "") for b in blocks)
        vote = SimpleNamespace(
            type="tool_use", name="select_row", input={"row": 2, "approved": False, "feedback": "Trim missing"}
        )
        return SimpleNamespace(content=[vote], stop_reason="tool_use")

    monkeypatch.setattr(review, "send", ballot)
    monkeypatch.setattr(review, "repair_proof", lambda *a: None)
    with pytest.raises(review.Revision, match="Trim missing"):
        review.select(session, studio, ref, None, [], tasks, 0, correction="Change the color")
    assert len(sent) == 1
    assert events[-1]["direction"] == "Trim missing" and not events[-1]["section_pass"]


def test_matched_detail_preserves_scale_padding_and_row_order(studio):
    left = panel(4, 0)
    right = panel(1, 0)
    right.xyz[0] += 120
    alternatives = {}
    rows = [[("1 - front", [left], 0, 0)], [("2 - front", [left, right], 0, 0)]]
    sheet = review.sheet(studio, rows, 380, changes=alternatives)
    assert sheet.size == (380, 804)
    a, b = alternatives["front"]
    assert a.size == b.size
    assert np.array_equal(np.array(a)[:, :200], np.array(b)[:, :200])
    crop = review.matched_detail(alternatives)
    assert crop.size == (512, 278)
    first, second = np.split(np.asarray(crop)[:256], 2, axis=1)
    assert np.all(first == [243, 244, 247])
    # Shading changes the RGB triplet. Preserve every visible blue
    # pixel from the unmarked source, with one-to-one sampling.
    def blue_pixels(rgb):
        return np.count_nonzero(rgb[:, :, 2].astype(float) - rgb[:, :, 0] > 60)

    assert blue_pixels(second) == blue_pixels(np.asarray(b)) > 100
    reversed_crop = review.matched_detail({"front": [b, a]})
    assert np.array_equal(np.asarray(reversed_crop)[:256, :256], second)


@pytest.mark.parametrize("diagonal", [False, True])
def test_matching_views_favor_a_face_over_a_long_edge_without_hiding_the_only_change(diagonal):
    from PIL import Image

    blank = np.zeros((240, 240, 3), dtype=np.uint8)
    edge = blank.copy()
    face = blank.copy()
    # The edge has more changed pixels. Rotating it must not create a
    # second direction of detail when the same edit is viewed face on.
    if diagonal:
        y, x = np.indices(edge.shape[:2])
        edge[(abs(x - y) <= 6) & (x >= 30) & (x < 210)] = [255, 0, 0]
    else:
        edge[114:127, 30:210] = [255, 0, 0]
    face[98:142, 98:142] = [0, 128, 0]
    assert np.count_nonzero(edge) > np.count_nonzero(face)
    changes = {"edge": [Image.fromarray(blank), Image.fromarray(edge)]}
    single = review.matched_detail(changes)
    assert np.count_nonzero(np.asarray(single)[:256, 256:, 0] == 255) == np.count_nonzero(edge)
    changes["face"] = [Image.fromarray(blank), Image.fromarray(face)]
    comparison = review.matched_detail(changes)
    assert np.count_nonzero(np.asarray(comparison)[:256, 256:, 1] == 128) == np.count_nonzero(face)


def test_hidden_or_unchanged_placements_do_not_generate_extra_detail_images(studio):
    visible, behind = panel(4, 0), panel(1, 30)
    rows = [[("1 - front", [visible], 0, 0)], [("2 - front", [visible, behind], 0, 0)]]
    changes = {}
    review.sheet(studio, rows, changes=changes)
    assert review.matched_detail(changes) is None
    assert review.matched_detail({}) is None


def test_material_key_preserves_identical_cameras_and_aligned_rows(studio, feature):
    from pip_premium.candidate.materials import MaterialViews

    clear = [panel(40, 0) for _ in range(4)]
    for i, p in enumerate(clear):
        p.xyz[0] += i * 20
    solid = [panel(4, 0)]
    materials = MaterialViews()
    sights = [Sightlines([feature], parts) for parts in [clear, solid]]
    rows = [
        [(f"{i} - Front", parts, 0, 0), (f"{i} - Side", parts, 90, 0)]
        for i, parts in enumerate([clear, solid], 1)
    ]
    raw = review.sheet(studio, rows, 340, sights=sights, materials=materials)
    assert raw.tobytes() == review.sheet(studio, rows, 340).tobytes()
    assert list(materials.scores) == ["Front"]
    assert materials.scores["Front"] == pytest.approx(1.6, abs=0.04)
    assert materials.preview().height > 2 * 150
    assert all(len(s.views) == 2 for s in sights)
    assert len(review._materials(materials)) == 2
    assert materials.append_to(raw).height == raw.height + materials.preview().height
    assert review._views(studio, clear)[-2]["text"].startswith("Diagnostic only")
    assert len(review._views(studio, solid)) == 8


def test_art_direction_reads_full_review_evidence_without_authorizing_anything(studio, feature, monkeypatch):
    job = SimpleNamespace(parts=[panel(4, 30)], option=1, code="secret program")
    module = SimpleNamespace(checks=["keep cutout"], details=[feature])
    ref = SimpleNamespace(content=[text("requested inset"), {"type": "image", "source": "customer"}])
    log = []
    session = SimpleNamespace(allocate=lambda *args: log.append(args), event=lambda **kw: log.append(kw))
    notes = ["Raise the inset above the rim", "Separate the two accents"]

    def inspect(meter, query, maximum, reserve, effort):
        assert log == [("section_review", "critique", "0.080")]
        assert maximum == 850 and reserve == 0 and effort == "medium"
        blocks = query["messages"][0]["content"]
        assert blocks[:2] == ref.content and "keep cutout" in blocks[2]["text"]
        assert job.code not in str(blocks)
        assert sum(b["type"] == "image" for b in blocks[2:]) >= 9
        assert any("red inset" in b.get("text", "") and "sq studs" in b["text"] for b in blocks)
        return SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(notes))]
        )

    monkeypatch.setattr(review, "send", inspect)
    assert review.critique(session, studio, ref, module, job) == notes
    assert log[-1] == {"critique": notes}


@pytest.mark.parametrize(
    "reply",
    [
        "not an array",
        '{"approved":true}',
        '[""]',
        '["good", 0]',
        '["a","b","c"]',
        json.dumps(["x" * 501]),
        "max_tokens",
        "budget_section_review",
        "unsettled_request",
    ],
)
def test_optional_critique_never_retries_or_swallows_uncertain_usage(monkeypatch, reply):
    from pip_premium.focus_plan import StopBuild

    session = SimpleNamespace(allocate=lambda *_: None, event=lambda **kw: None)
    seen = []
    monkeypatch.setattr(review, "_views", lambda *_: [])

    def send(_, query, *args):
        seen.append(query)
        assert all(b["text"] for b in query["messages"][0]["content"])
        if reply in ("budget_section_review", "unsettled_request"):
            raise StopBuild(reply)
        stop, body = ("max_tokens", '["valid-looking cut"]') if reply == "max_tokens" else ("end_turn", reply)
        return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=body)])

    monkeypatch.setattr(review, "send", send)
    args = (session, None, SimpleNamespace(content=[text("user")]), None, SimpleNamespace(parts=[]))
    if reply == "unsettled_request":
        with pytest.raises(StopBuild, match=reply):
            review.critique(*args)
    else:
        assert review.critique(*args) == []
    assert len(seen) == 1


@pytest.mark.parametrize("fail_first", [False, True])
def test_two_focused_edits_use_last_checked_design_even_if_one_fails(monkeypatch, fail_first):
    from pip_premium.candidate import build

    pool = [SimpleNamespace(code=str(i), parts=[panel(4, 20 * i)]) for i in range(5)]
    session = SimpleNamespace(sculpt=True, event=lambda **_: None)
    layout = SimpleNamespace(modules=[SimpleNamespace()])
    monkeypatch.setattr(build, "_explore", lambda *a, **kw: (pool[0], ""))
    monkeypatch.setattr(build, "_surface_option", lambda *a: None)
    monkeypatch.setattr(build, "used_mounts", lambda *a: [])
    monkeypatch.setattr(review, "inspection", lambda *a: ("four", []))
    monkeypatch.setattr(review, "proof", lambda *a: "four")
    monkeypatch.setattr(review, "repair_proof", lambda studio, task: "scale " + task.code)

    def critique(*args):
        assert args[-1] is pool[2]
        return ["nose", "tail"]

    calls = []

    def script(meter, content, guidance, remaining, code, *, image, commission, **kwargs):
        calls.append((meter.stage, code, image, commission))
        return str(len(calls))

    def check(session, studio, tasks, plan, program, variants, aliases):
        if fail_first and program == "3":
            raise ValueError("overlap")
        return [pool[int(program)]]

    monkeypatch.setattr(review, "critique", critique)
    monkeypatch.setattr(build, "script", script)
    monkeypatch.setattr(build, "_checked_options", check)
    proposals = build._finish(session, None, None, [], "", [], layout, pool[0], set(), None)
    assert len(calls) == 4
    assert calls[2] == ("finish", "2", "scale 2", sculpt.ADDRESS + "\nVisual evidence: nose")
    previous = "2" if fail_first else "3"
    assert calls[3] == ("pattern", previous, "scale " + previous, sculpt.ADDRESS + "\nVisual evidence: tail")
    assert proposals[-1] is pool[4]
    if fail_first:
        assert pool[3] not in proposals


def test_feature_budget_uses_a_settled_edit_and_protects_later_work(tmp_path):
    from pip_premium.candidate.ledger import Ledger

    db = tmp_path / "costs.sqlite3"
    ledger = Ledger(db)
    assert not ledger.fits_feature()
    for stage, status in [("finish", "max_tokens"), ("pattern", "end_turn")]:
        call = ledger.reserve(stage, "build", 14000, 1, 4800, 0)
        assert not Ledger(db).fits_feature()
        ledger.settle(call, status, {"input_tokens": 14000, "output_tokens": 4800})
        assert Ledger(db).fits_feature() == (status == "end_turn")
    for _ in range(2):
        call = ledger.reserve("another", "build", 15000, 1, 5000, 0)
        ledger.settle(call, "end_turn", {"input_tokens": 15000, "output_tokens": 5000})
    assert not Ledger(db).fits_feature()


@pytest.mark.parametrize("result", ["none", "extra", "valid", "invalid", "budget", "uncertain"])
def test_feature_is_a_single_optional_checked_change(monkeypatch, result):
    from pip_premium.candidate import build
    from pip_premium.focus_plan import StopBuild

    calls = []
    ledger = SimpleNamespace(fits_feature=lambda: result != "none")
    session = SimpleNamespace(
        ledger=ledger, allocate=lambda *args: calls.append(args), event=lambda **_: None
    )
    target = SimpleNamespace(code="original", parts=[panel(4, 10)])
    ref = SimpleNamespace(content=[text("brief")])
    layout = SimpleNamespace(modules=[None])
    candidate = object()

    def inspect(meter, query, *args):
        assert calls == [("final_review", "study_finish", "0.090")]
        assert query["messages"][0]["content"][0] == text("brief")
        if result == "budget":
            raise StopBuild("budget_final_review")
        notes = ["change rim"] * (2 if result == "extra" else 1)
        return SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(notes))]
        )

    def script(meter, context, guidance, remaining, code, **kwargs):
        assert meter.stage == "sculpture" and code == target.code
        assert kwargs["commission"].endswith("change rim") and kwargs["image"] == "scaled drawing"
        calls.append("edit")
        if result == "uncertain":
            raise StopBuild("unsettled_request")
        return "changed"

    def checked(*args):
        assert args[4] == "changed"
        calls.append("verified")
        if result == "invalid":
            raise ValueError("trapped")
        return [candidate]

    monkeypatch.setattr(review, "send", inspect)
    monkeypatch.setattr(review, "_views", lambda *_: [text("full views")])
    monkeypatch.setattr(review, "repair_proof", lambda *_: "scaled drawing")
    monkeypatch.setattr(build, "used_mounts", lambda *_: [])
    monkeypatch.setattr(build, "script", script)
    monkeypatch.setattr(build, "_checked_options", checked)
    args = (session, None, ref, [], "", [], layout, target, set())
    if result == "uncertain":
        with pytest.raises(StopBuild, match="unsettled_request"):
            build._feature(*args)
    else:
        assert build._feature(*args) is (candidate if result == "valid" else None)
    assert calls.count("edit") == int(result in ("invalid", "valid", "uncertain"))
    assert calls.count("verified") == int(result in ("invalid", "valid"))
    assert target.code == "original"
