"""Backfilled measurements are evidence. Only explicitly tested cases may enter analysis."""

from dataclasses import replace

import numpy as np
import pytest

from pip_premium_chatgpt.engine import backfill, ldraw, parts, physical
from pip_premium_chatgpt.engine.catalog import db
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
        physical.analyze([replace(model[0], part="4274")], backfill=True)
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
