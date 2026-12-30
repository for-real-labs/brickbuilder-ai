import json

import numpy as np
import pytest
from PIL import Image

from pip_engineer import remount
from pip_engineer.fit import verify
from pip_engineer.individual import templates
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.paths import LIB
from pip_premium_chatgpt.engine.render import render

meshes = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes"
)


def test_bitmap_translation_does_not_wrap():
    a = Image.new("RGBA", (remount.SIZE, remount.SIZE))
    a.putpixel((0, 10), (0, 0, 0, 255))
    bits = remount.pack(a)
    b = Image.new("RGBA", a.size)
    b.putpixel((remount.SIZE - 1, 9), (0, 0, 0, 255))
    assert not remount.translate(bits, -1, 0) & remount.pack(b)
    c = Image.new("RGBA", a.size)
    c.putpixel((17, 6), (0, 0, 0, 255))
    assert remount.translate(bits, 17, -4) == remount.pack(c)


@meshes
@pytest.mark.parametrize("length", [10, 12])
@pytest.mark.parametrize("side", [1, -1])
def test_swept_shell_replays_and_matches_worker(length, side, tmp_path):
    w = Workshop()
    model = templates(w)[length, side, 1]
    pieces = remount.hooked(model, side, length)
    expected = instances(
        w.runner.run(f"blade({length},1,edge=2,side={side},hooked=True)").build
    )
    for actual, ref in zip(pieces, expected, strict=True):
        assert (actual.part, actual.color) == (ref.part, ref.color)
        np.testing.assert_allclose(actual.xyz, ref.xyz, atol=1e-5)
        np.testing.assert_allclose(actual.matrix, ref.matrix, atol=1e-5)
    assert verify(w, tmp_path / "shell", pieces, {})
    assert sum(p.part == "40379" for p in pieces) == 1


@meshes
def test_fan_remount_keeps_parent_studs(tmp_path):
    w = Workshop()
    script = """module('foot')
sheet([(x,z) for x in range(-6,5) for z in range(-2,3)],0,0,layers=3)
module('mast')
B=spine(-4,3,0,272,10)
F=frame(z=10,parent=B)
module('bracket')
sheet([(x,z) for x in range(-2,5) for z in range(-8,9)],272,0,F,layers=2)
for z in (-6,-2,2,6):
    module(str(z))
    A=pivot(4,2,z,0,272,F,lift=4)
    plume(8,272,A,side=-1,curved=True)
"""
    parts = instances(w.runner.run(script).build)
    source = tmp_path / "original"
    assert verify(w, source, parts, {})
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    models = templates(w)
    (fan,) = remount.mounts(parts, pairs, models)
    assert len(fan) == 4
    a = min(fan)
    assert not list(remount.mounts(parts, [*pairs, (0, a)], models))
    sites = list(remount.positions(parts, a, fan[a]))
    assert any(np.allclose(pt - [0, 0, h * 8], parts[a].xyz) for pt, h in sites)
    photo = tmp_path / "photo.png"
    target = instances(
        w.runner.run(
            script.replace("4,2,z,0,272", "4,2,z,-z*2,272").replace(
                "plume(8", "plume(10"
            )
        ).build
    )
    render(target, remount.VIEW, 500, bg=None).save(photo)
    assert remount.fit(w, parts, pairs, photo, seconds=0)[1] == {}
    trial, edits = remount.fit(w, parts, pairs, photo)
    assert edits
    assert verify(w, tmp_path / "fitted", trial, edits)


@meshes
def test_narrow_tapers_on_independent_pivots(tmp_path):
    from pip_engineer.tapers import narrow, opposing

    w = Workshop()
    script = """module('fixture')
sheet([(x,z) for x in range(-6,5) for z in range(-2,3)],0,0,layers=3)
module('mast')
B=spine(-4,3,0,272,10)
F=frame(z=10,parent=B)
module('panel')
sheet([(x,z) for x in range(-2,5) for z in range(-8,9)],272,0,F,layers=2)
for z, angle, height in [(1,-15,4),(-1,3,2)]:
    module(str(z))
    A=pivot(4,2,z,angle,0,f=F,lift=height)
    put('61406p05',0,3.5,0,z*0.5,-90,f=A)
"""
    parts = instances(w.runner.run(script).build)
    source = tmp_path / "source"
    assert verify(w, source, parts, {})
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    (top, _), (bottom, _), _, _ = opposing(parts, pairs)
    assert not opposing(parts, [*pairs, (top, bottom)])
    trial, meta = narrow(parts, pairs)
    assert len(trial) == len(parts) + meta["extra_plates"] == len(parts) + 3
    assert verify(w, tmp_path / "trial", trial, meta)


@meshes
def test_paired_fans_recenter_before_scoring(tmp_path):
    from pip_engineer.span import fit

    w = Workshop()
    script = """module('foot')
sheet([(x,z) for x in range(-6,5) for z in range(-2,3)],0,0,layers=3)
module('mast')
B=spine(-4,3,0,272,10)
F=frame(z=10,parent=B)
module('bracket')
sheet([(x,z) for x in range(-3,6) for z in range(-8,9)],272,0,F,layers=2)
for s in [1,-1]:
    for z in (-6,-2,2,6):
        module(str(z)+str(s))
        A=pivot(1+s*4,2,z,0 if s==1 else 180,272,F,lift=4)
        plume(10,272,A,side=-s,curved=True)
"""
    parts = instances(w.runner.run(script).build)
    src = tmp_path / "start"
    assert verify(w, src, parts, {})
    pairs = json.loads((src / "parts.json").read_text())["joints"]
    photo = tmp_path / "target.png"
    target = instances(
        w.runner.run(
            script.replace("s*4,2,z", "s*3,2,z-1").replace("plume(10", "plume(8")
        ).build
    )
    render(target, remount.VIEW, 500, bg=None).save(photo)
    assert not fit(w, parts, pairs, photo, seconds=0)
    trial, meta = fit(w, parts, pairs, photo)
    assert meta["after"] > meta["before"]
    assert meta["shift"] == 1 and meta["shorten"] == 2
    assert verify(w, tmp_path / "end", trial, meta)
