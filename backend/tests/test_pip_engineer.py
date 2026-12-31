import math

import pytest
from pip_agent_support import World

from pip_agent.sandbox import ScriptError, execute_script
from pip_engineer import __main__ as engine
from pip_engineer.frames import frame
from pip_engineer.revision import extract, patch
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine import provider
from pip_premium_chatgpt.engine.paths import LIB


def test_centered_placement_in_sideways_frame(tmp_path):
    kit = World(tmp_path).kit()
    code = "put('3023',4,.5,0,0,f=frame(0,1.75,-.5,pitch=90))"
    with pytest.raises(ScriptError, match="put"):
        execute_script(code, kit)
    execute_script(code, kit, engineer=True)
    p = kit.build.placements[0]
    assert p.position == (10, -14, -18)
    assert p.matrix == (1, 0, 0, 0, 0, -1, 0, 1, 0)


def test_two_stud_rotated_frame():
    mount = frame(yaw=math.degrees(2 * math.atan(0.25)))
    xyz, _ = frame(4, 0, 1, parent=mount)
    assert xyz == pytest.approx((80, 0, -20))


@pytest.mark.parametrize(
    "source", ["import os", "vehicle_model('test')", "open('build.py')"]
)
def test_no_saved_models_or_external_sources(tmp_path, source):
    with pytest.raises(ScriptError):
        execute_script(source, World(tmp_path).kit(), engineer=True)


def test_edits_are_atomic_and_use_original_line_numbers():
    code = extract("draft\n```python\na\nb\nc\n```")
    assert patch(code, "<<< 1 1\none\ntwo\n>>>\n<<< 3 3\n>>>") == "one\ntwo\nb\n"
    with pytest.raises(ValueError):
        patch(code, "<<< 1 2\n>>>\n<<< 2 3\n>>>")
    with pytest.raises(ValueError):
        patch(code, "<<< 0 7\n>>>")


@pytest.mark.parametrize("cap", [0, 1.91, 2, 2.1, float("nan")])
def test_reject_invalid_budget_before_work(cap):
    with pytest.raises(ValueError):
        engine.generate([], cap, 1)


def test_uncertain_spend_prevents_second_call(tmp_path):
    ledger = tmp_path / "meter.sqlite"
    args = (
        "engineer",
        "study",
        "claude-sonnet-5-6",
        "low",
        False,
        1000,
        5000,
        60_000_000,
        ledger,
    )
    provider.reserve(*args)
    with pytest.raises(provider.BudgetError):
        provider.reserve(*args)


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_workshop_replays_sideways_mount_and_rejects_bad_joints(tmp_path):
    shop = Workshop()
    mount = "put('87087',1,0,0,0)\n"
    good = shop.review(
        mount + "put('3023',4,.5,0,0,f=frame(0,1.75,-.5,pitch=90))", tmp_path / "good"
    )
    assert good.steps and good.guide and good.faults == 0
    for i, placement in enumerate([mount, "put('3023',4,0,20,0)"]):
        bad = shop.review(mount + placement, tmp_path / str(i))
        assert not bad.guide and bad.faults


def test_visual_selection_only_chooses_valid_exports(tmp_path, monkeypatch):
    from pip_engineer.workshop import Review

    class Bench:
        def review(self, code, folder):
            folder.mkdir()
            (folder / "build.py").write_text(code)
            return Review("connected", 12, code, 3, 0)

    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(engine, "sculpt", lambda *a: "second")
    monkeypatch.setattr(engine, "revise", lambda *a: "second")
    monkeypatch.setattr(engine, "compare", lambda *a: "2\nDIFFERENT\nToo narrow")
    data = {"attempts": []}
    engine.iterate(Bench(), tmp_path, [], "test", 0.99, 2, "first", data)
    assert data["accepted"] == 1 and not data["near_replica"]
    assert (tmp_path / "model.ldr").read_text() == "second"


