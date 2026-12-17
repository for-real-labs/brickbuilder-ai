"""Fit curved fenders around road tires and blend the crown into sloped bodywork.
Worked Speed Champions example for a 18975 carrier with 18976 rims and 18977 tires.
Measure a new tire's swept radius and width first. Reserve both sidewalls and the
space below the lip. Mount the guard to the chassis, then seat a handed slope on
its outer ledge and a tile on the crown. If the guard is unavailable in body color,
bridge the tire on an inboard support and shape the shoulders above the bridge.
"""


def wheel_arch(carrier, axle, side, color=14, molded=True):
    """Fit one front fender to a horizontal 18975. axle is its centerline at hub height in LDU (Y down, nose toward -Z), side is -1 or +1. Choose molded=False if 18974 is unavailable in the requested color. Returns the crown support ID."""
    if side not in (-1, 1):
        raise ValueError("Choose the left or right side of the axle")
    x, y, z = axle
    turn = (0, 0, -side, 0, 1, 0, side, 0, 0)
    lip_x = x + 50 * side
    forward = "29119" if side == -1 else "29120"
    if molded:
        # The two carrier studs at x +/-30 and z +/-10 seat 32 LDU below the crown.
        crown = place_ldu("18974", color, (x + 40 * side, y - 42, z), turn)
        slope = place_ldu(forward, color, (lip_x, y - 34, z - 20))
        cap = place_ldu("3070b", color, (lip_x, y - 50, z + 10))
        require_joints(carrier, crown, slope)
        require_joints(crown, cap)
    else:
        # The support ends at |x|=40; the tire begins at 42. The bridge underside
        # is 34 LDU above the axle, leaving almost 4 LDU above the 30 LDU tire.
        post = place_ldu("3004", color, (x + 30 * side, y - 34, z), turn)
        crown = place_ldu("3020", color, (x + 40 * side, y - 42, z), turn)
        require_joints(carrier, post, crown)
        slope = place_ldu(forward, color, (lip_x, y - 42, z - 20))
        aft = "29120" if side == -1 else "29119"
        back = place_ldu(aft, color, (lip_x, y - 42, z + 20), (-1, 0, 0, 0, 1, 0, 0, 0, -1))
        require_joints(slope, crown, back)
    return crown
