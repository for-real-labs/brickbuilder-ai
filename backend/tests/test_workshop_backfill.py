"""Backfilled measurements are evidence. Only explicitly tested cases may enter analysis."""

from dataclasses import replace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import backfill, ldraw, mechanical, parts, physical
from pip_premium_chatgpt.engine.assembly import Planner, remap
from pip_premium_chatgpt.engine.catalog import db
from scripts import check_mechanical_fits as fits
from scripts.backfill_workshop_profiles import fixture, reader, surrounds

LIBRARY = pytest.mark.skipif(
    not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)


def test_catalog_is_fully_accounted_for_and_extensions_are_disjoint():
    rows = backfill.measurements()
    assert rows.keys() == set(db("available")) - parts.APPROVED
    assert set(backfill.tested()) <= rows.keys()
    for key, row in rows.items():
        low, high = np.array(row["bounds"])
        assert np.all(high > low), key
        if row["source"] != "ldraw":
            assert key not in backfill.tested()
        if row["geometry"] != key:
            assert row["review"] and row["source"] == "alternate"
    assert rows["4274"]["ports"][0][0] == "pin"
    assert rows["3701"]["ports"][0][0] == "pin_hole"
    assert rows["3705"]["ports"][0][0] == "axle"
    assert "4274" not in backfill.tested()


def test_socket_probe_rejects_a_solid_center_open_side_or_loose_fit():
    corners = np.array([[-6, -6], [-6, 6], [6, 6], [6, -6]])
    walls = np.stack([corners, np.roll(corners, 1, axis=0)], axis=1)
    assert surrounds(walls, (0, 0))
    assert not surrounds(walls[:-1], (0, 0))
    assert not surrounds(walls * 2, (0, 0))
    assert not surrounds(walls, (1, 0))
    assert not surrounds(np.concatenate((walls, [[[-1, 0], [1, 0]]])), (0, 0))


@LIBRARY
def test_regenerate_representative_measurements():
    measure = reader(None)
    for part in ("87609", "26047", "3701", "4274", "3705"):
        saved = backfill.measurements()[part]
        assert measure(part) == {k: v for k, v in saved.items() if k != "name"}


@LIBRARY
def test_check_every_registered_fixture_and_reject_overlaps():
    for part, metadata in backfill.tested().items():
        model = fixture(part)
        report, _, order, _ = physical.analyze(model, backfill=True)
        assert report["exportable"] and report["assembly"]["replay_verified"], (
            part,
            report["errors"],
        )
        assert len(order) == len(model)
        n = len(backfill.supported(part).sockets)
        assert report["clutch_points"] == n * (1 + int(metadata["base"])), part
        model[1] = replace(model[1], xyz=model[1].xyz - [0, 2, 0])
        invalid = physical.analyze(model, backfill=True, planning=False)[0]
        assert any(error[0] == "collision" for error in invalid["errors"]), part


@LIBRARY
def test_catalog_enabled_by_default_and_legacy_analysis_is_identical():
    model = fixture("26047")
    with pytest.raises(ValueError, match="No certified"):
        physical.analyze(model, backfill=False)
    original = [
        ldraw.Instance("3024", 0, np.array([0, y, 0]), ldraw.IDENTITY) for y in (8, 0)
    ]
    assert physical.analyze(original) == physical.analyze(original, backfill=False)
    assert physical.analyze(model)[0]["exportable"]
    with pytest.raises(ValueError, match="No certified"):
        physical.analyze(model, backfill=False)
    assert not physical.analyze([replace(model[0], part="11269")], backfill=True)[0]["valid"]
    for p, reason in [
        (model[0], "missing_backfill_support"),
        (replace(model[0], color=9999), "unverified_color"),
        (replace(model[0], matrix=np.diag([1, -1, -1])), "unsupported_orientation"),
    ]:
        invalid = physical.analyze([p], backfill=True)[0]
        assert reason in {e[0] for e in invalid["errors"]}


@LIBRARY
def test_changed_mount_cannot_use_saved_fixture(monkeypatch):
    backfill.supported.cache_clear()
    entry = backfill.measurements()["6179"]
    monkeypatch.setitem(entry, "socket_candidates", [[0, 8, 0]])
    with pytest.raises(ValueError, match="geometry changed"):
        backfill.supported("6179")