def test_failed_refinement_retains_original_export(tmp_path, monkeypatch):
    from pip_engineer.workshop import Review

    class Bench:
        def review(self, code, folder):
            folder.mkdir()
            (folder / "build.py").write_text(code)
            if code == "second":
                return Review("clash")
            return Review("connected", 12, code, 3, 0)

    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(engine, "sculpt", lambda *a: "second")
    monkeypatch.setattr(engine, "revise", lambda *a: "second")
    monkeypatch.setattr(engine, "compare", lambda *a: "2\nNEAR")
    data = {"attempts": []}
    engine.iterate(Bench(), tmp_path, [], "test", 0.99, 2, "first", data)
    assert data["accepted"] == 0 and not data.get("near_replica")
    assert (tmp_path / "model.ldr").read_text() == "first"


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_full_run_with_provider_status_and_invalid_first_draft(tmp_path, monkeypatch):
    from PIL import Image

    photo = tmp_path / "photo.png"
    Image.new("RGB", (50, 50), "white").save(photo)
    monkeypatch.setattr(engine, "RUNS", tmp_path)
    monkeypatch.setattr(provider, "LEDGER", tmp_path / "ledger.db")
    replies = {
        "study": "A #3023 on a #87087",
        "design": "```python\nput('87087',4,0,0,0)\nput('3023',4,0,20,0)\n```",
        "edit-0": "<<< 2 2\nput('3023',4,.5,0,0,f=frame(0,1.75,-.5,pitch=90))\n>>>",
        "compare": "1\nDIFFERENT\nMissing details",
    }

    def call(run, phase, system, messages, **options):
        assert (
            run == "engineer"
            and options["cap"] <= 0.99
            and options["model"] in provider.MODELS
        )
        assert messages[0]["content"][0]["type"] == "image"
        return replies.pop(phase), "ok"

    monkeypatch.setattr(provider, "complete", call)
    result = engine.generate([photo], 0.99, 1)
    assert result["attempts"][1]["used_predictions"] == {"3023": 1, "87087": 1}
    assert not replies and result["accepted"] == 1 and not result["near_replica"]
    assert not (tmp_path / "engineer/v0/model.ldr").exists()
    assert (tmp_path / "engineer/model.ldr").is_file()


def test_sheet_preserves_exact_mask_and_alternates_seams():
    from collections import Counter

    from pip_engineer.sheet import PLATES, TILES, pack

    cells = {(x, z) for x in range(13) for z in range(8) if x + z < 16}
    cells.remove((3, 2))
    covered = Counter()

    def put(pid, color, x, y, z, yaw, frame):
        assert yaw == 90 * (y % 2)
        stock = TILES if y == 2 else PLATES
        n = next(size for size, name in stock.items() if pid == name)
        for i in range(n):
            delta = i - (n - 1) / 2
            covered[x + (delta if not yaw else 0), z + (delta if yaw else 0), y] += 1

    pack(put, cells, 1, 0, None, 3, False, True)
    assert covered == Counter((x, z, y) for x, z in cells for y in range(3))


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_bonded_display_floor_with_sideways_panel(tmp_path):
    code = """
sheet([(x,z) for x in range(-5,6) for z in range(-4,5) if x*x+z*z<=25],0,0,layers=3)
for y in [3,8]:
    put("11211",272,.5,y,0)
    put("3023",272,.5,y+3,0)
    put("3023",272,.5,y+4,0)
sheet([(x,z) for x in range(-3,5) for z in range(4)],272,0,frame(0,4.75,-.5,pitch=90))
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide and result.steps, result.feedback


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_large_sheet_bonds_across_eight_stud_seams(tmp_path):
    result = Workshop().review(
        "sheet([(x,z) for x in range(20) for z in range(16)],0,0)", tmp_path
    )
    assert result.guide, result.feedback


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_staggered_pivots_on_a_vertical_spine(tmp_path):
    code = """
sheet([(x,z) for x in range(-4,6) for z in range(-3,4)],0,0)
put("3023",272,.5,2,0)
s=spine(0,3,0,272,4)
sheet([(x,z) for x in range(-2,4) for z in range(7)],272,0,s,vertical=True)
for i in range(3):
    a=pivot(3,2,2+2*i,20-20*i,272,s,1+2*i)
    put('3460',272,3.5,0,0,f=a)
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide, result.feedback


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_free_rotated_subassembly_snaps_as_rigid_group(tmp_path):
    code = """
sheet([(x,z) for x in range(-4,5) for z in range(-4,5)],0,0)
put('4073',4,0,2,0)
f=frame(.18,4.25,0,yaw=32)
put('3460',4,3.5,0,0,f=f)
for x in range(5):
    put('3024',4,x,1,0,f=f)
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide, result.feedback
    assert (tmp_path / "seated.py").is_file()


def test_header_edit_restores_body_and_wrong_indentation():
    original = "for x in range(4):\n    print(x)\n"
    reply = "<<< 2 2\n    for x in range(5):\n>>>"
    assert patch(original, reply) == original.replace("4", "5")
    reply = "<<< 1 2\n    for x in range(3):\n        print(x)\n>>>"
    assert patch(original, reply) == original.replace("4", "3")


def test_course_variant_only_changes_implicit_sheet_direction():
    from pip_engineer.variants import course_variants

    code = "sheet(mask,1,0)\nsheet(mask,1,2,vertical=False)\nput('3024',4,1,4,1)"
    assert (
        next(course_variants(code))
        == "sheet(mask, 1, 0, vertical=True)\nsheet(mask, 1, 2, vertical=False)\nput('3024', 4, 1, 4, 1)\n"
    )


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_triangle_checker_detects_misaligned_caps_in_sideways_frame(tmp_path):
    code = """
