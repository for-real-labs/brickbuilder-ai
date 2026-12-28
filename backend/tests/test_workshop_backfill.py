"""Backfilled measurements are evidence. Only explicitly tested cases may enter analysis."""

from dataclasses import replace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import backfill, ldraw, mechanical, parts, physical
from pip_premium_chatgpt.engine.assembly import Planner, remap
from pip_premium_chatgpt.engine.catalog import db
from scripts import check_mechanical_fits as fits
from scripts.backfill_workshop_profiles import fixture, reader, surrounds

LIBRARY = pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")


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
def test_default_rejects_backfill_and_existing_analysis_is_identical():
    model = fixture("26047")
    with pytest.raises(ValueError, match="No certified"):
        physical.analyze(model)
    original = [ldraw.Instance("3024", 0, np.array([0, y, 0]), ldraw.IDENTITY) for y in (8, 0)]
    assert physical.analyze(original) == physical.analyze(original, backfill=True)
    assert physical.analyze(model, backfill=True)[0]["exportable"]
    with pytest.raises(ValueError, match="No certified"):
        physical.analyze(model)
    with pytest.raises(ValueError, match="No tested"):
        physical.analyze([replace(model[0], part="19482")], backfill=True)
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


def test_mechanical_catalog_is_disjoint_and_all_roots_have_a_supported_mount():
    entries = mechanical.registry()
    assert not entries.keys() & (backfill.tested().keys() | parts.APPROVED)
    for number, entry in entries.items():
        assert backfill.measurements()[number]["source"] == "ldraw"
        expected = {k: v for k, v in entry.items() if k != "signature"}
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
        replay = physical.analyze([model[i] for i in order], replay=saved, backfill=True)[0]
        assert replay["exportable"], (number, replay["errors"])
        assert len(order) == len(model)
        i = next(i for i, p in enumerate(model) if p.part == number)
        model[i] = replace(model[i], xyz=model[i].xyz + [1, 0, 0])
        bad = physical.analyze(model, backfill=True, planning=False)[0]
        assert not bad["valid"] and any(e[0].startswith("unseated_") for e in bad["errors"]), number


@LIBRARY
@pytest.mark.parametrize("number", ["3673", "3705", "30374", "14704", "64648", "24130"])
def test_mechanical_joints_rotate_together_and_require_correct_clocking(number):
    model = fits.fixture(number)
    rot = parts.rotation("R")
    rotated = [replace(p, xyz=rot @ p.xyz + [20, 16, -20], matrix=rot @ p.matrix) for p in model]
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