def test_mechanical_catalog_and_all_roots_have_a_supported_mount():
    entries = mechanical.registry()
    assert not entries.keys() & backfill.tested().keys()
    assert entries.keys() & parts.APPROVED == parts.ROAD_RIMS | parts.WHEEL_SHAFTS
    for number, entry in entries.items():
        if number in parts.WHEEL_SHAFTS:
            assert entry["host"] == ("3705" if number == "32123" else "32064a")
        elif number in parts.ROAD_RIMS:
            assert entry["host"] == "3705" and entry["kind"] == "axle_hole"
        else:
            assert backfill.measurements()[number]["source"] == "ldraw"
        expected = {k: v for k, v in entry.items() if k not in {"signature", "additional_signatures"}}
        assert expected in fits.candidates(number), number
        seen = {number}
        host = entry["host"]
        while host in entries:
            assert host not in seen
            seen.add(host)
            host = entries[host]["host"]
        assert host in backfill.tested() or host in parts.APPROVED
    assert {entries[n]["kind"] for n in ("4274", "3705", "30374", "14704")} == {
        "pin",
        "axle",
        "clip",
        "ball",
    }


@LIBRARY
def test_mechanical_poses_have_clear_approach_transverse_contact_and_replay():
    for number, entry in mechanical.registry().items():
        assert fits.clear(number, entry), number
        assert fits.engaged(number, entry), number
        model = fits.fixture(number)
        report, _, order, _ = physical.analyze(model, backfill=True)
        assert report["exportable"] and report["assembly"]["replay_verified"], (
            number,
            report["errors"],
        )
        assert report["mechanical_connections"][entry["kind"]] > 0
        saved = remap(order.operations, {old: new for new, old in enumerate(order)})
        replay = physical.analyze(
            [model[i] for i in order], replay=saved, backfill=True
        )[0]
        assert replay["exportable"], (number, replay["errors"])
        assert len(order) == len(model)
        i = next(i for i, p in enumerate(model) if p.part == number)
        model[i] = replace(model[i], xyz=model[i].xyz + [1, 0, 0])
        bad = physical.analyze(model, backfill=True, planning=False)[0]
        assert not bad["valid"] and any(
            e[0].startswith("unseated_") for e in bad["errors"]
        ), number


@LIBRARY
@pytest.mark.parametrize("number", ["3673", "3705", "30374", "14704", "64648", "24130"])
def test_mechanical_joints_rotate_together_and_require_correct_clocking(number):
    model = fits.fixture(number)
    rot = parts.rotation("R")
    rotated = [
        replace(p, xyz=rot @ p.xyz + [20, 16, -20], matrix=rot @ p.matrix)
        for p in model
    ]
    report = physical.analyze(rotated, backfill=True)[0]
    assert report["exportable"], report["errors"]
    i = next(i for i, p in enumerate(model) if p.part == number)
    rotated[i] = replace(rotated[i], matrix=rotated[i].matrix @ rot)
    assert not physical.analyze(rotated, backfill=True)[0]["valid"]


@LIBRARY
def test_pin_cannot_double_occupy_or_pass_through_obstacle():
    model = fits.fixture("3673")
    duplicate = physical.analyze([*model, model[1]], backfill=True)[0]
    assert "occupied_connector" in {e[0] for e in duplicate["errors"]}
    # A second pillar clear of the final pin sits directly in its withdrawal path.
    obstacle = [replace(p, xyz=p.xyz + [0, 0, 60]) for p in model[2:-1]]
    obstacle.append(ldraw.Instance("3005", 0, np.array([0, 0, 60]), ldraw.IDENTITY))

    scene = model + obstacle
    report, _, _, adj = physical.analyze(scene, backfill=True, planning=False)
    assert report["valid"], report["errors"]
    links = {(0, 1): (0, 0, 1)}
    pairs = {(i, j) for i, neighbors in enumerate(adj) for j in neighbors if i < j}
    planner = Planner(scene, adj, pairs, {}, {}, {}, range(len(scene)), pulls=links)
    assert planner.blocker(1, set(range(len(scene))) - {1}, (0, 0, 1)) == len(scene) - 1


