import pytest

from pip_engineer.loop_repair import unique_script
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.paths import LIB

pytestmark = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires meshes"
)


def test_outer_loop_that_duplicates_every_placement():
    w = Workshop()
    code = """for x in range(2):
    for y in [1,2]:
        put('3024',0,x,0,0)
        for y in [1,2]:
            put('3024',0,x,y,0)
"""
    fixed = unique_script(w, code)
    assert fixed.count("for y") == 1
    assert len(w.runner.run(fixed).build.placements) == 6


def test_repair_never_changes_unique_placements():
    w = Workshop()
    code = """for x in [0,1]:
    put('3024',0,x,0,0)
"""
    assert unique_script(w, code) == code
    # Removing this loop would leave x unbound for the last piece.
    code = """for x in [0,1]:
    put('3024',0,0,0,0)
put('3024',0,x,0,0)
"""
    assert unique_script(w, code) == code


def test_local_seams_get_a_second_independent_attempt():
    from pip_engineer.variants import course_variants

    both, last = course_variants("sheet(mask,1,0)\nsheet(mask,1,2)")
    assert both.count("vertical=True") == 2
    assert last == "sheet(mask, 1, 0)\nsheet(mask, 1, 2, vertical=True)\n"


def test_only_correct_swapped_dimensions_on_the_same_direct_pivot():
    from pip_engineer.pivot_fit import align

    code = "U = pivot(0, 0, 0, -18, 0, lift=4)\nput('61406p05', 0, 0, 3.5, -0.5, -90, f=U)\n"
    changed = align(code)
    assert changed == code.replace("0, 3.5, -0.5", "3.5, 0, -0.5")
    assert align(changed) == changed
    for other in (
        code.replace("f=U", "f=F"),
        code.replace("61406p05", "3003"),
        code.replace("3.5", "1.5"),
    ):
        assert align(other) == other


def test_correct_exact_pivot_yaw_in_banked_frame():
    import numpy as np

    from pip_engineer.clearance import alignments
    from pip_engineer.fit import turn
    from pip_engineer.frames import frame
    from pip_premium_chatgpt.engine.ldraw import Instance

    basis = np.array(frame(roll=-21, pitch=90)[1])
    post = Instance("4073", 0, np.zeros(3), basis)
    tooth = Instance("61406", 0, np.ones(3), basis @ frame(yaw=-93)[1])
    parts = [post, tooth]
    [correction] = alignments(parts, 0, {1})
    assert correction == pytest.approx(3)
    assert np.allclose(
        turn(parts, 0, {1}, correction)[1].matrix, basis @ frame(yaw=-90)[1]
    )
