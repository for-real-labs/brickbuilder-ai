"""Build a rolling sports car with an open cockpit for a prominent brick-built driver.
Use this component for a character driving a roadster or supercar. The hood, side rails and
tail have separate footprints so they do not intersect the driver or the dashboard.
"""


def open_roadster(x, y, z, color="Red"):
    """Build a 6x16 open sports car facing low Z. (x,y,z) is the floor's front left corner at tyre ground height. Returns (seat_x, seat_y, seat_z), the minimum corner of a clear 4x5 stud pad for the driver's body. Dashboard top is one brick above the pad, directly in front. Keep scenery clear of the tyres outside the six-stud body."""
    module("Rolling chassis")
    chassis(x, y, z, style="sports", length=16)
    deck = y + 7
    module("Nose, hood and headlamps")
    for side in (0, 4):
        place("3022", color, x + side, deck, z)
        place("3069b", "Trans_Clear", x + side, deck + 1, z)
    place("3020", color, x + 1, deck, z + 2, rot=90)
    place("3031", color, x + 1, deck + 1, z + 2)
    for side in (1, 3):
        place("15068", color, x + side, deck + 2, z + 2, facing="front")
    module("Cockpit and dashboard")
    for side in (0, 5):
        place("3009", color, x + side, deck, z + 6, rot=90)
    place("3010", "Black", x + 1, deck, z + 6)
    module("Rear deck and tail lamps")
    for side in (0, 2, 4):
        place("3001", color, x + side, deck, z + 12, rot=90)
        place("3069b", "Trans_Red", x + side, deck + 3, z + 15)
    for side in (0, 2, 4):
        place("2412b", "Black", x + side, deck + 3, z + 13)
    return x + 1, deck, z + 7
