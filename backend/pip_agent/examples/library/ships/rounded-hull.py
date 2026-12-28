#: title: Ship hull with a tapered bow, rounded stern, portholes and tiled deck
#: source: Original BrickBuilder construction example
#: author: BrickBuilder
#: licence: MIT (repository LICENSE)
#: changes: Reduced the Arizona hull to an eight-stud beam for reuse on smaller boats.
# Fore is -Z. To lengthen the ship, repeat the middle bays and move the stern.
# Mirror the inverted slopes so the keel is narrower than the waterline.
for z in (6, 10, 14):
    place("3001", 4, 2, 0, z)
    place("3001", 4, 2, 0, z + 2)
    for dz in (0, 2):
        place("3660", 4, 0, 0, z + dz, 90)
        place("3660", 4, 6, 0, z + dz, 270)
# Carry the taper through the waterline. On longer hulls, stagger the ends of
# adjacent curves and bridge the seams to avoid repeated dips in side view.
# Sweep the underside up toward both ends. Shorter slopes flank the nose.
for x in (3, 4):
    place("42023", 4, x, 0, 0)
for x in (2, 5):
    place("13547", 4, x, 0, 2)
for x in range(1, 7):
    place("42023", 4, x, 0, 18, 180)
# Overlap the joints at z=6, 18 and 20 with lengthwise plates.
place("54383", 0, 0, 3, 0)
place("54384", 0, 5, 3, 0)
place("2445", 0, 3, 3, 0, 90)
place("3034", 0, 3, 3, 12, 90)
for x in (0, 5):
    for dx in range(3):
        place("60479", 0, x + dx, 3, 6, 90)
    place("3021", 0, x, 3, 18)
# Match the four-stud radius across waterline, hull, deck and coping.
for x, yaw in ((0, 180), (4, 270)):
    place("30565", 0, x, 3, 20, yaw)
    place("2577", 71, x, 4, 20, yaw)
    place("30565", 71, x, 7, 20, yaw)
    place("27507", 71, x, 8, 20, yaw)
for h in (4, 5, 6, 7):
    place("54383", 71, 0, h, 0)
    place("54384", 71, 5, h, 0)
place("2456", 71, 3, 4, 0, 90)
for x in (0, 7):
    for z in (6, 10, 14):
        place("3701", 71, x, 4, z, 90)
    place("3004", 71, x, 4, 18, 90)
for z in range(6, 20, 2):
    place("2456", 71, 1, 4, z)
for z in (6, 10, 14):
    place("3035", 19, 0, 7, z)
place("3034", 19, 0, 7, 18)
place("3795", 19, 3, 7, 0, 90)
# Lay planks fore and aft. Span the bow seam with the first row of tiles.
for x in range(2, 6):
    place("4162", 19, x, 8, 0, 90)
    place("6636", 19, x, 8, 8, 90)
    place("6636", 19, x, 8, 14, 90)
for x in (1, 6):
    place("63864", 19, x, 8, 3, 90)
    place("4162", 19, x, 8, 6, 90)
    place("6636", 19, x, 8, 14, 90)
for x in (0, 7):
    place("4162", 71, x, 8, 6, 90)
    place("6636", 71, x, 8, 14, 90)
