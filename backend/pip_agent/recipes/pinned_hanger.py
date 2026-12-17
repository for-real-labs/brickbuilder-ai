"""Build, improve, or redesign the cabling on a suspension bridge. When the existing cables look
bulky or unrealistic, one option is slender vertical hangers pinned between the main cables and
roadway. Find axle lengths and connectors that seat at both ends. This changes the cable assembly.
Use other methods for reshaping towers, widening the roadway, or simply repainting parts.
"""

# Worked build script for a rigid suspension hanger. LDraw units, Y down, bridge along Z.
# cable and deck are existing placement IDs. cable_center is the main axle's origin.
# direction is its unit (dy, dz) toward +Z. foot is (x, surface_y, z) at the underside
# center of a 1x2 mounting plate spanning X. Choose an exposed deck stud and offset
# foot x by half a stud from the cable. Mirror the fitting by mirroring x.
# Try one fitting first. If the function returns [], try a different deck stud.
# When building a continuous main cable, also check the joint between adjacent cable rods.
# Test each rod-to-rod splice independently of the hanger. See the cable splice recipe.
# The search reserves 24 LDU at each cable end for couplers. Keep tower parts clear.
import math


def pinned_hanger(cable, deck, cable_center, direction, cable_studs, foot, color=4, shaft_color=0):
    cable_x, cable_y, cable_z = cable_center
    vy, vz = direction
    foot_x, surface_y, foot_z = foot
    if abs(abs(foot_x - cable_x) - 10) > 0.001 or vz <= 0 or abs(vy * vy + vz * vz - 1) > 0.000001:
        raise ValueError("Use a unit cable direction toward +Z and a half-stud lateral foot offset")

    lower_y = surface_y - 22  # pin in a Technic brick on the mounting plate
    bore_y, bore_z = cable_y + 20 * vz, cable_z - 20 * vy  # sliding cross block's pin bore
    offset_y, offset_z = bore_y - lower_y, bore_z - foot_z
    projection = offset_y * vy + offset_z * vz
    stock = [(2, '32062'), (3, '4519'), (4, '3705'), (5, '32073'), (6, '3706'),
             (7, '44294'), (8, '3707'), (9, '60485'), (10, '3737'), (12, '3708'), (16, '50451')]
    best = None
    for studs, axle in stock:
        span = 20 * studs + 30  # hinge-to-hinge distance with the axle seated at both ends
        # Intersect the line of possible upper bores with a circle around the lower hinge.
        discriminant = projection**2 - (offset_y**2 + offset_z**2 - span**2)
        if discriminant < 0:
            continue
        root = math.sqrt(discriminant)
        for slide in (-projection - root, -projection + root):
            upper_y, upper_z = bore_y + slide * vy, bore_z + slide * vz
            drop, drift = lower_y - upper_y, foot_z - upper_z
            if abs(slide) > 10 * cable_studs - 24 or drop < 45 or abs(drift) > 0.18 * drop:
                continue
            fit = (abs(drift) / span, abs(slide), slide, upper_y, upper_z, span, axle)
            if best is None or fit < best:
                best = fit
    if best is None:
        return []

    _, _, slide, upper_y, upper_z, span, axle = best
    shaft_x = 2 * foot_x - cable_x
    dy, dz = (lower_y - upper_y) / span, (foot_z - upper_z) / span
    identity = (1, 0, 0, 0, 1, 0, 0, 0, 1)
    chain = [
        cable,
        place_ldu('6536', color, (cable_x, cable_y + slide * vy, cable_z + slide * vz),
                  (0, 0, -1, vy, vz, 0, vz, -vy, 0)),
        place_ldu('4459', 0, (foot_x, upper_y, upper_z), identity),
        place_ldu('32013', color, (shaft_x, upper_y, upper_z), (-1, 0, 0, 0, dz, -dy, 0, -dy, -dz)),
        place_ldu(axle, shaft_color, (shaft_x, (upper_y + lower_y) / 2, (upper_z + foot_z) / 2),
                  (0, 1, 0, dy, 0, dz, dz, 0, -dy)),
        place_ldu('32013', color, (shaft_x, lower_y, foot_z), (-1, 0, 0, 0, -dz, dy, 0, dy, dz)),
        place_ldu('4459', 0, (foot_x, lower_y, foot_z), identity),
        place_ldu('6541', color, (cable_x, lower_y - 10, foot_z), (0, 0, 1, 0, 1, 0, -1, 0, 0)),
        place_ldu('3023b', color, (foot_x, surface_y - 8, foot_z), identity),
        deck,
    ]
    require_joints(*chain)
    return chain