@LIBRARY
def test_joint_pose_and_withdrawal_are_bound_to_the_measured_mesh(monkeypatch):
    model = fits.fixture("4274")
    _, _, order, _ = physical.analyze(model, backfill=True)
    saved = remap(order.operations, {old: new for new, old in enumerate(order)})
    saved[-1]["pull"] = (0, 1, 0)
    result = physical.analyze([model[i] for i in order], replay=saved, backfill=True)[0]
    assert not result["valid"] and not result["exportable"]
    mechanical.profile.cache_clear()
    monkeypatch.setitem(mechanical.registry()["4274"], "offset", [0, 10, 11])
    with pytest.raises(ValueError, match="geometry changed"):
        mechanical.profile("4274")


def test_designer_search_includes_unmounted_details_from_image_and_text():
    from pip_premium_chatgpt.engine import stock_choices as stock

    assert set(stock.index()[0]) == set(db("available")) | stock.unmapped().keys()
    assert stock.search("human tousled hair")[0] == "10048"
    assert stock.search("19482")[0] == "19482"
    assert stock.search("gds-90596")[0] == "gds-90596"
    assert stock.search("feet")
    advice = stock.guidance(
        "fisherman", [{"section": "head", "detail": "tousled hair"}]
    )
    assert "64648 Fish" in advice and "10048 Figure" in advice
    assert "via 30374 then 15712" in advice


@LIBRARY
def test_every_catalog_extension_can_be_requested_and_only_verified_mounts_place():
    from pip_premium_chatgpt.engine import stock_choices as stock

    for n in backfill.measurements():
        color = min(parts.colors(n), default=0)
        if n in backfill.tested() or mechanical.has_profile(n) or n in backfill.FOUNDATIONS:
            additions = stock.mount(n, ldraw.ZERO, color, "R", "test")
            assert additions[-1].part == n
            assert all(p.color in parts.colors(p.part) for p in additions)
        else:
            with pytest.raises(
                ValueError, match="Missing mount|Missing production|No supported color"
            ):
                stock.mount(n, ldraw.ZERO, color, "R", "test")


@LIBRARY
@pytest.mark.parametrize(
    ("part", "color", "adapters"), [("64648", 4, ["15712", "30374"]), ("6179", 0, [])]
)
def test_preferred_details_reach_export_and_replay(tmp_path, part, color, adapters):
    from pip_premium_chatgpt.engine import export, repair

    draft = repair.construct(
        f'plate(0,0,0,4,4,0) preferPart("{part}",1,1,1,{color},"B","detail")'
    )
    assert draft.ready() and draft.parts[-1].part == part
    assert draft.changes[-1]["supports"] == adapters
    assert export.export(draft, tmp_path, size=180)["exportable"]
    assert f"{part}.dat" in (tmp_path / "model.ldr").read_text()


@LIBRARY
def test_part_gap_survives_rejected_draft_and_has_real_fallback(tmp_path):
    from pip_premium_chatgpt.engine import notes, review
    from pip_premium_chatgpt.engine.paths import write_json

    src = """plate(0,0,0,4,4,0)
    section("head")
    preferPart("10048",1,1,1,0,"B","tousled hair on head","3024",0,1,"3626b")
    preferPart("64648",2,2,1,4,"R","fish held by hand","",4,1,"stud")
    preferPart("6179",1,1,1,0,"B","cover")"""
    draft, info = review.stage(tmp_path, "v1", src, size=160)
    assert info["valid"], info
    assert [p.part for p in draft.parts][1:] == ["3024"]
    assert "Missing mount" in review.feedback(draft, info)
    write_json(
        tmp_path / "attempt.json", {"selected": "v2", "variants": {"v1": {}, "v2": {}}}
    )
    hair, fish, cover = notes.describe(tmp_path)["part_gaps"]
    assert hair["part"] == "10048" and hair["section"] == "head"
    assert hair["used"] == "3024" and hair["xzy"] == [1, 1, 1]
    assert hair["candidate"] == "v1" and not hair["selected"]
    assert fish["requested_host"] == "stud" and "30374" in fish["failures"][0]["reason"]
    assert "used" not in cover and cover["failures"]


@LIBRARY
def test_structural_request_is_distinct_from_tested_failure(tmp_path):
    from pip_premium_chatgpt.engine import notes, review
    from pip_premium_chatgpt.engine.paths import write_json

    src = """section("frame")
    plate(0,0,0,4,4,0)
    flagMount("19482","axle","pneumatic piston support","plate frame")"""
    draft, info = review.stage(tmp_path, "v1", src, size=160)
    assert info["valid"] and len(draft.parts) == 1
    write_json(tmp_path / "attempt.json", {"selected": "v1", "variants": {"v1": {}}})
    (gap,) = notes.describe(tmp_path)["part_gaps"]
    assert gap["source"] == "agent request" and gap["selected"]
    assert (
        gap["requested_host"] == "axle" and "used" not in gap and "failures" not in gap
    )
    assert gap["proposed_alternative"] == "plate frame"


