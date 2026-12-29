"""End-to-end preference requests for the 44 remaining catalog designs."""

import json

import numpy as np
import pytest

from pip_premium_chatgpt.engine import (
    audit,
    export,
    ldraw,
    mechanical,
    parts,
    physical,
    repair,
    stock_choices,
)
from pip_premium_chatgpt.engine import stock_assemblies as sa

pytestmark = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)
DESIGNS = [
    "13547",
    "15413",
    "15462",
    "18976",
    "18977",
    "24201",
    "24308a",
    "32073",
    "32123",
    "32803",
    "35459",
    "3679",
    "3749",
    "3938",
    "41897",
    "60607",
    "87083",
    "design118d0f92ceab",
    "design211768561906",
    "design37cfe5fe2499",
    "design3cb8babdcc89",
    "design43ff3605d864",
    "design49e3fd488354",
    "design4dfefbf8294d",
    "design5900d9b72e75",
    "design62f6a71010b1",
    "design64853f3538c0",
    "design6e9817f6e489",
    "design7199fc120c13",
    "design77433c5c7b74",
    "design788e643534d4",
    "design8b7ead9c74e9",
    "design8c27ac56bdeb",
    "designc641489bb78a",
    "designc894b64d1ea6",
    "designca45a87ad8a7",
    "designccd9ef5e9bd1",
    "designcf9bba95f047",
    "designd8b42f8ac058",
    "designe6991600e372",
    "designf234cddf4be4",
    "designf36f4c6f294b",
    "designf7f8ab9f1ed4",
    "11269",
]


def request(n):
    """Provide exposed sockets, raised bearings, or clearance for overhangs."""

    pre = "plate(0,0,0,8,8,0) "
    xyz = "4,4,1"
    if n in sa.WHEELS:
        pre += " ".join(f"brick(4,3,{i},1,2,0)" for i in range(1, 20, 3))
        xyz = "4,3,22"
    if n in sa.INVERTED:
        pre += "brick(1,1,1,2,2,0) brick(1,1,4,2,2,0) plate(1,1,7,2,6,0)"
        xyz = "1,5,7"
    if n in {
        "design43ff3605d864",
        "11269",
        "design7199fc120c13",
        "design37cfe5fe2499",
        "design211768561906",
        "design118d0f92ceab",
        "design788e643534d4",
        "designf7f8ab9f1ed4",
        "design64853f3538c0",
        "designd8b42f8ac058",
    }:
        pre += " ".join(f"brick(4,4,{i},1,1,0)" for i in (1, 4, 7, 10))
        xyz = "4,4,13"
    if n == "designe6991600e372":
        pre = "plate(0,0,0,4,12,0) brick(2,1,1,1,2,0) brick(2,9,1,1,2,0)"
        xyz = "2,1,4"
    return pre + f' preferPart("{n}",{xyz},{min(parts.colors(n))},"R","detail")'


@pytest.mark.parametrize("n", DESIGNS)
def test_preference_exports_and_replays(n, tmp_path):
    assert stock_choices.search(n)[0] == n
    draft = repair.construct(request(n))
    assert draft.ready() and draft.changes[-1]["used"] == n, draft.changes
    assert draft.parts[-1].part == n and draft.parts[-1].color == min(parts.colors(n))
    assert export.export(draft, tmp_path, size=160)["exportable"]
    audit.verify(tmp_path)
    report = json.loads((tmp_path / "validation.json").read_text())
    assert report["round_trip"] and report["assembly"]["replay_verified"]
    if parts.provisional(n):
        assert n in report["limits"]
        assert "provisional geometry" in stock_choices.guidance(n, [])


def test_all_catalog_finishes_resolve_without_substitution():
    for number in stock_choices.index()[0]:
        colors = parts.colors(number)
        assert colors, number
        for color in colors:
            pieces = stock_choices.mount(
                number, ldraw.ZERO, color, sa.FIXED.get(number, "R"), "test"
            )
            assert (pieces[-1].part, pieces[-1].color) == (number, color)
            assert all(p.color in parts.colors(p.part) for p in pieces)


def test_missing_clearance_and_invalid_wheel_axis_are_reported():
    for direction in ["B", "R"]:
        d = repair.construct(
            f'plate(0,0,0,8,8,0) preferPart("41897",4,3,1,0,"{direction}","tire")'
        )
        assert d.ready() and len(d.parts) == 1
        assert not d.changes[-1]["used"] and d.changes[-1]["failures"]


def test_axle_instructions_follow_the_actual_receiver():
    shaft = repair.construct(request("87083"))
    assert "32064a" in export.placement_labels(shaft.parts)[-1]
    wheel = repair.construct(request("15413"))
    labels = export.placement_labels(wheel.parts)
    assert "rim" in next(
        label for label, p in zip(labels, wheel.parts) if p.part == "87083"
    )


@pytest.mark.parametrize(
    "n",
    [
        "14417",
        "22890",
        "14418",
        "3680",
        "3700",
        "3937",
        "44567b",
        "60470a",
        "60471",
        "60594",
        "87747",
        "43898",
    ],
)
def test_mandatory_mates(n, tmp_path):
    face = sa.FIXED.get(n, "R")
    x, z, w, d = {"B": (4, 4, 2, 1), "F": (3, 4, 2, 1), "R": (4, 3, 1, 2)}[face]
    support = " ".join(f"brick({x},{z},{i},{w},{d},0)" for i in (1, 4))
    anchor = 4 if face == "F" else x
    draft = repair.construct(
        f'plate(0,0,0,8,8,0) {support} preferPart("{n}",{anchor},{z},7,{min(parts.colors(n))},"{face}","joint")'
    )
    assert draft.ready() and draft.changes[-1]["used"] == n, draft.changes
    assert export.export(draft, tmp_path, size=160)["exportable"]
    audit.verify(tmp_path)


def test_core_mounts_have_a_replayable_support():
    # Some pieces need a clear overhang or a centered seat for balance.
    # Mandatory assemblies, extension profiles and mechanical fixtures have
    # their own end-to-end checks.
    numbers = parts.APPROVED - mechanical.registry().keys() - sa.GUIDANCE.keys()
    for n in sorted(numbers):
        assert any(
            physical.analyze(model)[0]["exportable"] for model in supported_examples(n)
        ), n


def supported_examples(number):
    seats = parts.profile(number).sockets
    center = int(np.argmin(np.linalg.norm(seats, axis=1))) + 1
    for seat in dict.fromkeys([1, center, *range(2, min(4, len(seats)) + 1)]):
        pieces = stock_choices.mount(
            number, ldraw.ZERO, min(parts.colors(number)), "R", "test", seat
        )
        for height in (0, 4):
            base = ldraw.Instance(
                "92438", 0, np.array([10, 24 * height, 10]), ldraw.IDENTITY
            )
            tower = [
                ldraw.Instance("3005", 0, np.array([0, 24 * i, 0]), ldraw.IDENTITY)
                for i in range(height)
            ]
            yield [base, *tower, *pieces]
