from dataclasses import replace

import numpy as np
import pytest
from PIL import Image

from pip_engineer import infill
from pip_engineer.fit import verify
from pip_engineer.frames import frame
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.paths import LIB
from pip_premium_chatgpt.engine.render import projection, render

pytestmark = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes"
)


def fixture_parts(w):
    script = """module('bracket')
F=frame(pitch=90)
put('3460',272,3.5,0,0,f=F)
put('3710',272,0,1,1.5,90,f=F)
put('3710',272,7,1,1.5,90,f=F)
"""
    return instances(w.runner.run(script).build)


def test_find_missing_crosspiece_and_replay(tmp_path):
    w = Workshop()
    parts = fixture_parts(w)
    target = parts + list(
        infill.panel(
            parts[1], np.array([0, -60, -16]), np.array(frame(pitch=90)[1]), 1, 6
        )
    )
    path = tmp_path / "reference.png"
    render(target, infill.VIEW, 512, bg=None).save(path)
    trial, edits = infill.extend(parts, infill.reference(path, infill.SIZE))
    assert edits
    assert verify(w, tmp_path / "filled", trial, {"infill": edits})
    assert len(trial) > len(parts)


def test_preserve_open_space_and_ignore_opaque_reference(tmp_path):
    parts = fixture_parts(Workshop())
    path = tmp_path / "photo.png"
    render(parts, infill.VIEW, 512, bg=None).save(path)
    assert not infill.extend(parts, infill.reference(path, infill.SIZE))[1]
    Image.new("RGB", (300, 300), "navy").save(path)
    assert not infill.extend(parts, infill.reference(path, infill.SIZE))[1]


@pytest.mark.parametrize("length", [6, 8, 10])
def test_rear_plate_socket_and_curved_cap(tmp_path, length):
    w = Workshop()
    plate = fixture_parts(w)[0]
    basis = np.array(frame(pitch=90, yaw=30)[1])
    pt = np.array([0, 0, 0])
    group = list(infill.underside(plate, pt + [0, 0, 32], basis, length, pt))
    assert verify(w, tmp_path, [plate, *group], {})


def test_reject_wrong_color_gap(tmp_path):
    parts = fixture_parts(Workshop())
    target = parts + list(
        infill.panel(
            replace(parts[1], color=15),
            np.array([0, -60, -16]),
            np.array(frame(pitch=90)[1]),
            1,
            6,
        )
    )
    path = tmp_path / "reference.png"
    render(target, infill.VIEW, 512, bg=None).save(path)
    assert not infill.extend(parts, infill.reference(path, infill.SIZE))[1]


def test_shared_view_transform_tracks_actual_pixels():
    parts = fixture_parts(Workshop())
    cam, scale, offset, *_ = projection(parts, infill.VIEW, 256)
    img = np.asarray(render(parts, infill.VIEW, 256, bg=None, aa=1))
    for p in parts:
        x, y, _ = np.rint(cam @ p.xyz * scale + offset).astype(int)
        assert img[y, x, 3] == 255
