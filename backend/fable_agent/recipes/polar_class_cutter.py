# include: waterline bow recipe
# start: polar_class_display(0, 0, 0, pennant="10", plinth=True, aircraft="Red")
# subjects: Polar Star, Polar Sea, Polar class, WAGB-10, WAGB-11
"""A checked 52-stud layout of the US Coast Guard Polar-class heavy icebreakers Polar Star
(WAGB-10) and Polar Sea (WAGB-11), built from reusable ship assemblies. For a matching brief start
with polar_class_display; select the hull number, aircraft and optional ice plinth. For requests
that change the ship's layout, adapt the individual assemblies.
"""


def polar_class_display(x, y, z, pennant="10", plinth=True, aircraft="Red"):
    """Complete Polar-class waterline cutter, bow toward −Z. Use pennant="10" for Polar Star or "11" for Polar Sea; plinth=True includes the ice field and blank plaque. aircraft=None leaves the helipad empty. Hull starts at (x,z), two plates above y with the plinth or at y without it. Base extends 3 studs outboard and 2 past each end."""
    if pennant not in ("10", "11"):
        raise ValueError("These Polar-class hull markings are 10 or 11.")
    if plinth:
        module("Ice field and display plaque")
        ice_surround(x-3, y, z-2, 16, 56, 10, plaque=True, plaque_side="left", broken_ice=True)
        # The narrow forefoot and tapered transom leave water beside the hull. Float
        # small sheets in those free cells, leaving clearance for the flared upper bow.
        for side in (x,x+8):
            place("35787", "White", side, y+2, z, rot=90 if side == x else 270)
        for side in (x,x+9):
            for station in (2,3,5,50,51):
                place("25269", "White" if station != 3 else "Light_Aqua", side, y+2, z+station,
                      rot=90*(station%4))
        y += 2
    module("Raked hull, pennant number and diagonal stripe")
    # Mirror the layout so the number reads left to right from either side.
    number = ("10111", "10101", "10101", "10101", "10111") if pennant == "10" else ("10001",)*5
    markings = {}
    for row, pixels in enumerate(number):
        for col, pixel in enumerate(pixels):
            if pixel == "1":
                markings[0, 18-col, 6-row] = "White"
                markings[9, 14+col, 6-row] = "White"
    working_hull(x, y, z, length=52, bow="sloped", stripe=("White","Blue"),
                 stripe_station=20, markings=markings)
    deck = y+11
    module("Forward bridge and radar mast")
    winged_bridge(x+1, deck, z+14, wings=False)
    radar_mast(x+4, deck+15, z+17, whip=False)
    module("Rescue launches, engine casing and paired derricks")
    paired_derrick_deck(x+1, deck, z+21)
    module("Flight deck and helicopter")
    stern_flight_deck(x+1, deck, z+41, aircraft=aircraft)
