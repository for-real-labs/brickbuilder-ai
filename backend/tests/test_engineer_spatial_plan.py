import pytest

from pip_engineer import multiview, spatial_plan, sweep_fit
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.paths import LIB

PLAN = """
**BODY:** 7W × 14H × 7D. Axis from (0,4,0) to (1,17,+1).
**FACING:** Pivot (1,18,1), vector (0.75,0.25,0.61).
**LEFT:** Root (-3,15,1), tip (-20,21,3).
**RIGHT:** Root (3,14,1), tip (19,19,−1).
"""


def test_planned_axes_are_signed_and_relative_to_the_root():
    assert spatial_plan.targets(PLAN) == {
        "body_studs": [7, 14, 7],
        "paired_tips": 37.7,
        "left_fan": 6.3,
        "right_fan": -6.8,
    }
    assert not spatial_plan.targets("LEFT not present\nFACING pivot (0,1,0)")
    report = spatial_plan.comparison(
        PLAN, {"paired_tips": [], "left_fan": [7, 9], "right_fan": [7, 9]}, [6, 13, 4]
    )
    assert report["right_fan"]["reversed"] and not report["left_fan"]["reversed"]
    assert report["body"]["measured_whd"] == [6, 13, 4]
    assert "paired_tips" not in report


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_repair_reads_sweep_from_physical_bank_and_preserves_unrelated_pivot():
    source = """F=frame(pitch=90)
head=pivot(0,0,0,0,0,f=F,pid='85861')
for yaw in (181,-20):
    S=pivot(0,0,0,yaw,272,f=F,pid='85861')
    frond(10,272,f=S,side=1)
"""
    turned = sweep_fit.turn_fans(source, PLAN)
    assert "head = pivot" in turned
    out = Workshop().runner.run(turned)
    assert not out.error
    result = multiview.angles(instances(out.build))
    assert result["left_fan"] == [7.3] and result["right_fan"] == [-7.8]


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_measure_only_labeled_torso_from_export(tmp_path):
    path = tmp_path / "model.ldr"
    source = """module('body')
for i in range(5):
    put('3001',272,0,3*i,0)
module('wing_shell')
put('3024',272,1.5,15,.5)
"""
    review = Workshop().review(source, tmp_path)
    assert review.guide, review.feedback
    path.write_text(review.guide)
    (tmp_path / "spatial-plan.txt").write_text(PLAN)
    body = multiview.review(tmp_path)["spatial_comparison"]["body"]
    assert body["measured_whd"] == [4, 6.2, 2]


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_core_retry_seats_both_skins_and_preserves_other_frames(tmp_path):
    from pip_engineer.variants import course_variants

    script = """put("3020",272,1.5,0,.5)
F,B,T=core(0,1,0,7,272,width=4)
cells=[(x,z) for z in range(13) for x in (range(4) if z in (0,1,12) else range(-2,6))]
sheet(cells,321,0,f=F,layers=2,short=True)
sheet(cells,484,0,f=B,layers=2,short=True)
"""
    fixed = next(course_variants(script))
    assert fixed.count("spine_width=4") == 2
    assert not list(course_variants(fixed))
    w = Workshop()
    w.allowed_ids = {"11211", "3020", "3710", "3623", "3023", "3666", "3024"}
    checked = w.review(fixed, tmp_path)
    assert checked.guide, checked.feedback


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_upright_mount_exposes_side_stud_only():
    out = Workshop().runner.run("put('87087',272,0,0,0)")
    assert sweep_fit.seats(instances(out.build)) == {(0, -14, -10)}


def test_wide_backing_offsets_seam_to_fit_available_lengths():
    from pip_engineer.sheet import backing

    calls = []
    backing(
        lambda *args: calls.append(args),
        [(x, 0) for x in range(-3, 7)],
        321,
        0,
        None,
        2,
        False,
        False,
        True,
        4,
    )
    assert [(pid, x) for pid, _, x, y, *rest in calls if y == 0] == [
        ("3710", -1.5),
        ("3666", 3.5),
    ]
