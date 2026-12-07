"""The two-sided dog and grooved cup of the 4.8 mm Technic steering CV joint."""

import numpy as np


def spindle_seated(driver, cup):
    """Measure in the cup's frame. All dimensions are LDU from the LDraw parts."""
    frame = np.reshape(cup.matrix, (3, 3))
    turn = frame.T @ np.reshape(driver.matrix, (3, 3))
    centre = frame.T @ np.subtract(driver.position, cup.position)
    # More distant bearings on these parts can still participate in other joints.
    if np.linalg.norm(centre) > 12:
        return None
    # The cup's lips at z=±3.7 narrow to radius 5.7 around a radius-6 ball.
    # 0.25 LDU covers drawing/fit play (0.234 LDU in the 8110 model).
    play = 0.25
    if np.linalg.norm(centre[:2]) > play or abs(centre[2]) > 3.7 - np.sqrt(6**2 - 5.7**2) + play:
        return False
    lug_axis, shaft = turn[:, 1], turn[:, 2]
    # Both radius-2 lugs must enter the opposed 4-wide slots. A rolled ball
    # can have the correct centre and shaft angle while its lugs hit the cup.
    for sign in (-1, 1):
        tip = centre + sign * 8 * lug_axis
        half = 2 * np.sqrt(np.maximum(0, 1 - lug_axis**2))
        if abs(tip[0]) + half[0] > 2 + play or abs(tip[1]) < 6 or tip[2] - half[2] < -5 - play or tip[2] > 4 + play:
            return False
    # The radius-3 neck exits through the opening. Its elliptical cross
    # section widens as it tilts, so a shaft turned too far strikes the lip.
    if shaft[2] <= 0:
        return False
    for z, radius in ((3.7, 5.7), (4, 6), (6, 8)):
        offset = centre[:2] + shaft[:2] * ((z - centre[2]) / shaft[2])
        if np.linalg.norm(offset) + 3 / shaft[2] > radius + play:
            return False
    return True
