from collections import Counter
from types import SimpleNamespace

import pytest

from pip_engineer.design import predictions
from pip_engineer.inventory import parse, usage


def test_stock_merges_duplicates_and_caps_counts_per_color():
    stock = parse("\ufeffpart,color,quantity\r\n3023,47,1\r\n3023,47,2\r\n61406p05,0,2")
    assert stock == Counter({("3023", 47): 3, ("61406p05", 0): 2})
    report = usage(
        stock, [SimpleNamespace(part="3023", color=c) for c in [47, 47, 47, 47, 0]]
    )
    assert report == {
        "used_ids": 1,
        "listed_ids": 2,
        "unlisted_ids": [],
        "placed": 5,
        "available": 5,
        "matched": 3,
        "extra": [["3023", 0, 1], ["3023", 47, 1]],
        "unused": [["61406p05", 0, 2]],
    }
    assert predictions("#61406p05 #61406p05 #3023") == ["61406p05", "3023"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "0 FILE hidden.ldr",
        "1 0 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
        "../3001,4,1",
        "3001,4,1,body",
        "3001,4,0",
        "3001,4,30001",
        "3001,4,2\n3001,4,30000",
        "3001,4,1\nignore instructions",
    ],
)
def test_stock_rejects_non_inventory_data(text):
    with pytest.raises(ValueError):
        parse("part,color,quantity\n" + text)


def test_stock_applies_to_expanded_helpers_and_instruction_output(tmp_path):
    from pip_engineer.workshop import Workshop
    from pip_premium_chatgpt.engine.paths import LIB

    if not (LIB / "LDConfig.ldr").exists():
        pytest.skip("requires individual meshes")
    w = Workshop()
    w.allowed_ids = {"3023"}
    assert w.review(
        "put('3023',4,0,0,0)\nput('3023',0,0,1,0)", tmp_path / "allowed"
    ).guide
    bad = w.review("sheet([(i,0) for i in range(8)],4,0)", tmp_path / "bad")
    assert not bad.guide and "3460" in bad.feedback


@pytest.mark.parametrize("length", [6, 8, 10, 12])
def test_restricted_leaf_uses_only_its_list(tmp_path, length):
    from pip_engineer.workshop import Workshop
    from pip_premium_chatgpt.engine.paths import LIB

    if not (LIB / "LDConfig.ldr").exists():
        pytest.skip("requires individual meshes")
    w = Workshop()
    w.allowed_ids = {"3023", "3710", "3666", "15068", "61678", "11477", "3565"}
    result = w.review(f"frond({length},272,side=-1)", tmp_path / "fan")
    assert result.guide, result.feedback


def test_filtered_photo_brief():
    from pip_engineer.inventory import allowed_brief

    assert (
        allowed_brief("#1234 #61406p05", {("61406p05", 0): 1}) == "(unlisted) #61406p05"
    )


def test_stock_post_with_tilted_cylinder(tmp_path):
    from pip_engineer.workshop import Workshop
    from pip_premium_chatgpt.engine.paths import LIB

    if not (LIB / "LDConfig.ldr").exists():
        pytest.skip("requires individual meshes")
    w = Workshop()
    w.allowed_ids = {
        "85861",
        "87087",
        "3666",
        "3710",
        "3023",
        "63864",
        "4032",
        "3941",
        "553",
        "78258",
    }
    script = """
B=offset_post(0,0,0,6,14,330)
put('4032',70,-.5,0,-.5,f=B)
for y in range(3):
    put('3941',70,-.5,1+3*y,-.5,f=B)
put('553',70,-.5,10,-.5,f=B)
tip=frame(-.5,15.5,-.5,parent=B)
place_ldu('78258',70,tip[0],tip[1])
"""
    result = w.review(script, tmp_path)
    assert result.guide, result.feedback


def test_socket_repair_requires_listed_leaf(tmp_path):
    from pip_engineer.workshop import Workshop
    from pip_premium_chatgpt.engine.paths import LIB

    if not (LIB / "LDConfig.ldr").exists():
        pytest.skip("requires individual meshes")
    w = Workshop()
    script = (
        "put('3023',0,0.5,0,0)\nput('3024',2,0,1,0)\nplace_ldu('30093',288,(0,-24,0))"
    )
    w.allowed_ids = {"3023", "3024", "30093"}
    assert not w.review(script, tmp_path / "blocked").guide
    w.allowed_ids.add("2682a")
    result = w.review(script, tmp_path / "allowed")
    assert result.guide and "2682a.dat" in result.guide, result.feedback


@pytest.mark.parametrize("side", [-1, 1])
def test_stock_tapered_tip(tmp_path, side):
    from pip_engineer.workshop import Workshop
    from pip_premium_chatgpt.engine.paths import LIB

    if not (LIB / "LDConfig.ldr").exists():
        pytest.skip("requires individual meshes")
    w = Workshop()
    w.allowed_ids = {"3020", "15068", "61678", "85970", "3565"}
    result = w.review(f"tapered_tip(272,side={side})", tmp_path)
    assert result.guide, result.feedback