def test_part_search_uses_design_roles_and_scoped_example_tags():
    from pip_premium_chatgpt.engine import part_tags
    from pip_premium_chatgpt.engine import stock_choices as stock

    for query, number in [
        ("palm fingers", "983"),
        ("trout", "64648"),
        ("chest robot", "30375"),
        ("angled incline", "15068"),
        ("pole tackle", "93222"),
        ("eye pupil", "98138"),
    ]:
        assert stock.search(query)[0] == number
    assert "27261" in stock.search("feet")
    assert "neck bracket" in part_tags.keywords("36841", "")
    assert "neck bracket" not in part_tags.keywords("983", "Hand")
    assert set(part_tags.USES) <= db("available").keys()
    assert all(part_tags.keywords(n, row[0]) for n, row in stock.index()[0].items())
    for n, (_, tags, label, _) in stock.index()[0].items():
        assert len(tags - label) >= 10, n
    assert all(stock.search(n)[0] == n for n in db("available"))


@LIBRARY
def test_new_accessory_supports_and_occupied_stud():
    assert parts.colors("22483") == {84}
    assert mechanical.registry()["10164"]["host"] == "3626b"
    assert mechanical.registry()["11618"]["kind"] == "small_pin"
    model = fits.fixture("11089")
    assert model[0].part == "3062b"
    extra = ldraw.Instance("3024", 0, np.array([0, -8, 0]), ldraw.IDENTITY)
    report = physical.analyze([*model, extra])[0]
    assert ["occupied_connector", 0, 1, len(model)] in report["errors"]
    assert not report["exportable"]


def check_replay(model):
    report, _, order, _ = physical.analyze(model)
    assert report["valid"] and report["assembly"]["replay_verified"], report["errors"]
    saved = remap(order.operations, {old: new for new, old in enumerate(order)})
    replay = physical.analyze([model[i] for i in order], replay=saved)[0]
    assert replay["valid"] and replay["assembly"]["replay_verified"]
    return replay


@LIBRARY
@pytest.mark.parametrize("direction", "BLRF")
@pytest.mark.parametrize("angle", [-45, -22.5, 0, 22.5, 45, 60])
def test_single_handle_joint_carries_a_plate(direction, angle):
    from pip_premium_chatgpt.engine import handle_clip

    base = ldraw.Instance("3031", 0, np.array([10., 0, 10]), np.eye(3))
    clip = ldraw.Instance("15712", 4, np.array([0., -8, 0]), parts.rotation(direction))
    handle = handle_clip.mounted(clip, angle, 15)
    plate = replace(handle, part="3024", xyz=handle.xyz - 8 * handle.matrix[:, 1])
    report = check_replay([base, clip, handle, plate])
    assert report["exportable"] and report["clip_hinges"] == 1


@LIBRARY
def test_handle_requires_one_unoccupied_aligned_clip():
    from pip_premium_chatgpt.engine import handle_clip

    clip = ldraw.Instance("15712", 4, np.array([0., -8, 0]), np.eye(3))
    handle = handle_clip.mounted(clip, 0, 15)
    for bad in [replace(handle, xyz=handle.xyz + [0, 0, 1]),
                replace(handle, matrix=handle.matrix @ parts.rotation("F"))]:
        report = physical.analyze([clip, bad])[0]
        assert not report["valid"] and not report["clip_hinges"]
    for extra, reason in [(handle, "duplicate_clip_hinge"),
                          (mechanical.place(clip, "30374", 0), "occupied_connector")]:
        report = physical.analyze([clip, handle, extra])[0]
        assert reason in {e[0] for e in report["errors"]}


