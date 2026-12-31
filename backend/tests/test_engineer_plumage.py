import numpy as np
import pytest
from PIL import Image

from pip_engineer import neck_fit, plumage
from pip_engineer.sweep_fit import mounts
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.paths import LIB

meshes = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes"
)


def test_opaque_scene_skips_silhouette(tmp_path):
    path = tmp_path / "opaque.png"
    Image.new("RGB", (32, 32), "white").save(path)
    assert plumage.silhouette([], path) is None


def test_incomplete_inventory_does_not_attempt_fit(tmp_path):
    assert plumage.candidate(Workshop(), tmp_path, tmp_path / "new", None) is None
    assert neck_fit.candidate(Workshop(), tmp_path, tmp_path / "new") is None


@meshes
@pytest.mark.parametrize("length,side", [(12, -1), (10, 1), (8, -1), (6, 1)])
def test_longer_blades_preserve_sweep_and_tip_attachment(length, side):
    out = Workshop().runner.run(f"""F=frame(pitch=90)
A=swivel(0,0,0,0,20,272,f=F,lift=3,side={side},reach=2)
frond({length},272,f=A,edge=379,side={side})
""")
    assert not out.error
    parts = instances(out.build)
    group = next(mounts(parts))
    options = list(plumage.spans(parts, group))
    assert {s for s, row in options} == {-1, 1}
    assert all(row[0].part in ("3020", "3021", "3022") for _, row in options)
    extended, changes = plumage.extend(parts)
    assert len(changes) == 1
    old = parts[-1]
    new = next(p for p in extended if p.part == "3565")
    assert np.allclose(new.matrix, old.matrix)
    assert np.allclose(
        new.xyz - old.xyz, -old.matrix[:, 2] * 20 * changes[0], atol=0.001
    )
    assert not list(plumage.crossings(extended))


def test_gap_search_checks_inventory_and_scores_new_pixels(monkeypatch):
    from types import SimpleNamespace

    allowed = SimpleNamespace(part="3020")
    other = SimpleNamespace(part="3021")
    rows = [(1, [other]), (1, [allowed]), (-1, [allowed])]
    monkeypatch.setattr(plumage, "spans", lambda *_: rows)
    monkeypatch.setattr(plumage, "bounds", lambda _: (None, None))
    monkeypatch.setattr(plumage, "hits", lambda *_: False)
    monkeypatch.setattr(plumage, "make_pose", lambda items: items)
    monkeypatch.setattr(plumage, "crossings", lambda items: iter(()))
    target = (1 << 80) - 1

    def view(row):
        if row:
            assert row[0].part == "3020"
            return target
        return 0

    fitted, count = plumage.fill([], [None], target, view, {"3020"}, float("inf"))
    assert count == 1 and fitted == [allowed]


def test_turning_head_keeps_held_item_in_lower_jaw_frame(monkeypatch):
    from pip_engineer.frames import frame
    from pip_premium_chatgpt.engine.ldraw import Instance

    def piece(pid, position, matrix=None):
        return Instance(
            pid,
            272,
            np.array(position, dtype=float),
            np.eye(3) if matrix is None else matrix,
        )

    parts = [
        piece("3020", [0, 24, 0]),
        piece("3941", [0, 0, 0]),
        piece("85861", [10, -8, 10]),
    ]
    parts.extend(piece("3024", [0, -8 * i, 10]) for i in range(2, 11))
    pairs = [(i, i + 1) for i in range(len(parts) - 1)]
    for height, deg in ((-70, 38), (-42, 14)):
        index = len(parts)
        parts.append(piece("85861", [20, height, 0], np.array(frame(pitch=90)[1])))
        parts.append(
            piece("61406p05", [35, height, 0], np.array(frame(yaw=-90, roll=-deg)[1]))
        )
        pairs.extend([(6, index), (index, index + 1)])
    pairs.append((len(parts) - 1, len(parts)))
    parts.append(piece("3710", [50, -40, 10]))

    def offset(items):
        return items[-2].matrix.T @ (items[-1].xyz - items[-2].xyz)

    monkeypatch.setattr(neck_fit, "make_pose", lambda items: items)
    monkeypatch.setattr(neck_fit, "bounds", lambda _: (None, None))
    monkeypatch.setattr(neck_fit, "hits", lambda *_: False)
    monkeypatch.setattr(neck_fit, "crossings", lambda items: iter(()))
    turned = neck_fit.pitch(parts, pairs)
    assert sum(p.part == "87087" for p in turned) == 2
    assert np.allclose(offset(turned), offset(parts))
    assert not np.allclose(turned[-1].xyz, parts[-1].xyz)
    assert neck_fit.pitch(parts, pairs + [(0, len(parts) - 1)]) is None
