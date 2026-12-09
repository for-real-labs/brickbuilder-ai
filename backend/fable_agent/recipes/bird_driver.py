# include: open cockpit recipe
# starter cues: red ferrari, supercar, sunglasses, surveillance
# subjects: pigeon driving, pigeon driver, driving pigeon
# start: bird_driver_scene(0, 0, 0, paint="Red", surveillance=True)
"""A pigeon at the wheel of an open sports car. A stud-mounted bird has tapered wings, a
projecting beak, iridescent throat, and space on its head for optional surveillance equipment.
Choose the paint and equipment to suit the brief. A red and white kerb frames the street.
"""


def bird_driver_scene(x, y, z, paint="Red", surveillance=False):
    """Build a 22x32 waterfront street, rolling roadster, driver and dashboard. Low Z is forward. Set surveillance=True for black glasses, wing-level controls, gold collar, CCTV lenses, antenna, dish and monitor lights."""
    module("Street and racing kerb")
    for dx in (0, 8):
        for dz in (0, 8, 16, 24):
            place("41539", "Dark_Bluish_Grey", x + dx, y, z + dz)
    for dx in (0, 4, 8, 12):
        for dz in (0, 6, 12, 18, 24):
            place("3032", "Dark_Bluish_Grey", x + dx, y + 1, z + dz, rot=90)
        place("3020", "Dark_Bluish_Grey", x + dx, y + 1, z + 30)
    # Cross the longitudinal seam away from the tyres.
    for dz in (0, 30):
        place("3020", "Light_Bluish_Grey", x + 6, y + 2, z + dz)
    for dz in range(0, 32, 2):
        place("3069b", "White" if dz % 4 else "Red", x, y + 2, z + dz, rot=90)
    for dz in (1, 7, 13, 19, 25):
        place("2431", "White", x + 13, y + 2, z + dz, rot=90)
    for dz in range(0, 32, 4):
        place("2431", "Dark_Azure", x + 15, y + 2, z + dz, rot=90)
    module("Monaco harbour and circuit flags")
    for dz in range(0, 32, 4):
        place("3032", "Dark_Bluish_Grey", x - 6, y, z + dz)
        place("3032", "Tan", x - 6, y + 1, z + dz)
    for dz in (1, 9, 17, 25):
        for dx in (-1, 1):
            place("3024", "Dark_Tan", x + dx, y + 2, z + dz)
        place("3623", "Tan", x - 1, y + 3, z + dz)
        for offset in (0, 4):
            place("3005", "Dark_Tan", x - 5, y + 2, z + dz + offset)
        place("3666", "White", x - 5, y + 5, z + dz, rot=90)
        place("3003", "Dark_Tan", x - 4, y + 2, z + dz)
        place("30367c", "Dark_Green", x - 4, y + 5, z + dz)
    # The red-over-white flag is visible in profile beside the kerb.
    for level in (2, 5, 8):
        place("3062b", "Light_Bluish_Grey", x - 2, y + level, z + 28)
    place("3623", "White", x - 4, y + 11, z + 28)
    place("3623", "White", x - 4, y + 12, z + 28)
    for level in (13, 14):
        place("3623", "Red", x - 4, y + level, z + 28)
    module("Chassis display mounts")
    # The narrow display stand supports each transverse floor plate during assembly.
    for dz in (4, 8, 12, 16, 20, 24):
        place("3001", "Black", x + 7, y + 2, z + dz, rot=90)
        for level in (5, 6):
            place("3020", "Black", x + 7, y + level, z + dz, rot=90)
    bx, by, bz = open_roadster(x + 5, y + 2, z + 4, paint)
    # Bridge the exposed chassis studs between the sill anchors to make a flush footwell.
    for dz in (2, 6):
        for dx in (0, 2, 4):
            place("3022", "Dark_Tan", bx + dx, by - 1, bz + dz)
    pigeon_at_wheel(bx, by, bz, surveillance)


