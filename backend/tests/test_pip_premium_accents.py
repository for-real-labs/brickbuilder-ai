"""Extra detail is optional. No model output grants placement or approval."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from pip_premium import agent
from pip_premium.candidate import accents, build
from pip_premium.candidate.ledger import Meter
from pip_premium.candidate.sites import Seat
from pip_premium.focus_plan import StopBuild, text
from pip_premium.geometry import Piece

WALL = "def design(f):\n    f.box(0,0,0,8,6,12,1)"
SLOTS = [Seat(0, 0, 3, 0, 6, 2, 1), Seat(0, 5, 3, 180, 6, 2, 1), Seat(1, 0, 3, 90, 4, 1, 1)]
PALETTE = {1: "Blue", 71: "Light grey"}
STOCK = {pid: list(PALETTE) for pid in ("3070b", "18674", "98138", "2412b", "50950", "3069b")}
MOTIF = {"sites": [0, 1], "field": 1, "parts": [["2412b", 1, 0, 71, 90]]}


@pytest.mark.parametrize(
    "invalid",
    [
        {"sites": [-1]},
        {"sites": [True]},
        {"sites": [3]},
        {"sites": [1, 1]},
        {"sites": [0, 2]},
        {"field": 0},
        {"paint": [[0, 0, 8, 1, 71]]},
        {"paint": [[0, 0, 1, 2, 0]]},
        {"paint": [[0, 0, 1, 1.0, 1]]},
        {"parts": [["18674", 0, 0, 71, 0]]},
        {"parts": [["18674", 0, 0, 71, 0, 0]]},
        {"parts": [["2412b", 0, 0, 71, 270], ["98138", 0, 1, 71, 0]]},
        {"parts": [["50950", 4, 1, 1, 90]]},
        {"parts": [["2412b", 2, 0, 71, 45]]},
        {"parts": [["98138", 1, 0, 71, 0, 1]]},
        {"parts": [["15068", 4, 0, 71, 0]]},
        {"parts": [["3070b'); raise Exception()", 1, 0, 71, 0]]},
        {"code": "unexpected"},
    ],
)
def test_malformed_or_unavailable_parts_never_reach_the_guest(invalid):
    with pytest.raises(ValueError):
        accents.compose(WALL, SLOTS, PALETTE, STOCK, json.dumps([MOTIF | invalid]))


def test_repeat_uses_the_same_tiles_and_preserves_source():
    code = accents.compose(WALL, SLOTS, PALETTE, STOCK, json.dumps([MOTIF]))
    assert code.count("f.plaque(") == 1
    assert code.count("('2412b', 1, 0, 71, 90)") == 1
    assert code.count("('3069b', 2, 0, 1, 0)") == 1
    assert repr([tuple(site) for site in SLOTS[:2]]) in code
    shadow = WALL + "\n    panel_site = 1"
    safe = accents.compose(shadow, SLOTS, PALETTE, STOCK, json.dumps([MOTIF]))
    assert "for panel_site_ " in safe and safe.endswith("panel_site = 1")
    assert code.endswith(WALL.splitlines()[1])
    assert accents.compose(WALL, SLOTS, PALETTE, STOCK, "[]") is None
    for count in (2, 3):
        with pytest.raises(ValueError):
            accents.compose(WALL, SLOTS, PALETTE, STOCK, json.dumps([MOTIF] * count))


@pytest.fixture
def trial(tmp_path, monkeypatch):
    session = Meter(None, tmp_path)
    target = SimpleNamespace(parts=[SimpleNamespace(color=c) for c in PALETTE], code=WALL)
    ref = SimpleNamespace(content=[text("original brief")])
    studio = SimpleNamespace(
        ws=SimpleNamespace(read=lambda path: json.dumps(STOCK)),
        lib=SimpleNamespace(colors={c: [name] for c, name in PALETTE.items()}, opacity={}),
    )
    monkeypatch.setattr(accents, "sites", lambda *_: SLOTS)
    monkeypatch.setattr(accents, "diagram", lambda *_: Image.new("RGB", (10, 10)))
    session.count = lambda _: 1000
    return session, studio, target, ref


@pytest.mark.parametrize("reason", ["end_turn", "max_tokens"])
def test_design_uses_build_bucket_once_and_discards_truncation(trial, reason):
    session, studio, target, ref = trial
    usage = {
        "input_tokens": 900,
        "output_tokens": 145,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }

    def invoke(request, maximum, effort, **kw):
        data = request["messages"][0]["content"]
        assert data[0] == ref.content[0]
        assert "Sites" in data[1]["text"] and "50950" in data[1]["text"] and "15068" not in data[1]["text"]
        assert maximum == 1200 and effort == "low"
        return SimpleNamespace(
            model=agent.MODEL,
            stop_reason=reason,
            usage=SimpleNamespace(model_dump=lambda **kw: usage),
            content=[SimpleNamespace(type="text", text=json.dumps([MOTIF]))],
        )

    session._invoke = invoke
    result = accents.option(session, studio, target, ref.content)
    assert bool(result) == (reason == "end_turn")
    assert session.spent == session.ledger.spent("build") == agent.price(usage)
    (row,) = session.ledger.summary()
    assert (row["stage"], row["images"], row["status"]) == ("inlays", 1, reason)


def test_design_skips_narrow_surfaces_and_insufficient_funds(trial, monkeypatch):
    session, studio, target, ref = trial
    session.count = lambda _: 200000
    assert accents.option(session, studio, target, ref.content) is None
    session.count = lambda _: 1000
    monkeypatch.setattr(accents, "sites", lambda *_: SLOTS[2:])
    assert accents.option(session, studio, target, ref.content) is None
    monkeypatch.setattr(session.ledger, "spent", lambda bucket: accents.CAPS["build"])
    assert accents.option(session, None, None, ref.content) is None
    assert not session.ledger.summary()


def test_failed_fit_keeps_draft_and_unsettled_request_stops_work(trial, monkeypatch):
    session, studio, target, ref = trial
    monkeypatch.setattr(accents, "option", lambda *_: "invalid shell")

    def reject(*args, **kwargs):
        assert kwargs["compare"] is target
        raise ValueError("No attachment")

    monkeypatch.setattr(build, "proposals", reject)
    assert build._inlays(session, studio, ref, [], None, target, set()) is None
    assert target.code == WALL

    def uncertain(*args):
        raise StopBuild("unsettled_request")

    monkeypatch.setattr(accents, "option", uncertain)
    with pytest.raises(StopBuild, match="unsettled"):
        build._inlays(session, studio, ref, [], None, target, set())


@pytest.mark.parametrize("front_first", [True, False])
def test_glass_occludes_mounts_and_only_grid_aligned_walls_qualify(front_first):
    lib = SimpleNamespace(
        opacity={47: 0.5},
        bounds=lambda name: (np.array([-40, -4, -10]), np.array([40, 24, 10])),
    )

    def wall(y, z, color=1):
        return Piece("3010.dat", color, np.array([40, y, z]), np.eye(3))

    stock = {"87087": [1, 47], "3020": [1, 47], "3710": [1, 47]}
    blue = [wall(h, 10) for h in range(-24, -121, -24)]
    clear = [wall(h, -10, 47) for h in range(-24, -121, -24)]
    assert {s.a for s in accents.sites(lib, blue, stock)} == {0, 180}
    together = clear + blue if front_first else blue + clear
    assert {s.a for s in accents.sites(lib, together, stock)} == {180}
    assert not accents.sites(lib, clear, stock)
    assert not accents.sites(lib, [wall(h, 11) for h in range(-24, -121, -24)], stock)
