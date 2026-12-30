import json
from collections import Counter

import numpy as np
import pytest
from PIL import Image

from pip_engineer import fan_cover, fanfit, fit
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.paths import LIB
from pip_premium_chatgpt.engine.render import render

meshes = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="needs part meshes"
)


@pytest.mark.parametrize("sign", (-1, 1))
@pytest.mark.parametrize("span", (3, 5, 7, 9))
@meshes
def test_two_point_cover_studs_line_up(sign, span):
    w = Workshop()
    plate = instances(w.runner.run("put('3020',272,0,0,0)").build)[0]
    base = np.array([0.0, 0.0, 0.0])
    top = base + [sign * 20, -span * 20, 0]
    pool = {tuple(base): 0, tuple(top): 1}
    _, pt, second, angle, side, start = next(
        row
        for row in fan_cover.mounting_options(pool, sign, base, 12)
        if row[2] is not None
    )
    skin = list(fan_cover.cover(plate, pt, angle, 14, start, 12, side, sign, 321, 0))
    rail = skin[0]
    studs = (
        geometry(rail.part).studs[:, :3] @ rail.matrix.T
        + rail.xyz
        + 8 * rail.matrix[:, 1]
    )
    for point in (pt, second):
        post = list(fan_cover.supports(plate, point, 14))
        assert any(np.allclose(post[-1].xyz, stud) for stud in studs)


@meshes
def test_opaque_trim_uses_existing_related_hue():
    assert fan_cover.highlight(Counter({43: 120, 272: 42, 321: 19}), 272) == 321
    assert fan_cover.highlight(Counter({43: 120, 272: 42, 321: 3}), 272) == 272


def test_bit_union_and_opaque_skip(tmp_path):
    image = Image.new("RGBA", (8, 8))
    image.putpixel((1, 1), (0, 0, 0, 255))
    a = fanfit.bits(image)
    image.putpixel((2, 2), (0, 0, 0, 255))
    assert (fanfit.bits(image) ^ a).bit_count() == 1
    path = tmp_path / "opaque.png"
    Image.new("RGB", (60, 60), "gray").save(path)
    assert fanfit.optimize([], [], path) == ([], {})


@meshes
def test_paired_search_on_splayed_blades(tmp_path):
    workshop = Workshop()

    def fixture(angle):
        script = f"""module('foot')
sheet([(x,z) for x in range(-6,5) for z in range(-2,3)],0,0,layers=3)
module('mast')
B=spine(-4,3,0,272,6)
F=frame(z=6,parent=B)
module('bracket')
sheet([(x,z) for x in range(-2,5) for z in range(-4,5)],272,0,F,layers=2)
for side in (-1,1):
    module(str(side))
    A=pivot(4,2,side*2,-side*{angle},272,F,lift=4)
    plume(8,272,A,side=side,curved=True)
"""
        return instances(workshop.runner.run(script).build)

    parts = fixture(0)
    source = tmp_path / "source"
    assert fit.verify(workshop, source, parts, {})
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    image = tmp_path / "target.png"
    render(fixture(18), fanfit.VIEW, 512, bg=None).save(image)
    fitted, edits = fanfit.optimize(parts, pairs, image, workshop=workshop)
    assert len(edits) == 2
    assert fit.verify(workshop, tmp_path / "fitted", fitted, {})
    assert fanfit.optimize(parts, pairs, image, seconds=0)[1] == {}


@meshes
def test_cover_failure_rechecks_pose_without_cover(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "build.py").write_text("put('3020',0,0,0,0)")
    (source / "parts.json").write_text('{"joints":[]}')
    monkeypatch.setattr(
        fanfit, "optimize", lambda parts, *args, **kw: (parts, {1: (3, 0)})
    )
    monkeypatch.setattr(fan_cover, "clad", lambda p, j, t: (t * 2, [1]))
    seen = []

    def check(w, d, p, m):
        seen.append(len(p))
        return len(p) == 1

    monkeypatch.setattr(fit, "verify", check)
    assert (
        fan_cover.candidate(Workshop(), source, tmp_path / "test", None)
        == tmp_path / "test-pose"
    )
    assert seen == [2, 1]
