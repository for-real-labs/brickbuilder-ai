"""Mount a single molded BrickWith skull (GDS-90596) as a front-facing hood ornament or decoration.
Select an exposed stud near the requested end. On an even-width grille, replace only the trim
covering the two center studs with a centered jumper (15573). Leave room for the projecting jaw.
Use the supplier's white or tan skull when available in the active inventory.
"""


def mount_skull(support, stud_xyz, color=15, pedestal_color=71, turn=(1, 0, 0, 0, 1, 0, 0, 0, 1)):
    """Mount one skull on the indicated upright stud. Pass the supporting placement ID and the world XYZ at the base of its exposed stud, in LDU. Use yaw-only turn to point the face (local -Z) outward. Returns the skull ID."""
    x, y, z = stud_xyz
    seat = (x, y - 8, z)
    pedestal = place_ldu("4073", pedestal_color, seat)
    skull = place_ldu("gds-90596", color, seat, turn)
    require_joints(support, pedestal, skull)
    return skull
