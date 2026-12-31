import pytest

from pip_agent.kit import KitError
from pip_engineer.loft import brick_course, courses
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.paths import LIB


def test_loft_reserves_full_plate_depth_without_shifting_layers():
    layers = dict(courses([(6, 6, 3), (5, 5, 1)], [(0, 0, 1, 3)]))
    assert len(layers) == 4
    assert [len(v) for v in layers.values()] == [32, 31, 31, 21]
    assert [i for i, cells in layers.items() if (0, 0) in cells] == [0, 3]
    assert (-3, -3) not in layers[0]


@pytest.mark.parametrize(
    "profile,wells",
    [
        ([], []),
        ([(4, 6, 28), (4, 4, 21)], []),
        ([(4, 4, 0)], []),
        ([(33, 4, 3)], []),
        ([(2, 2, 2)], [(0, 0, 1, 1)]),
        ([(1, 1, 1)], [(0, 0, 0, 1)]),
    ],
)
def test_bad_dimensions_are_rejected(profile, wells):
    with pytest.raises(KitError):
        list(courses(profile, wells))


def test_recess_does_not_get_buried_by_thick_course():
    _, cells = next(courses([(6, 6, 6)], [(2, z, 0, 6) for z in range(-3, 3)]))
    pieces = list(brick_course(cells))
    assert len(pieces) == 11
    filled = []
    for pid, x, z, yaw in pieces:
        w, d = {"3001": (4, 2), "3004": (2, 1), "3024": (1, 1)}[pid]
        if yaw:
            w, d = d, w
        filled.extend(
            (x + i - (w - 1) / 2, z + j - (d - 1) / 2)
            for i in range(w)
            for j in range(d)
        )
    assert sorted(filled) == cells


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
@pytest.mark.parametrize("profile", ["[(4,4,2),(6,6,4),(4,4,2)]", "[(6,6,6)]"])
def test_volume_can_be_built_on_its_own(tmp_path, profile):
    w = Workshop()
    w.allowed_ids = {"3001", "3004", "3024", "3023", "3623", "3710", "3666"}
    result = w.review(
        f'T=loft({profile},272,bricks=True)\nput("3024",0,0,0,0,f=T)', tmp_path
    )
    assert result.guide, result.feedback


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_face_fitter_preserves_tips_and_moves_detail_outward():
    from pip_engineer.face_fit import expand
    from pip_engineer.workshop import instances

    w = Workshop()
    w.allowed_ids = {"3001", "3004", "3024"}
    script = """
put('85861',272,0,-1,0)
loft([(6,6,2)],272)
put('90370',0,1,2,0)
for z in (0,-2):
    for y in (2,3,4):
        put('85861',0,2,y,z)
    put('61406p05',0,5.5,5,z+.5,-90)
"""
    result = w.runner.run(script)
    assert not result.error, result.error
    parts = instances(result.build)
    expanded, n = expand(w, parts, 0, set(range(1, len(parts))))
    assert n == 22

    def origins(group, pid):
        return [p.xyz.tolist() for p in group if p.part == pid]

    assert origins(parts, "61406p05") == origins(expanded, "61406p05")
    eye = origins(parts, "90370")[0]
    eye[1] -= 48
    assert origins(expanded, "90370") == [eye]
    w.allowed_ids.remove("3001")
    assert expand(w, parts, 0, set(range(1, len(parts)))) is None


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
@pytest.mark.parametrize("width,cap", [(2, "3022"), (4, "3020")])
def test_spine_returns_both_mount_banks_and_top(tmp_path, width, cap):
    w = Workshop()
    w.allowed_ids = {"11211", cap, "3023", "3623", "3710", "3666", "3024"}
    script = f"""F,B,T=core(0,0,0,4,272,width={width})
for side in (F,B):
    sheet([(x,z) for x in range({width}) for z in range(7)],321,0,f=side,layers=2,short=True,vertical=True)
put("3024",0,0,0,0,f=T)
"""
    result = w.review(script, tmp_path)
    assert result.guide, result.feedback
    from pip_engineer.workshop import instances

    parts = instances(w.runner.run(script).build)
    assert parts[-1].xyz.tolist() == [0, -168, 0]
    assert {int(q.matrix[2, 1]) for q in parts if q.color == 321} == {-1, 1}
    assert sum(q.part == "11211" for q in parts) == 4 * width


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_podium_mounts_and_lid(tmp_path):
    w = Workshop()
    result = w.review('D=podium(0)\nput("3024",43,0,0,0,f=D)', tmp_path)
    assert result.guide, result.feedback


def test_sweep_checks_neighbors(monkeypatch):
    from pip_engineer import sweep_fit as sf

    monkeypatch.setattr(sf, "bounds", lambda row: ())
    monkeypatch.setattr(sf, "make_pose", lambda row: row)
    monkeypatch.setattr(sf, "hits", lambda x, y: x == y)
    choices = {0: [((), 1), ((), 2)], 1: [((), 1)]}
    assert sf.choose(choices, float("inf")) == {0: 1, 1: 0}
    choices[0].pop()
    assert sf.choose(choices, float("inf")) is None


def test_short_end_preserves_local_frame_and_avoids_ambiguous_edits():
    from pip_engineer.sweep_fit import shorten

    source = 'put("61678",tone,0,0,-.5,90,f=mount)\n'
    result = shorten(source)
    assert (
        result
        == "put('3024', tone, 0, 0, 0, f=mount)\nput('11477', tone, 0, 1, 0.5, 0, f=mount)\n"
    )
    assert shorten(source * 2) is None
    assert shorten(source.replace("90", "180")) is None


@pytest.mark.skipif(not (LIB / "LDConfig.ldr").exists(), reason="Requires meshes")
def test_swivel_fit_keys_by_world_origin():
    from pip_engineer.sweep_fit import adjusted
    from pip_engineer.workshop import instances

    source = """F=frame(0,0,0,pitch=90)
for x in (0,4):
    A=swivel(x,0,0,0,20,272,f=F)
"""
    w = Workshop()
    result = w.runner.run(adjusted(source, {(80, 0, 0): (1, 0, 0, 4, 1, 1, 0, 0)}))
    assert not result.error, result.error
    parts = instances(result.build)
    assert len(parts) == 13
    assert parts[0].xyz.tolist() == [0, 0, -8]
    assert parts[6].xyz.tolist() == [100, 0, -8]