def pigeon_at_wheel(x, y, z, surveillance):
    """Seat a forward-leaning rock pigeon in the six-stud well, breast towards low Z and tail towards high Z."""
    light, dark, blue = "Light_Bluish_Grey", "Dark_Bluish_Grey", "Sand_Blue"
    module("Low breast, belly and swept tail")
    for dx in (1, 3):
        place("3001", dark, x + dx, y, z + 3, rot=90)
        place("3020", light, x + dx, y + 3, z + 2, rot=90)
        place("3710", dark, x + dx, y + 3, z + 6, rot=90)
    for dx in (0, 2, 4):
        place("3020", blue, x + dx, y + 4, z + 3, rot=90)
    for dx in (1, 3):
        place("3020", dark, x + dx, y + 4, z + 7, rot=90)
    module("Barred wings, swept-in wheel grips and flight feathers")
    for dx in (0, 5):
        place("3710", blue, x + dx, y + 5, z, rot=90)
        place("3710", blue, x + dx, y + 5, z + 4, rot=90)
    for dx in (1, 3):
        place("3020", light, x + dx, y + 5, z + 2, rot=90)
        place("15068", blue, x + dx, y + 6, z + 4, facing="back")
    for edge, inner, tip in ((0, 1, "43722"), (5, 4, "43723")):
        # The broad shoulder curves above the sill. Two dark crossbars separate
        # the blue-grey coverts from the pointed flight feathers behind them.
        place("3710", light, x + edge, y + 6, z + 2, rot=90)
        place("3023b", blue, x + edge, y + 6, z + 6, rot=90)
        place("50950", light, x + edge, y + 7, z + 2, facing="back")
        for station, tone in ((5, dark), (6, light), (7, dark)):
            place("3024", tone, x + edge, y + 7, z + station)
        place(tip, blue, x + min(edge, inner), y + 8, z + 7)
        place("3023b", light, x + min(edge, inner), y + 6, z + 1)
        place("3023b", blue, x + min(edge, inner), y + 6, z)
        # Feathered wrists cantilever over the upper corners of the rim.
        place("3023b", blue, x + min(edge, inner), y + 7, z)
        if edge == 0:
            place("29120", light, x + 1, y + 8, z, rot=90)
        else:
            place("29119", light, x + 3, y + 8, z, rot=270)
        place("54200", dark, x + edge, y + 7, z + 1,
              facing="right" if edge == 0 else "left")
    module("Tapered tail fan")
    for dx, spar, wedge in ((1, 1, "43722"), (3, 4, "43723")):
        place("3710", dark, x + spar, y + 5, z + 7, rot=90)
        place(wedge, blue, x + dx, y + 6, z + 9)
    module("Rounded breast and iridescent neck")
    place("3020", light, x + 1, y + 6, z + 2)
    for dx in (1, 4):
        place("50950", light, x + dx, y + 7, z + 1, facing="front")
    place("3021", light, x + 2, y + 7, z + 1, rot=90)
    if surveillance:
        for dx in (2, 3):
            place("4073", "Pearl_Gold", x + dx, y + 8, z + 1)
    place("4032a", 85, x + 2, y + 8, z + 2)
    place("4032a", "Sand_Green", x + 2, y + 9, z + 2)
    module("Domed head, short beak and eyes")
    # Carry the lower jaw forward from the neck. Center the bill between studs
    # so its narrow tip sits just below the forward-facing lenses.
    place("3021", light, x + 2, y + 10, z + 1, rot=90)
    place("3021", light, x + 2, y + 11, z, rot=90)
    for level in (12, 13):
        place("3022", blue, x + 2, y + level, z + 1)
    for dx in (2, 3):
        place("87087", blue, x + dx, y + 14, z + 1)
        direction = -1 if dx == 2 else 1
        place("87087", light, x + dx, y + 14, z + 2, rot=90 if dx == 2 else 270)
        face = (1, 0, 0, 0, 0, -1, 0, 1, 0)
        place_ldu("98138", "Black" if surveillance else "Orange",
                  (20 * (x + dx) + 10, -8 * (y + 14) - 14, 20 * (z + 1) - 8), face)
        if surveillance:
            turn = (0, -direction, 0, direction, 0, 0, 0, 0, 1)
            for offset, tone in ((18, "Black"), (26, "Trans_Red")):
                place_ldu("4073", tone, (20 * (x + dx) + 10 + offset * direction,
                          -8 * (y + 14) - 14, 20 * (z + 2) + 10), turn)
    place("15573", light, x + 2, y + 12, z)
    place("3023b", dark, x + 2.5, y + 13, z - 1, rot=90)
    place("54200", dark, x + 2.5, y + 14, z - 1, facing="front")
    place("3023b", "Black" if surveillance else blue, x + 2, y + 17, z + 1)
    place("3023b", light, x + 2, y + 17, z + 2)
    place("30367c", blue, x + 2, y + 18, z + 1)
    module("Steering wheel and monitors")
    for dx in (0, 5):
        place("3005", "Dark_Tan", x + dx, y, z + 8)
        place("3040b", "Reddish_Brown", x + dx, y + 3, z + 8, facing="front")
    place("15573", "Black", x + 2, y + 3, z - 1)
    column = place("87087", "Black", x + 2.5, y + 4, z - 1, rot=180)
    wheel = place_ldu("16091", "Black", (20 * (x + 3), -8 * (y + 4) - 14, 20 * z + 8),
                      (1, 0, 0, 0, 0, 1, 0, -1, 0))
    require_joints(column, wheel)
    if surveillance:
        module("Low-profile surveillance dashboard")
        # Raked screens face the driver. Contrasting pixels suggest coastline,
        # a camera image and a red tracking fix without fake printed parts.
        for dx in (0, 4):
            place("3023b", "Black", x + dx, y + 3, z - 2)
        place("54200", "Dark_Blue", x, y + 4, z - 2, facing="back")
        place("54200", "Trans_Green", x + 1, y + 4, z - 2, facing="back")
        place("3070b", "Medium_Azure", x + 1, y + 3, z - 1)
        place("54200", "Dark_Tan", x + 2, y + 3, z - 2, facing="back")
        place("54200", "Sand_Blue", x + 3, y + 3, z - 2, facing="back")
        place("54200", "Trans_Red", x + 4, y + 4, z - 2, facing="back")
        place("54200", "Black", x + 5, y + 4, z - 2, facing="back")
        place("3070b", "Bright_Light_Yellow", x + 4, y + 3, z - 1)
        module("Head cameras and radar")
        place("3022", blue, x + 2, y + 5, z + 6)
        place("3062b", dark, x + 2, y + 6, z + 7)
        place("4073", dark, x + 2, y + 9, z + 7)
        place_ldu("4740", light, (20 * (x + 2) + 10, -8 * (y + 11), 20 * (z + 7) + 10))
        place("3957b", "Black", x + 3, y + 6, z + 6)