f=frame(0,0,0,pitch=90,yaw=-27)
put('3666',0,2.5,0,0,f=f)
put('61678',0,3.5,1,0,yaw=90,f=f)
put('11477',0,1,1,0,yaw=-90,f=f)
"""
    from pip_engineer.surfaces import crossings
    from pip_engineer.workshop import instances

    shop = Workshop()

    def check(src):
        return set(crossings(instances(shop.runner.run(src).build)))

    assert check(code) == {(0, 2), (1, 2)}
    assert not check(code.replace("0,1,1,0", "0,.5,1,0"))
    assert not shop.review(code, tmp_path).guide


def test_pivot_fit_only_moves_single_mounts():
    import numpy as np

    from pip_engineer.fit import pivot_groups, turn
    from pip_premium_chatgpt.engine.ldraw import Instance

    parts = [
        Instance(
            "4073" if i == 6 else "3024", 4, np.array([20.0 * i, 0.0, 0.0]), np.eye(3)
        )
        for i in range(14)
    ]
    links = [(i, i + 1) for i in range(12)] + [(0, 13), (1, 13)]
    assert list(pivot_groups(parts, links)) == [(6, set(range(7, 13)))]
    assert not list(pivot_groups(parts, [*links, (0, 12)]))
    moved = turn(parts, 6, set(range(7, 13)), 90)
    assert moved[12].xyz == pytest.approx((120.0, 0.0, -120.0))
    assert moved[6] is parts[6] and parts[12].xyz[0] == 240.0


def test_fit_skips_opaque_photo(tmp_path):
    from PIL import Image

    from pip_engineer.fit import reference

    photo = tmp_path / "opaque.png"
    Image.new("RGB", (20, 10), "white").save(photo)
    assert reference(photo, 32) is None


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_draft_does_not_hide_surface_faults_behind_connectivity(tmp_path):
    code = """
f=frame(0,0,0,pitch=90,yaw=-27)
put('3666',0,2.5,0,0,f=f)
put('61678',0,3.5,1,0,yaw=90,f=f)
put('11477',0,1,1,0,yaw=-90,f=f)
put('3023',4,20,20,20)
"""
    result = Workshop().review(code, tmp_path)
    assert (
        result.faults > 2
        and "mesh intersections" in result.feedback
        and "Detached" in result.feedback
    )


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
@pytest.mark.parametrize("side", [-1, 1])
def test_tapered_shells_have_replayable_connections(tmp_path, side):
    code = f"""
sheet([(x,z) for x in range(2) for z in range(-1,12)],0,0)
for i,length in enumerate([6,8,10,12]):
    vane(length,272,frame(0,2,3*i),379,{side})
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide and result.steps, result.feedback


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_moving_hinge_frame_seats_both_studs(tmp_path):
    code = """
H=tilt(0,0,0,-23,0)
put('3023',0,0,0,0,f=H)
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide and result.count == 3, result.feedback


def test_rejected_patch_teaches_next_repair(tmp_path, monkeypatch):
    from pip_engineer.workshop import Review

    class Bench:
        def review(self, code, folder):
            folder.mkdir()
            return (
                Review("blocked", faults=1)
                if code == "original"
                else Review("collision", faults=2)
            )

    edits = []

    def revise(run, photos, code, feedback, *args):
        edits.append((code, feedback))
        return "bad edit"

    monkeypatch.setattr(engine, "revise", revise)
    monkeypatch.setattr(provider, "spend", lambda run: 0)
    engine.iterate(Bench(), tmp_path, [], "test", 0.99, 3, "original", {"attempts": []})
    assert edits[1][0] == "original"
    assert all(word in edits[1][1] for word in ("blocked", "bad edit", "collision"))


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
@pytest.mark.parametrize("angle", [-21, 21])
def test_tilted_saddle_and_curved_stalk_on_rounded_base(tmp_path, angle):
    code = f"""
