# include: open cockpit recipe
# starter cues: red ferrari, supercar, sunglasses, surveillance
# subjects: pigeon driving, pigeon driver, driving pigeon
# start: bird_driver_scene(0, 0, 0, paint="Red", surveillance=True)
"""A pigeon at the wheel of an open sports car. A stud-mounted bird has tapered wings, a
projecting beak, iridescent throat, and space on its head for optional surveillance equipment.
Choose the paint and equipment to suit the brief. A red and white kerb frames the street.
"""


def bird_driver_scene(x, y, z, paint="Red", surveillance=False):
    """Build a 16x24 street, rolling roadster, driver and dashboard. Low Z is forward. Set surveillance=True for black glasses, wing-level controls, gold collar, CCTV lenses, antenna, dish and monitor lights."""
    module("Street and racing kerb")
    for dx in (0, 8):
        for dz in (0, 8, 16):
            place("41539", "Dark_Bluish_Grey", x + dx, y, z + dz)
    for dx in (0, 4, 8, 12):
        for dz in (0, 6, 12, 18):
            place("3032", "Dark_Bluish_Grey", x + dx, y + 1, z + dz, rot=90)
    # Cross the longitudinal seam away from the tyres.
    for dz in (0, 22):
        place("3020", "Light_Bluish_Grey", x + 6, y + 2, z + dz)
    for dz in range(0, 24, 2):
        place("3069b", "White" if dz % 4 else "Red", x, y + 2, z + dz, rot=90)
    for dz in (1, 7, 13, 19):
        place("2431", "White", x + 13, y + 2, z + dz, rot=90)
    for dz in range(0, 24, 4):
        place("2431", "Dark_Azure", x + 15, y + 2, z + dz, rot=90)
    # The narrow display stand supports each transverse floor plate during assembly.
    for dz in (4, 8, 12, 16):
        place("3001", "Black", x + 7, y + 2, z + dz, rot=90)
        for level in (5, 6):
            place("3020", "Black", x + 7, y + level, z + dz, rot=90)
    bx, by, bz = open_roadster(x + 5, y + 2, z + 4, paint)
    module("Pigeon body and folded wings")
    place("3001", "Dark_Bluish_Grey", bx, by, bz + 2)
    place("3020", "Light_Bluish_Grey", bx, by + 3, bz + 2)
    for dx in (0, 3):
        place("3710", "Sand_Blue", bx + dx, by + 4, bz, rot=90)
        place("3023b", "Dark_Bluish_Grey", bx + dx, by + 5, bz + 2, rot=90)
    place("3003", "Light_Bluish_Grey", bx + 1, by + 4, bz + 2)
    place("3022", "Pearl_Gold" if surveillance else "Sand_Green", bx + 1, by + 7, bz + 2)
    place("3003", "Sand_Green", bx + 1, by + 8, bz + 2)
    module("Head, beak and eyes")
    place("3020", "Light_Bluish_Grey", bx, by + 11, bz + 2)
    place("3023b", "Dark_Tan", bx + 1, by + 12, bz + 1, rot=90)
    place("3024", "Light_Bluish_Grey", bx + 2, by + 12, bz + 2)
    for dx in (0, 3):
        place("3024", "Light_Bluish_Grey", bx + dx, by + 12, bz + 2)
    place("3710", "Light_Bluish_Grey", bx, by + 12, bz + 3)
    place("3710", "Black" if surveillance else "Dark_Bluish_Grey", bx, by + 13, bz + 2)
    place("3710", "Light_Bluish_Grey", bx, by + 13, bz + 3)
    place("3022", "Light_Bluish_Grey", bx + 1, by + 14, bz + 2)
    module("Steering and dashboard")
    place("87087", "Black", bx + 1, by + 3, bz - 1, rot=180)
    place_ldu("98138", "Black", (20 * (bx + 1) + 10, -8 * (by + 3) - 14, 20 * bz + 8), (1, 0, 0, 0, 0, 1, 0, -1, 0))
    if surveillance:
        for dx in (0, 3):
            place("54200", "Trans_Light_Blue", bx + dx, by + 3, bz - 1)
        module("Head cameras and radar")
        for dx in (0, 3):
            place("4073", "Black", bx + dx, by + 14, bz + 2)
            place("4073", "Trans_Red", bx + dx, by + 15, bz + 2)
        place("3957b", "Black", bx + 1, by + 15, bz + 2)
        place("3062b", "Black", bx + 2, by + 15, bz + 3)
        place_ldu("4740", "Light_Bluish_Grey", (20 * (bx + 2) + 10, -8 * (by + 19), 20 * (bz + 3) + 10))
