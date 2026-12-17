"""Build a rolling sports car with an open cockpit for a prominent brick-built driver.
Use this component for a character driving a roadster or supercar. The hood, side rails and
tail have separate footprints so they do not intersect the driver or the dashboard.
"""


def open_roadster(x, y, z, color="Red"):
    """Build a roadster facing low Z on a 6x24 chassis. Returns the front left of the 6x10 driver well. The steering station goes one stud in front of the well at deck+4. Tyres stand at y."""
    module("Rolling chassis")
    chassis(x, y, z, style="sports", length=24)
    deck = y + 7
    module("Splitter, bonnet and headlamps")
    for station in (0, 2, 4, 6, 8, 20, 22):
        if station in (2, 20):
            place("3795", "Black", x, deck, z + station)
        else:
            place("3034", "Black", x - 1, deck, z + station)
    for side in (-1, 5):
        for station in (0, 2, 4, 6, 8):
            place("3022", color, x + side, deck + 1, z + station)
        place("15068", "Trans_Clear", x + side, deck + 2, z, facing="front")
        place("15068", color, x + side, deck + 2, z + 2, facing="front")
        for station in (4, 6, 8):
            place("3022", color, x + side, deck + 2, z + station)
            place("3068b", color, x + side, deck + 3, z + station)
    for station in (0, 2, 4, 6):
        place("3020", color, x + 1, deck + 1, z + station)
        for dx in (1, 3):
            if station == 0:
                place("15068", color, x + dx, deck + 2, z, facing="front")
            elif station == 6:
                place("15068", "Trans_Clear", x + dx, deck + 2, z + station, facing="front")
            else:
                if station == 4 and dx == 3:
                    place("3022", color, x + dx, deck + 2, z + station)
                    place("3070b", "Yellow", x + dx, deck + 3, z + station)
                else:
                    place("3068b", color, x + dx, deck + 2, z + station)
    module("Cockpit sill, dashboard and leather trim")
    place("3001", "Black", x + 1, deck + 1, z + 8)
    for side in (-1, 6):
        for station in (10, 14, 18):
            # The buried half of each transverse plate anchors the sill outside the footwell.
            place("3020", color, x + (side if side < 0 else 3), deck, z + station)
        place("3008", color, x + side, deck + 1, z + 10, rot=90)
        place("3004", color, x + side, deck + 1, z + 18, rot=90)
        for station in (10, 14):
            place("2431", color, x + side, deck + 4, z + station, rot=90)
        place("3069b", "Dark_Tan", x + side, deck + 4, z + 18, rot=90)
    module("Vented engine cover and tail lamps")
    for dx in (-1, 1, 3, 5):
        place("3001", color, x + dx, deck + 1, z + 20, rot=90)
        if dx in (-1, 5):
            place("15068", color, x + dx, deck + 4, z + 20, facing="back")
        place("2412b", "Black", x + dx, deck + 4, z + 22)
        place("3069b", "Trans_Red", x + dx, deck + 4, z + 23)
    return x, deck + 1, z + 10
