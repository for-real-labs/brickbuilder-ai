"""Pure guest-packing and host comparison tests, independent of LDraw availability."""

import itertools
import json
from types import SimpleNamespace

import pytest
from pip_premium.candidate import build, corners, sculpt
from pip_premium.candidate.solid import Solid
from pip_premium.geometry import placement


@pytest.fixture
def blank(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    refs = tmp_path / "refs"
    refs.mkdir()
    stock = {pid: [15] for pid in ("85080", "5852", "79491")}
    (refs / "stock.json").write_text(json.dumps(stock))
    body = Solid(SimpleNamespace(name="main", groups={"main": []}))
    body.box(0, 0, 0, 4, 4, 10, 15)
    body.placed = []
    body.place = lambda *args: body.placed.append(args)
    return body


def test_turns_cover_all_sides_and_the_bottom_plate_has_the_correct_diagonal(blank):
    corners.shape_surfaces(blank)
    caps = {(x, z): yaw for pid, x, z, _, _, yaw in blank.placed if pid == 5852}
    assert caps == {(0, 0): 90, (0, 2): 180, (2, 2): 270, (2, 0): 0}
    for pid, x, z, h, color, yaw in blank.placed:
        assert color == 15
        assert yaw == (caps[x, z] - (90 if pid == 79491 else 0)) % 360
        assert h in (1, 2, 5, 8)
    assert len(blank.cells) == 16


@pytest.mark.parametrize("guard", ["flat", "reserved", "cut", "detail", "missing seat"])
def test_rounding_preserves_openings_details_and_anchors(blank, guard):
    if guard == "flat":
        blank.flat.add((1, 1))
    if guard == "reserved":
        blank.covered.add((0, 1, 9))
    if guard == "cut":
        blank.box(0, 0, 0, 1, 1, 10, None)
    if guard == "detail":
        blank.box(1, 1, 9, 1, 1, 1, 4)
    if guard == "missing seat":
        blank.box(0, 1, 0, 1, 1, 8, None)
    initial = {p: c for p, c in blank.cells.items() if max(p[:2]) < 2}
    corners.shape_surfaces(blank)
    assert not any((x, z) == (0, 0) for _, x, z, *_ in blank.placed)
    assert initial == {p: c for p, c in blank.cells.items() if max(p[:2]) < 2}


def test_rounded_stacks_consume_only_complete_available_lots(blank, tmp_path):
    (tmp_path / "refs/inventory.csv").write_text("id,color,count\n79491,15,4\n85080,15,5\n5852,15,4\n")
    blank.m.groups["main"].append("1 15 10 8 30 1 0 0 0 1 0 0 0 1 85080.dat")
    corners.shape_surfaces(blank)
    assert sum(pid == 85080 for pid, *_ in blank.placed) == 4
    assert sum(pid == 5852 for pid, *_ in blank.placed) == 2


def test_unstocked_transition_never_lands_a_notched_wall_on_solid_studs():
    assert corners._courses([1] * 6, 2, {"5852": [1], "85080": [1]}) == [(5852, 2, 1)]
    assert corners._courses([1] * 6, 2, {"5852": [4], "85080": [1]}) == []


@pytest.mark.parametrize("outcome", ["failed", "duplicate", "accepted"])
def test_optional_surface_compares_the_latest_checked_design_and_keeps_the_checkpoint(monkeypatch, outcome):
    events = []
    session = SimpleNamespace(event=lambda **kw: events.append(kw))
    pool = [
        SimpleNamespace(
            code=f"def design(f):\n  f.box(0,0,0,2,2,2,{c})",
            parts=[placement(f"1 {c} 10 0 10 1 0 0 0 1 0 0 0 1 3022.dat")],
            option=3,
        )
        for c in (0, 1, 2)
    ]
    assert sculpt.rounded(sculpt.rounded(pool[-1].code)) is None

    def proposals(studio, tasks, plan, code, **opts):
        assert not opts["organize"] and opts["compare"] is pool[1]
        assert code == sculpt.rounded(pool[1].code)
        if outcome == "failed":
            raise ValueError("invalid mounting")
        return [pool[2] if outcome == "accepted" else pool[0]]

    monkeypatch.setattr(build, "proposals", proposals)
    result = build._surface_option(session, None, [], None, pool[:2], set())
    assert result is (pool[2] if outcome == "accepted" else None)
    if outcome == "failed":
        assert "invalid mounting" in events[-1]["surface_skipped"]


@pytest.mark.parametrize(
    "issue,expected",
    [
        ("angle the layered feathers", {"fan", "sweep", "vane", "fringe"}),
        ("extend the tusks and curl the segmented trunk", {"horn", "jointed"}),
        ("rake the windshield into the cabin", {"visor", "roof"}),
        ("enlarge drivers and connecting rods", {"drivers", "track", "rotors"}),
        ("smooth the molded flank transition", {"loft", "shell", "plaque"}),
        ("round the headlamp and recess the dial", {"optic", "medallion"}),
        ("expose the clockwork gears", {"gears", "gear"}),
    ],
)
def test_visual_repairs_restore_missing_techniques_only_from_available_methods(issue, expected):
    from pip_premium.focus_plan import text

    labels = [f"f.{name}(x)" for name in sorted(expected | {"unused"})]
    spec = text("Measured construction tools\n" + "\n".join(labels))
    photo = {"type": "image", "source": "reference"}
    result = sculpt.repair_context([photo, spec], "B=f.box", "Visual repair: " + issue)
    assert result[0] is photo
    assert set(result[-1]["text"].splitlines()) == {f"f.{name}(x)" for name in expected}
    assert "f.unused" in spec["text"]


def test_repair_studies_match_feature_and_are_bounded():
    from pip_premium.candidate.studies import Studies

    studio = SimpleNamespace(ws=SimpleNamespace(read=lambda _: "{}"), shelf=None)
    features = [
        {"feature": "front lights", "parts": "round tile"},
        {"feature": "raked windscreen", "parts": "glass"},
        {"feature": "layered wing", "parts": "wedge plate"},
    ]
    refs = Studies(studio, features)
    refs.examples = lambda i: [({"id": i}, "first"), ({"id": i}, "second")]
    seen = set()
    assert not refs.repair("make the front better", seen)
    assert refs.repair("angle the windshield", seen)[1:] == [{"type": "text", "text": '{"id":1}'}, "first"]
    assert not refs.repair("windshield", seen)
    assert refs.repair("separate the feathers", seen)[-1] == "first"
    assert seen == {1, 2}
    assert not refs.repair("lights", seen)


@pytest.mark.parametrize(
    "yaw,pitch,across,vertical,sign",
    [(0, 0, "X", "H", 1), (180, 0, "X", "H", -1), (90, 0, "Z", "H", 1), (0, 90, "X", "Z", 1)],
)
def test_repair_rulers_follow_measured_extents_and_camera(yaw, pitch, across, vertical, sign):
    import numpy as np
    from pip_premium.candidate.drawing import ticks
    from pip_premium.render import framing

    lib = SimpleNamespace(bounds=lambda _: np.array([[-100, -80, -100], [100, 80, 100]]))
    part = placement("1 1 0 0 0 1 0 0 0 1 0 0 0 1 3022.dat")
    frame = framing(lib, [part], yaw, pitch, 300)
    name, h = ticks(frame, 0)
    assert name == across and len(h) >= 4
    assert all(sign * (x2 - x1) > 0 for (_, x1), (_, x2) in itertools.pairwise(h))
    assert abs(dict(h)[0] - frame[-2] / 4) <= 1
    name, v = ticks(frame, 1)
    assert name == vertical
    assert all(y2 < y1 for (_, y1), (_, y2) in itertools.pairwise(v))
    assert abs(dict(v)[0] - frame[-1] / 4) <= 1
    with pytest.raises(ValueError, match="axis-aligned"):
        ticks(framing(lib, [part], 32, 22, 300), 0)


def test_repair_drawing_uses_the_selected_geometry(monkeypatch):
    from pip_premium.candidate import review

    selected = SimpleNamespace(parts=[object()])
    studio = SimpleNamespace(lib=object())
    monkeypatch.setattr(review, "drawing", lambda lib, parts: (lib, parts))
    monkeypatch.setattr(review, "encode_image", lambda x: x)
    assert review.repair_proof(studio, selected) == (studio.lib, selected.parts)


def test_capacity_report_includes_limit_and_unavailable_colors():
    from pip_premium.candidate.stock import capacity

    studio = SimpleNamespace(ws=SimpleNamespace(read=lambda _: '{"87087":[0,15],"3024":[3]}'))
    parts = [
        placement(f"1 3 {x * 20} 0 0 1 0 0 0 1 0 0 0 1 {pid}.dat")
        for x, pid in enumerate(["87087", "3024", "87087"])
    ]
    report = capacity(studio, parts, 2)
    assert "Packed 3" in report and "Remove at least 1" in report
    assert "87087/3 x2" in report and "3024/3" not in report


def test_economy_retry_only_after_a_size_failure_and_still_checks_stock(monkeypatch):
    from pip_premium.candidate import stock

    phases = []
    layout = SimpleNamespace(modules=[SimpleNamespace(name="fixture")])
    monkeypatch.setattr(stock, "requested_shapes", lambda *_: {})
    studio = SimpleNamespace(ws=SimpleNamespace(references={}), exceeds_cap=True)

    def guest(_studio, _script, *, recipes_json=None):
        assert recipes_json is None
        return "0 FILE main.ldr\n1 3 10 0 10 1 0 0 0 1 0 0 0 1 87087.dat"

    monkeypatch.setattr(build.systems, "run_guest", guest)

    def fit(studio, tasks, groups, title, code, option):
        phases.append(option)
        if option == 6 or not studio.exceeds_cap:
            raise ValueError("wrong color for the selected mounting brick")
        raise ValueError("Reduce the model to 1 pieces or fewer.")

    monkeypatch.setattr(build, "_fit", fit)
    with pytest.raises(ValueError, match="Compact packing .*wrong color"):
        build.proposals(studio, [], layout, "def design(f):\n    pass")
    assert phases == [3, 0, 6, 1]
    phases.clear()
    studio.exceeds_cap = False
    with pytest.raises(ValueError, match="wrong color"):
        build.proposals(studio, [], layout, "def design(f):\n    pass")
    assert phases == [3, 0, 1]


def test_older_visual_variant_is_skipped_and_glazing_can_enter_only_once(monkeypatch):
    def task(color):
        parts = [placement(f"1 {color} {x} 0 10 1 0 0 0 1 0 0 0 1 3024.dat") for x in (10, 30)]
        return SimpleNamespace(code="def design(f):\n    f.visor(0,0,1,4,1)", parts=parts)

    original, top, flush = map(task, range(3))
    history = build._ReviewHistory()
    history.remember([original, top])
    duplicate = task(0)
    duplicate.parts.reverse()
    calls = []

    def propose(s, tasks, plan, code, **kwargs):
        assert "f.flush_glazing = True" in code and kwargs["compare"] is top
        calls.append(1)
        return [flush]

    monkeypatch.setattr(build, "proposals", propose)
    session = SimpleNamespace(event=lambda **_: None)

    def choose():
        return history.alternatives(session, None, [], None, top, [duplicate], set(), "Lower the roof")

    chosen = choose()
    assert len(chosen) == 2 and chosen[0] is top and chosen[1] is flush
    history.remember(chosen)
    assert choose() == [top] and calls == [1]


@pytest.mark.parametrize(
    "constraint", ["none", "quantity", "cut", "paint", "covered", "flat", "occupied", "missing"]
)
def test_automatic_rings_respect_stock_clearance_and_design_intent(blank, constraint):
    from pip_premium.candidate.rings import polish_rings

    blank.cells.clear()
    blank.oval(1, 2, 3, 8, 8, 5, 15)
    blank.oval(2, 3, 4, 6, 6, 4, None)
    blank.box(4, 5, 4, 2, 2, 7, 0)
    stock = {str(pid): [15] for pid in [30565, 48092, 27507]}
    limits = {(pid, 15): 4 for pid in stock}
    if constraint == "quantity":
        limits["48092", 15] = 3
    elif constraint == "cut":
        blank.box(4, 2, 6, 1, 1, 1, None)
    elif constraint == "paint":
        blank.box(4, 2, 6, 1, 1, 1, 71)
    elif constraint == "covered":
        blank.covered.add((4, 2, 7))
    elif constraint == "flat":
        blank.flat.add((4, 2))
    elif constraint == "occupied":
        blank.box(4, 2, 8, 1, 1, 1, 15)
    elif constraint == "missing":
        stock.pop("27507")
    initial = (blank.cells.copy(), limits.copy())
    polish_rings(blank, stock, limits)
    if constraint != "none":
        assert not blank.placed
        assert (blank.cells, limits) == initial
        return
    assert len(blank.placed) == 12 and not any(limits.values())
    assert len(blank.cells) == 28 and set(blank.cells.values()) == {0}
    assert {p[3] for p in blank.placed} == {3, 4, 7}


def test_repair_ring_requires_matched_stock_and_takes_only_bounded_dimensions(blank):
    from pip_premium.candidate.rings import ring

    stock = {"30565": [0, 15], "48092": [0, 72], "27507": [72]}
    assert not sculpt._rings(stock)
    stock["27507"].append(0)
    assert "{8: [0]}" in sculpt._rings(stock)
    assert "ring" in sculpt._repair_methods("Finish the lip of the hollow bowl")
    for w, courses in ((5, 1), (6, 0), (8, 9), (4, 1.5), (6, True)):
        with pytest.raises(ValueError, match="diameter"):
            ring(blank, 0, 0, 0, w, 15, courses, None)
    assert not blank.placed


def test_rim_repair_is_specific_and_fits_within_existing_review(monkeypatch):
    def task(color):
        return SimpleNamespace(
            code="def design(f):\n    f.oval(0,0,1,6,6,4,None)",
            parts=[placement(f"1 {color} 0 0 0 1 0 0 0 1 0 0 0 1 3024.dat")],
        )

    top, new, other, rim = map(task, range(4))
    history = build._ReviewHistory()
    history.remember([top])
    attempts = []

    def propose(s, tasks, plan, code, **kwargs):
        attempts.append(code)
        assert "f.rounded = True" in code and kwargs["compare"] is top
        return [rim]

    monkeypatch.setattr(build, "proposals", propose)
    session = SimpleNamespace(event=lambda **_: None)

    def choose(rows, issue="Smooth the bowl"):
        return history.alternatives(session, None, [], None, top, rows, set(), issue)

    assert choose([new], "Remove the wheels") == [top, new]
    assert choose([new, other]) == [top, new, other]
    assert choose([new, new]) == [top, new, rim]
    assert choose([new]) == [top, new]
    assert len(attempts) == 1


def test_arch_repair_requires_a_relevant_interface_and_no_duplicate_switch():
    code = "def design(f):\n    f.axle(-4,6,8, guard = 1)"
    assert not list(sculpt.finish_variants(code, "Refit the interior"))
    assert not list(sculpt.finish_variants(code.replace(", guard = 1", ""), "slope the hood"))
    [(name, alt)] = sculpt.finish_variants(code, "Close front fender gaps")
    assert name == "arch" and "f.low_arch = True" in alt
    assert not list(sculpt.finish_variants(alt, "Soften the wheel arches"))


def test_low_arch_keeps_adjacent_deck_without_filling_cutouts(monkeypatch):
    from pip_premium.candidate import solid

    monkeypatch.setattr(solid, "wheel", lambda *args: None)
    body = Solid(None)
    body.place = lambda *args: None
    body.box(3, 0, 0, 4, 4, 7, 1)
    body.box(3, 1, 4, 1, 1, 3, None)
    body.box(4, 2, 7, 1, 1, 4, 1)
    cells = body.cells.copy()
    body._axle(0, 2, 10, 0, 71, False, 1, False, True)
    assert (3, 0) in body.flat and (6, 3) in body.flat
    assert (3, 1) not in body.flat and (4, 2) not in body.flat
    assert {k: v for k, v in cells.items() if k[2] >= 4} == {k: v for k, v in body.cells.items() if k[2] >= 4}


@pytest.mark.parametrize(
    "phase,partial,expected", [(3, False, 0), (5, False, 1), (4, False, 1), (5, True, 0)]
)
def test_retry_keeps_a_full_bearing_deck_and_rebuilds_a_missing_one(monkeypatch, phase, partial, expected):
    from pip_premium.candidate import solid

    monkeypatch.setattr(solid, "wheel", lambda *args: None)
    body = Solid(None, phase)
    body.box(-1, 0, 1, 2, 8, 1, 1)
    if partial:
        body.box(-1, 2, 1, 1, 1, 1, None)
    body._axle(-3, 3, 6, 0, 71, False, None, False, False)
    assert {body.cells[i, j, 1] for i in [-1, 0] for j in [2, 3]} == {expected}


@pytest.mark.parametrize("yaw", [0, 90, 180, 270])
@pytest.mark.parametrize("width,ends", [(4, 1), (6, 2), (8, 2)])
def test_inlaid_band_preserves_end_colors_and_alignment(monkeypatch, yaw, width, ends):
    from pip_premium.candidate import panels

    captured = []
    monkeypatch.setattr(panels, "plaque", lambda *args: captured.append(args))
    colors = list(range(width))
    panels.inlaid_band(None, -3, 7, 4, yaw, colors, 0, 71)
    ((*args, details),) = captured
    assert args == [None, -3, 7, 4, yaw, width, 1, 0]
    assert colors == list(range(width))
    faces = colors[::-1] if yaw in (90, 180) else colors
    assert [color for pid, _, _, color in details if pid == 98138] == faces[:ends] + faces[-ends:]
    assert [d for d in details if d[0] == "2412b"] == [
        ("2412b", i, 0, 71) for i in range(ends, width - ends, 2)
    ]


def test_inlay_alternative_targets_uniform_strips_and_preserves_hand_drawn_marks(blank):
    from pip_premium.candidate import panels

    code = "def design(f):\n    f.band(0,0,0,0,[4]*8)"
    assert not list(sculpt.finish_variants(code, "smooth the roof"))
    [(kind, program)] = sculpt.finish_variants(code, "Separate the rear lights")
    assert kind == "inlay" and "f.inset_bands = True" in program
    assert not list(sculpt.finish_variants(program, "refine the grille"))
    blank.inset_bands = True
    for colors in ([4, 15] * 3, [4, 4], [4] * 6):
        blank.band(0, 0, 0, 0, colors, base=1)
    blank.band(0, 0, 0, 0, [4] * 6, base=1, grille=71)
    assert [m for m, _ in blank.features] == ["band", "band", "inlay", "inlay"]
    assert [params[-1] for _, params in blank.features[-2:]] == [1, 71]
    with pytest.raises(ValueError, match="grille color"):
        panels.inlaid_band(blank, 0, 0, 0, 0, [4] * 5, 0, 71)


def test_repair_band_retains_the_measured_plate_palette():
    from pip_premium.focus_plan import text

    labels = (
        "Measured construction tools\nf.plaque() matching base colors 4x1 [15]\nf.band() grille\nf.unused()"
    )
    compact = sculpt.repair_context([text(labels)], "f.band(0,0,0,0,[1]*4)", "Missing plate")
    assert compact[-1]["text"].splitlines() == ["f.plaque() matching base colors 4x1 [15]", "f.band() grille"]


@pytest.fixture
def upright(blank, tmp_path):
    blank.cells.clear()
    blank.oval(-3, 2, 0, 6, 6, 6, 15)
    (tmp_path / "refs/stock.json").write_text(
        json.dumps({"85080": [15, 4], "79491": [15], "27925": [15]})
    )
    return blank


def test_upright_curves_follow_only_rasterized_steps_and_keep_color_bands(upright):
    for cell in list(upright.cells):
        if 2 <= cell[2] < 5:
            upright.cells[cell] = 4
    corners.round_walls(upright)
    assert len(upright.placed) == 12
    for x, z, yaw in ((-3, 2, 90), (-3, 6, 180), (1, 2, 0), (1, 6, 270)):
        assert (79491, x, z, 1, 15, (yaw - 90) % 360) in upright.placed
        assert (85080, x, z, 2, 4, yaw) in upright.placed
        assert (27925, x, z, 5, 15, yaw) in upright.placed
    assert all(upright.cells[x, z, 0] == 15 for x, z in ((-2, 2), (-3, 3)))


@pytest.mark.parametrize("obstacle", ["square", "cut", "flat", "seat", "color", "overhang"])
def test_upright_curves_keep_requested_geometry(upright, obstacle):
    if obstacle == "square":
        upright.box(-3, 2, 0, 1, 1, 6, 15)
    elif obstacle == "cut":
        upright.box(-3, 2, 0, 1, 1, 6, None)
    elif obstacle == "flat":
        upright.flat.add((-2, 3))
    elif obstacle == "seat":
        upright.covered.add((-3, 3, 3))
    elif obstacle == "color":
        upright.box(-2, 3, 3, 1, 1, 1, 0)
    else:
        upright.box(-3, 3, 0, 1, 1, 2, None)
    before = dict(upright.cells)
    corners.round_walls(upright)
    assert not any((x, z) == (-3, 2) for _, x, z, *_ in upright.placed)
    assert all(upright.cells.get(k) == v for k, v in before.items() if k[0] < -1 and k[1] < 4)


def test_upright_curves_require_complete_stock_before_removing_material(upright, tmp_path):
    (tmp_path / "refs/inventory.csv").write_text(
        "id,color,count\n79491,15,4\n85080,15,2\n27925,15,4\n"
    )
    upright.m.groups["main"].append("1 15 10 8 30 1 0 0 0 1 0 0 0 1 85080.dat")
    corners.round_walls(upright)
    assert len(upright.placed) == 3
    assert sum(pid == 85080 for pid, *_ in upright.placed) == 1
    assert len(upright.protected) == 20


def test_upright_curves_leave_both_ties_for_the_second_bond(upright):
    upright.phase = 5
    corners.round_walls(upright)
    assert len(upright.placed) == 8
    assert all(h in (1, 2) for _, _, _, h, *_ in upright.placed)
    assert upright.cells[-2, 2, 0] == upright.cells[-2, 2, 5] == 15


def test_vertical_finish_never_changes_the_original_or_forces_a_second_edit():
    code = "def design(f):\n    f.oval(0,0,0,6,6,8,15)"
    [(name, variant)] = sculpt.finish_variants(code, "The outline has stair steps")
    assert name == "walls"
    assert "f.round_walls = True" in variant and "round_walls" not in code
    assert not list(sculpt.finish_variants(variant, "Round that wall"))
    assert not list(sculpt.finish_variants(code, "Fix the color scheme"))


@pytest.mark.parametrize("outcome", ["approved_original", "approved_edit", "no_change", "bad_fit"])
def test_revision_can_only_accept_a_distinct_valid_edit(tmp_path, monkeypatch, outcome):
    from pip_premium.candidate import review
    from pip_premium.candidate.ledger import Ledger
    from pip_premium.focus_plan import StopBuild

    original, changed = (
        SimpleNamespace(
            code=f"def design(f):\n    f.box(0,0,0,1,1,3,{color})",
            parts=[placement(f"1 {color} 10 0 10 1 0 0 0 1 0 0 0 1 3005.dat")],
            adjusted_seats=(),
        )
        for color in (1, 15)
    )
    events, votes, checks = [], [], []
    ledger = Ledger(tmp_path / "reviews.sqlite3")
    vote_id = ledger.reserve("check_0", "section_review", 2400, 1, 850, 0)
    ledger.settle(vote_id, "tool_use", {"input_tokens": 2400, "output_tokens": 130})
    session = SimpleNamespace(
        sculpt=True,
        ledger=ledger,
        event=lambda **event: events.append(event),
    )
    layout = SimpleNamespace(modules=[SimpleNamespace(name="case")], lift=False)
    monkeypatch.setattr(review, "repair_proof", lambda *_: "checked")
    monkeypatch.setattr(sculpt, "context", lambda *_: ([], []))
    monkeypatch.setattr(build, "script", lambda *_a, **_kw: changed.code)

    def propose(*args, **kw):
        assert kw["locked"]
        if outcome == "bad_fit":
            raise ValueError("insufficient support")
        return [original if outcome == "no_change" else changed]

    def vote(*args, correction):
        assert correction == "Improve finish"
        votes.append(args[-2])
        assert args[-2] == [original, changed]
        return changed if outcome == "approved_edit" else original

    monkeypatch.setattr(build, "proposals", propose)
    monkeypatch.setattr(review, "select", vote)
    monkeypatch.setattr(build.repeats, "factor", lambda s, ts, task, name: task)
    monkeypatch.setattr(build.assembly, "final", lambda s, ts, lift: checks.append(ts))
    args = (session, None, None, None, layout, [], "", set())
    if outcome == "approved_edit":
        assert build.design(*args, old=original, feedback="Improve finish") is changed
        assert checks == [[changed]]
    else:
        with pytest.raises(StopBuild, match="task_not_verified"):
            build.design(*args, old=original, feedback="Improve finish")
        assert not checks
    assert len(votes) == int(outcome.startswith("approved"))
    assert any(e.get("unchanged_rejection") for e in events) == (outcome == "approved_original")


def test_unit_inventory_counts_each_reachable_instance(tmp_path, monkeypatch):
    from pip_premium import kit
    from pip_premium.candidate.laminate import inventory

    monkeypatch.chdir(tmp_path)
    refs = tmp_path / "refs"
    refs.mkdir()
    (refs / "inventory.csv").write_text("id,color,count\n3022,1,4\n")
    model = kit.Model()
    pod = model.child("lamp housing")
    lens = pod.child("front lens")
    lens.add(3022, 1, 0, 0, 0)
    pod.put(lens)
    pod.put(lens, 2)
    assert inventory(model) == {("3022", 1): 4}
    model.put(pod)
    model.put(pod, 4)
    assert inventory(model) == {("3022", 1): 0}
    model.put(pod, 8)
    with pytest.raises(ValueError, match="Inventory exceeded"):
        inventory(model)
    cycle = kit.Model()
    cycle.put(cycle)
    with pytest.raises(ValueError, match="cyclic"):
        inventory(cycle)


def test_unit_uses_the_actual_local_plate_and_owns_its_mounts():
    from pip_premium import kit

    body = Solid(kit.Model())
    for name in ["../a", "X.ldr", "Ü", "", "a\nb"]:
        with pytest.raises(ValueError, match="name"):
            body.unit(name, 2, 4)
    with pytest.raises(ValueError, match="single stocked"):
        body.unit("pod", 3, 3)
    cap = body.unit("cap", 2, 4, 72)
    assert cap.foot[0] == "3020.dat" and cap.foot[1] == (20, -8, 40)
    assert body.unit("Cap", 2, 2, 72).m.name != cap.m.name
    with pytest.raises(ValueError, match="parent"):
        cap.mount(cap, 0, 0, 0)
    with pytest.raises(ValueError, match="quarter turn"):
        body.mount(cap, 0, 0, 0, 60)
    with pytest.raises(ValueError, match="anchors"):
        body.mount(body.unit("narrow", 1, 2), 0, 0, 0, wall=0)


def test_unit_palette_and_repair_keep_local_tool_names():
    from pip_premium.candidate import samples
    from pip_premium.focus_plan import text

    stock = {"3022": [1], "3021": [2]}
    info = samples.unit_tool(stock)
    assert "f.mount" in info and "(2, 2)" in info
    assert "(3, 2)" not in info and "wall=c" not in info
    assert samples.unit_tool({}) == ""
    assert "wall=c" in samples.unit_tool({**stock, "87087": [0]})
    tools = "plan\nMeasured construction tools\nf.unit() f.mount()\nf.rod()\nf.seat()"
    compact = sculpt.repair_context([text("request"), text(tools)], "u=f.unit('x',2,1)\nu.rod()", "")
    assert "f.rod" in compact[-1]["text"] and "f.unit" in compact[-1]["text"]
    assert "f.seat" not in compact[-1]["text"]


def test_pair_probes_promote_real_hardware_and_preserve_alternative_joins():
    from pip_premium.candidate.studies import _preferred_pairs

    names = ["Plate"] * 8 + ["Wheel", "Tyre"]
    rows = [{"name": name, "joins": [i - 1, i + 1]} for i, name in enumerate(names)]
    rows[-1]["joins"].pop()
    assert _preferred_pairs(rows, "plate") == [(i, i + 1) for i in range(6)]
    picked = _preferred_pairs(rows, "wheel tire")
    assert picked[:2] == [(8, 9), (7, 8)]
    assert picked[2:] == [(i, i + 1) for i in range(4)]


def test_study_cards_charge_only_selected_mounts_and_stop_after_three_distinct_options():
    from pip_premium.candidate.studies import MOUNTS, Studies

    ws = SimpleNamespace(references={}, read=lambda name: "{}")
    lib = SimpleNamespace(titles={"a.dat": "Plate", "b.dat": "Grille Tile"})
    f = {"feature": "opening", "parts": "grille", "set": "case"}
    refs = Studies(SimpleNamespace(lib=lib, ws=ws, shelf=None), [f])
    refs.ranked["opening"] = [(str(i), "part") for i in range(5)]
    visited = []

    def card(index, path, section):
        visited.append(path)
        name = "a" if path in ("0", "1", "2") else "b"
        recipe = {"mount": {"key": int(path)}}
        return ("0" if path == "1" else path), {"pairLDU": {"ids": [name]}}, path, "credit", recipe

    refs.example = card
    choices = refs.examples(0)
    assert next(choices)[1] == "3"
    assert list(refs.mounts) == ["3"] and list(refs.credits) == [("3", "part")]
    assert [img for _, img in choices] == ["0"]
    assert visited == ["0", "1", "2", "3"]
    assert set(json.loads(ws.references[MOUNTS])) == {"0", "3"}


@pytest.mark.parametrize("existing", [True, False])
def test_study_cache_holds_derived_cards_and_preserves_user_supplied_sources(existing):
    from pip_premium.candidate.studies import Studies

    raw = "0 FILE root.ldr\n0 FILE child.ldr\n"
    workspace = {"ref": raw} if existing else {}
    loads = []

    def load(path):
        loads.append(path)
        return workspace.setdefault(path, raw)

    ws = SimpleNamespace(references=workspace, read=lambda name: "{}")
    refs = Studies(SimpleNamespace(ws=ws, shelf=None, load_reference=load), [])

    def credit(index, path, section, data):
        return workspace[path].splitlines()[1]

    refs._card = credit
    for _ in range(2):
        assert refs.example(0, "ref", "child.ldr") == "0 FILE child.ldr"
    assert workspace == ({"ref": raw} if existing else {})
    assert loads == ["ref"]


@pytest.mark.parametrize("guard", ["cut", "seat", "paint", "corner", "stock", "separation"])
def test_ribbed_courses_preserve_cuts_seats_painted_detail_and_limited_stock(blank, tmp_path, guard):
    blank.cells.clear()
    blank.ribbed = "banded"
    stock = {"4032a": [72], "65138": [0], "35480": [72]}
    folder = tmp_path / "refs"
    (folder / "stock.json").write_text(json.dumps(stock))
    for h in (0, 3):
        z = 3 if h == 3 and guard == "separation" else 0
        blank.oval(0, z, h, 4, 4, 3, 0)
        blank.oval(0, z, h, 4, 4, 1, 72)
        if guard == "cut":
            blank.box(0, z + 1, h, 1, 1, 1, None)
        if guard == "seat":
            blank.covered.add((1, z + 2, h + 2))
        if guard == "paint":
            blank.box(2, z, h + 1, 1, 1, 1, 71)
        if guard == "corner":
            blank.box(0, z, h, 1, 1, 1, 72)
    if guard == "stock":
        (folder / "inventory.csv").write_text("id,color,count\n65138,0,2\n4032a,72,2\n35480,72,3\n")
    before = blank.cells.copy()
    corners.ribbed_sections(blank)
    assert not blank.placed and blank.cells == before


def test_ribbed_profile_treats_only_relevant_repairs_and_preserves_explicit_designs():
    code = "def design(f):\n    for i in range(4): f.oval(0,i,3*i,4,4,3,0)"
    proposal = dict(sculpt.finish_variants(code, "Stacked blocky structure"))
    assert "f.ribbed = 'banded'" in proposal["ribs"]
    assert "ribs" not in dict(sculpt.finish_variants(code, "Expand the opening"))
    assert "ribs" not in dict(sculpt.finish_variants(proposal["ribs"], "Taper the segmented structure"))


def test_measured_variation_can_keep_an_independent_visual_edit(monkeypatch):
    def chain(color, width):
        code = (
            "def design(f):\n"
            f"    f.box(0,0,0,{width},8,5,72)\n"
            "    f.links(0,0,5,0,[0,45,90,90,45],72,297,taper=70)"
        )
        parts = [placement(f"1 {color} 0 0 0 1 0 0 0 1 0 0 0 1 3024.dat")]
        return SimpleNamespace(code=code, parts=parts)

    original, larger, smooth = chain(1, 3), chain(2, 4), chain(3, 4)
    history = build._ReviewHistory()
    history.remember([original])

    def propose(s, tasks, plan, code, **kwargs):
        assert kwargs["compare"] is larger and kwargs["locked"]
        assert "f.graduated_links = True" in code and "0,0,0,4,8" in code
        return [smooth]

    monkeypatch.setattr(build, "proposals", propose)
    session = SimpleNamespace(event=lambda **_: None)
    choices = history.alternatives(
        session, None, [], None, original, [larger], set(), "Close gaps in the tapered links", locked=True
    )
    assert choices == [original, larger, smooth]
