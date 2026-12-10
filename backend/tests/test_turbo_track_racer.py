"""Regressions for the body assemblies missing from the first Brickwith conversion."""
import pytest

from fable_agent.examples.full_vehicle import find_vehicle, load_vehicle


def test_registered_turbo_track_racer_keeps_its_cabin_and_bodywork():
    source = load_vehicle(find_vehicle("Turbo Track Racer 31070-1", None))
    assert source.example.set_id == "31070-1-brickwith"

    # The three tinted panes span the dashboard and follow the OMR windshield rake.
    panes = [row for row in source.rows if row.module == "windshield" and row.part == "60581"]
    assert sorted(row.position[0] for row in panes) == [-80, 0, 80]
    assert all(row.color == 40 and row.matrix[4] == pytest.approx(0.5, abs=0.001) for row in panes)

    headrests = [row for row in source.rows if row.module == "seat-back" and row.part == "3069b"]
    assert sorted(row.position[0] for row in headrests if row.color == 14) == [-60, 60]

    wing = [row for row in source.rows if row.module == "spoiler" and row.part == "88930"]
    assert sorted(row.position[0] for row in wing if row.color == 0) == [-80, 0, 80]

    # Both grille tiles sit behind the curved, three-color leading edge.
    nose = [row for row in source.rows if row.module == "hood" and row.part == "61678"]
    vents = [row for row in source.rows if row.module == "hood" and row.part == "2412b"]
    assert {row.color for row in nose} == {1, 15, 322}
    assert len(vents) == 2
    assert max(row.position[2] for row in nose) < min(row.position[2] for row in vents)