@LIBRARY
def test_segmented_rod_requires_seated_root_and_exact_depth():
    from pip_premium_chatgpt.engine.contact import contact

    model = fits.fixture("37762")
    tip = next(p for p in model if p.part == "37762")
    for _ in range(15):
        child = mechanical.extend_rod(tip, 308)
        assert not contact(child, tip)
        assert not contact(child, tip, child.matrix[:, 1])
        model.append(child)
        tip = child
    report = check_replay(model)
    assert report["mechanical_connections"]["bar_socket"] == 16
    assert report["weak_links"] and not report["exportable"]
    for broken in [model[-15:], model + [tip], model[:-1] + [replace(tip, xyz=tip.xyz + [0, 0, 1])]]:
        assert not physical.analyze(broken)[0]["valid"]


@LIBRARY
def test_angled_collar_needs_independent_support():
    from pip_premium_chatgpt.engine import handle_clip

    base = ldraw.Instance("3031", 0, np.array([10., 0, 10]), np.eye(3))
    hinge = ldraw.Instance("3937", 4, np.array([0., -24, 10]), parts.rotation("R"))
    lid = parts.roof_lid(hinge, "R", 22)
    clip = ldraw.Instance(
        "15712", 4, lid.xyz + lid.matrix @ [10, -8, 0], lid.matrix @ parts.rotation("L")
    )
    handle = handle_clip.mounted(clip, -45, 15)
    plate = replace(handle, part="3024", xyz=handle.xyz - 8 * handle.matrix[:, 1])
    report = check_replay([base, hinge, lid, clip, handle, plate])
    assert report["exportable"] and report["clip_hinges"] == 1
    floating = physical.analyze([clip, handle, plate])[0]
    assert "missing_pivot" in {e[0] for e in floating["errors"]}


@LIBRARY
@pytest.mark.parametrize("hand,offset", [("L", 110.), ("R", -110.)])
def test_long_angled_rod_replays_in_both_directions(hand, offset):
    base = ldraw.Instance("92438", 0, np.array([offset, 0, 10]), np.eye(3))
    hinge = ldraw.Instance("3937", 4, np.array([0., -24, 10]), parts.rotation(hand))
    lid = parts.roof_lid(hinge, hand, 30)
    clip = ldraw.Instance("15712", 4, lid.xyz + lid.matrix @ [10, -8, 0], lid.matrix)
    bar = mechanical.place(clip, "30374", 308)
    model = [base, hinge, lid, clip, bar, mechanical.place(bar, "37762", 308)]
    for _ in range(15):
        model.append(mechanical.extend_rod(model[-1], 308))
    report = check_replay(model)
    assert report["mechanical_connections"] == {"clip": 1, "bar_socket": 16}
    assert not physical.analyze(model[:4] + model[5:])[0]["valid"]


@LIBRARY
def test_terrier_collar_clears_clip_at_sixty_degrees():
    """Check the arms at the real angle, with the cylindrical bar facets aligned."""
    from pip_premium_chatgpt.engine import handle_clip

    clip = ldraw.Instance("15712", 4, np.zeros(3), np.eye(3))
    handle = handle_clip.mounted(clip, 60, 15)
    assert handle_clip.seated_bar_clear(clip, handle)
    assert not handle_clip.seated_bar_clear(clip, handle_clip.mounted(clip, 45, 15))
    assert np.allclose(handle.xyz + handle.matrix @ handle_clip.BAR, handle_clip.CLIP)
    with pytest.raises(ValueError):
        handle_clip.mounted(clip, 61, 15)
    displaced = replace(handle, xyz=handle.xyz + [0, 0, 0.1])
    assert not physical.analyze([clip, displaced])[0]["clip_hinges"]
    assert not handle_clip.seated_bar_clear(clip, displaced)


@LIBRARY
def test_collar_recheck_keeps_non_bar_geometry(monkeypatch):
    from types import SimpleNamespace
    from pip_premium_chatgpt.engine import handle_clip

    clip = ldraw.Instance("15712", 4, np.zeros(3), np.eye(3))
    handle = handle_clip.mounted(clip, 60, 15)
    # A non-bar triangle cuts through the clip's base in world coordinates.
    extra = (np.array([[0, -2, 0], [0, 3, 5], [0, 3, -5]]) - handle.xyz) @ handle.matrix
    modified = np.concatenate([ldraw.geometry("26047").faces, extra[None]])
    monkeypatch.setattr(
        handle_clip, "geometry",
        lambda part: SimpleNamespace(faces=modified) if part == "26047" else ldraw.geometry(part),
    )
    assert not handle_clip.seated_bar_clear(clip, handle)

