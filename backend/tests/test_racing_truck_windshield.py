"""The clear windshield follows the front face of the OMR 5563-1 cab."""
import numpy as np

from fable_agent.examples.full_vehicle import find_vehicle, load_vehicle


def test_clear_panes_cover_original_cab_at_source_rake():
    truck = load_vehicle(find_vehicle("Racing Truck (Model Team)", None))
    panes = sorted((p for p in truck.rows if p.part == "60581" and p.color == 47),
                   key=lambda p: p.position[0])
    assert len(panes) == 3

    # The original 6267 face goes from (y=-288, z=-260) to (y=-196, z=-280).
    # Measure the outside of the glass, not the part origins on its rear studs.
    for pane, left in zip(panes, (-120, -40, 40)):
        face = np.array([[x, y, 10] for x in (-40, 40) for y in (0, 72)])
        world = face @ np.reshape(pane.matrix, (3, 3)).T + pane.position
        np.testing.assert_allclose([min(world[:, 0]), max(world[:, 0])], [left, left + 80])
        np.testing.assert_allclose([min(world[:, 1]), max(world[:, 1])], [-280, -210], atol=1)
        np.testing.assert_allclose(world[:, 2], -260 - (world[:, 1] + 288) * 20 / 92, atol=1)


def test_raked_windshield_trim_clears_roof_underside():
    truck = load_vehicle(find_vehicle("5563-1", None))
    caps = [p for p in truck.rows if p.module == "windshield" and p.part == "6636"]
    assert len(caps) == 2
    for cap in caps:
        # The 1 x 6 tile is 20 LDU deep. Check its highest edge against the roof.
        top = np.array([[0, 0, -10], [0, 0, 10]])
        world = top @ np.reshape(cap.matrix, (3, 3)).T + cap.position
        assert -288 < min(world[:, 1]) < -287