deck=dais(8,7,0)
put('3710',0,0,5,.5,90)
put('3710',0,0,6,.5,90)
B=bank(0,7,.5,{angle},0)
sheet([(x,z) for x in range(-2,3) for z in range(-2,2)],0,0,frame(z=.5,parent=B))
T=bend(-5,5,-4,3,3,330)
put('4032a',70,-.5,0,.5,f=T)
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide and result.steps, result.feedback


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_broad_vanes_have_connected_contrasting_edges(tmp_path):
    code = """
sheet([(x,z) for x in range(2) for z in range(-1,22)],0,0)
for i,length in enumerate([6,8,10,12]):
    plume(length,272,frame(0,2,7*i),379,1 if i%2==0 else -1,curved=True)
"""
    result = Workshop().review(code, tmp_path)
    assert result.guide and result.steps, result.feedback


@pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires official part meshes"
)
def test_opposing_barbs_need_clearance(tmp_path):
    code = """
sheet([(x,z) for x in range(2) for z in range(6)],0,0)
plume(6,272,frame(0,2,0),71,1,curved=True)
plume(8,272,frame(0,2,5),71,-1,curved=True)
"""
    result = Workshop().review(code, tmp_path)
    assert not result.guide and "11089" in result.feedback


def test_parallel_plate_runs_stagger_terminal_seams():
    from pip_engineer.sheet import PLATES, pack

    widths = {pid: n for n, pid in PLATES.items()}
    ends = [set(), set()]

    def record(pid, color, x, y, z, *args):
        ends[z].add(x + (widths[pid] + 1) / 2)

    for length in range(2, 65):
        ends = [set(), set()]
        pack(
            record,
            [(x, z) for x in range(length) for z in (0, 1)],
            0,
            0,
            None,
            1,
            False,
            False,
        )
        assert ends[0] & ends[1] == {length}


def test_outline_is_scale_independent_and_localizes_errors():
    from PIL import Image, ImageDraw

    from pip_engineer.outline import mask, measure

    image = Image.new("RGBA", (80, 80))
    ImageDraw.Draw(image).rectangle((10, 10, 69, 69), fill="white")
    target = mask(image)
    scaled = mask(image.resize((160, 160), Image.Resampling.NEAREST))
    assert measure(target, scaled) == {"iou": 1, "missing": [], "excess": []}
    scaled[:64, :64] = False
    result = measure(target, scaled)
    assert result["iou"] == 0.9375 and result["missing"] == [[12, 12, 100]]
    assert measure(scaled, target)["excess"] == result["missing"]
    assert mask(Image.new("RGB", (5, 5), "white")) is None
    assert mask(Image.new("RGBA", (5, 5))) is None


def test_bounded_dimensions_leave_stud_mounts_unchanged():
    from pip_engineer.proportions import adjust

    src = "T=bend(0,1,2,rise=4,reach=5,color=1)\nplume(10,272,f=T)\n"
    changed = adjust(src, -2, 2)
    assert "bend(0, 1, 2, rise=min(48, max(1, 4 + 2)), reach=5, color=1)" in changed
    assert "plume(min(12, max(6, 10 + -2)), 272, f=T)" in changed
    assert adjust("put('3001',0,0,0,0)", -2, 2) is None


def test_bad_proportion_candidate_cannot_replace_valid_design(tmp_path, monkeypatch):
    from pip_engineer.workshop import Review

    class Bench:
        def review(self, code, folder):
            folder.mkdir()
            (folder / "build.py").write_text(code)
            if code == "variant":
                return Review("collision")
            return Review("connected", 12, code, 3, 0)

    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(engine, "compare", lambda *a: "1\nDIFFERENT")
    monkeypatch.setattr(
        engine, "outline", lambda *a: {"iou": 0.5, "missing": [], "excess": []}
    )
    monkeypatch.setattr(engine, "propose", lambda *a: "variant")
    monkeypatch.setattr(engine, "sculpt", lambda run, photos, code, *a: code)
    data = {"attempts": []}
    engine.iterate(Bench(), tmp_path, ["photo"], "test", 0.99, 3, "first", data)
    assert data["attempts"][1]["local_proportions"]
    assert data["accepted"] == 0 and (tmp_path / "model.ldr").read_text() == "first"


def test_sweep_rotates_only_matching_pivot_mounted_surfaces():
    from pip_engineer.proportions import adjust

    source = """A=pivot(x,y,z,angle,0)
plume(n,272,A,side=-1)
B=pivot(x,y,z,angle,0)
plume(n,272,A,side=1)
"""
    changed = adjust(source, 0, 0, 12)
    assert "A = pivot(x, y, z, angle + -12, 0)" in changed
    assert "B = pivot(x, y, z, angle, 0)" in changed
    assert adjust("plume(n,272,A,side=-1)", 0, 0, 12) is None