@LIBRARY
@pytest.mark.parametrize("number", ["gds-2236", "gds-2237", "gds-2238"])
def test_foundations_need_ground_and_only_offer_top_studs(number):
    from pip_premium_chatgpt.engine import stock_choices as stock

    color = min(parts.colors(number))
    base, = stock.mount(number, ldraw.ZERO, color, "R", "foundation")
    assert not len(parts.profile(number).sockets)
    with pytest.raises(ValueError, match="foundation seat"):
        stock.mount(number, ldraw.ZERO, color, "R", "foundation", seat=2)
    brick = ldraw.Instance("3022", 0, np.array([-10, -16, -10]), ldraw.IDENTITY)
    report = physical.analyze([base, brick])[0]
    assert report["exportable"] and report["assembly"]["replay_verified"]
    assert report["clutch_points"] == 4
    for model, expected in [
        ([base, replace(brick, xyz=np.array([0, 8, 0]))], "elevated_foundation"),
        ([replace(base, matrix=np.diag([1, -1, -1]))], "unsupported_orientation"),
    ]:
        errors = physical.analyze(model, planning=False)[0]["errors"]
        assert expected in {e[0] for e in errors}


@LIBRARY
@pytest.mark.parametrize("number,host", [
    ("2736", "32064a"), ("95673", "15712"), ("50951", "42610"),
    ("2494", "2493b"), ("61254", "66727"), ("53585", "3705"),
])
def test_recessed_and_short_mounts_reject_displaced_host(number, host):
    model = fits.fixture(number)
    assert mechanical.registry()[number]["host"] == host
    index = next(i for i, p in enumerate(model) if p.part == number)
    model[index] = replace(model[index], xyz=model[index].xyz + [1, 0, 0])
    errors = physical.analyze(model, planning=False)[0]["errors"]
    assert any(e[0].startswith("unseated_") and e[1] == index for e in errors)


@LIBRARY
@pytest.mark.parametrize("number", ["gds-2236", "gds-2237", "gds-2238"])
def test_foundation_request_aligns_to_integer_core_grid(number):
    from pip_premium_chatgpt.engine import repair

    color = min(parts.colors(number))
    draft = repair.construct(
        f'plate(0,0,1,4,4,0) preferPart("{number}",2,2,0,{color},"B","ground")'
    )
    assert draft.ready() and draft.changes[-1]["used"] == number
    assert draft.report["clutch_points"] == 16


@LIBRARY
@pytest.mark.parametrize("number", sorted(fits.SNAP_SOCKETS))
def test_socket_clearance_only_applies_to_the_registered_pose(number):
    entry = mechanical.registry()[number]
    assert fits.clear(number, entry)
    assert fits.engaged(number, entry)
    for bad in [
        dict(entry, pull=[-v for v in entry["pull"]]),
        dict(entry, offset=[0, 0, 0]),
        dict(entry, host="3024"),
    ]:
        assert not fits.clear(number, bad)
    mesh = ldraw.geometry(entry["host"]).faces.astype(float)
    _, center, radius, _ = fits.SNAP_SOCKETS[number]
    travel = fits.socket_envelope(number, mesh, inserting=True)
    changes = np.linalg.norm(mesh - travel, axis=2)
    assert np.isclose(changes.max(), 0.8, atol=0.001)
    assert not changes[np.linalg.norm(mesh - center, axis=2) > radius + 0.01].any()


@LIBRARY
@pytest.mark.parametrize("number", ["2815", "11957", "67140", "30028b", "59895", "92409"])
def test_bead_clearance_does_not_change_tread_or_accept_other_rims(number):
    mesh = ldraw.geometry(number).faces.astype(float)
    old = mesh.copy()
    radius = np.linalg.norm(old[:, :, :2], axis=2)
    fits.seated_tire(number, mesh)
    assert np.array_equal(mesh[radius == radius.max()], old[radius == radius.max()])
    assert np.max(np.linalg.norm(mesh - old, axis=2)) <= 0.301
    assert not fits.clear(number, dict(mechanical.registry()[number], host="3024"))


@LIBRARY
@pytest.mark.parametrize("number", ["2851", "50923", "2854", "18947", "3742", "92590"])
def test_bearing_and_accessory_tests_keep_the_original_cad(number):
    entry = mechanical.registry()[number]
    host = ldraw.geometry(entry["host"])
    piece = ldraw.geometry(number)
    snapshots = [mesh.faces.copy() for mesh in (host, piece)]
    assert fits.clear(number, entry) and fits.engaged(number, entry)
    for mesh, original in zip((host, piece), snapshots):
        assert np.array_equal(mesh.faces, original)


@LIBRARY
@pytest.mark.parametrize("number", ["30647", "24204", "24375"])
def test_friction_pin_checks_are_bound_to_the_actual_bores(number):
    entry = mechanical.registry()[number]
    assert fits.clear(number, entry)
    assert not fits.clear(number, dict(entry, offset=[0, 0, 0]))
    assert not fits.clear(number, dict(entry, host="3024"))
    if number == "30647":
        from pip_premium_chatgpt.engine.contact import contact

        host, fairing, *_ = fits.fixture(number)
        assert not contact(host, fairing)
        assert host.part == "3701" and fairing.part == number


# Last 58 geometry-backed designs in the December 28 snapshot.
NEW_PLACEMENTS = (
    "13756 14045 15362 15392 18920 24132 2447b 2507 25111 27150 "
    "30046 30090b 30106 30377 30394 32019 33048 33051 33078 33172 "
    "33183 35157 3711 40243 4133 42509 4342 4346 44309 4448 "
    "4533 4742 50747 55976 55978 60602 60608 60614 61287 61480 "
    "61481 6155 65066 70695 72824 86500 87612 92092 93069 93223 "
    "98134 983 98587 gds-2080 gds-2177 gds-90136 gds-90245 u9241 "
).split()


@LIBRARY
@pytest.mark.parametrize("number", NEW_PLACEMENTS)
def test_remaining_stock_places_and_replays_in_all_four_directions(number):
    from pip_premium_chatgpt.engine import stock_choices

    template = fits.fixture(number)
    path = stock_choices.chain(number)
    seat = template[0].xyz + parts.profile(path[-1]).sockets[0]
    for facing in "FBLR":
        rot = parts.rotation(facing)
        model = stock_choices.mount(number, rot @ seat, min(parts.colors(number)), facing, "test")
        assert [p.part for p in model] == path[::-1]
        model.extend(
            replace(p, xyz=rot @ p.xyz, matrix=rot @ p.matrix)
            for p in template[len(path):]
        )
        report, _, order, _ = physical.analyze(model)
        assert report["exportable"], report["errors"]
        saved = remap(order.operations, {old: new for new, old in enumerate(order)})
        replay = physical.analyze([model[i] for i in order], replay=saved)[0]
        assert replay["exportable"] and replay["assembly"]["replay_verified"]
        if number == "13756":
            assert any(set(op["ids"]) == {0, 1} for op in order.operations)
        if mechanical.registry()[number]["kind"] in mechanical.LOOSE:
            assert report["loose_display_parts"] == [len(path) - 1]


@LIBRARY
@pytest.mark.parametrize("number", ["87612", "30394", "gds-2177", "72824", "60602", "56145"])
def test_new_mount_cannot_float_or_use_the_wrong_frame(number):
    model = fits.fixture(number)
    i = next(k for k, p in enumerate(model) if p.part == number)
    model[i] = replace(model[i], xyz=model[i].xyz + [0, 2, 0])
    assert not physical.analyze(model)[0]["exportable"]


@LIBRARY
def test_display_support_is_upright_and_has_no_clutch():
    from pip_premium_chatgpt.engine import stock_choices

    model = fits.fixture("72824")
    report = physical.analyze(model)[0]
    assert report["clutch_points"] == physical.analyze([model[0], *model[2:]])[0]["clutch_points"]
    assert "loose display" in stock_choices.guidance("72824", [])
    assert "preassembled" in stock_choices.guidance("13756", [])
    flipped = np.diag([1, -1, -1])
    moved = [replace(p, xyz=flipped @ p.xyz, matrix=flipped @ p.matrix) for p in model]
    issues = []
    mechanical.connections(moved, {1}, lambda *args: issues.append(args))
    assert issues == [("tilted_display_seat", 1)]


@LIBRARY
def test_guitar_clip_rejects_unverified_mesh(monkeypatch):
    mechanical.profile.cache_clear()
    monkeypatch.setattr(mechanical, "mesh_digest", lambda number: "unknown")
    with pytest.raises(ValueError, match="Mechanical geometry changed for gds-m182"):
        mechanical.profile("gds-m182")
