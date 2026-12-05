"""Build smooth waterline bows for display ships, cutters and icebreakers.
Choose the bow that fits the requested beam and available parts: compact_bow is 10 studs
wide, waterline_bow is 16. Also included are open working galleries, a lattice mast and an inclined crane.
Compare the reference broadside: locate the bow sheer, bridge, separate funnels, cranes and
flight deck along the hull length. Keep a low working deck and walkways around the houses.
Use open_gallery where the photo shows a row of openings. Run railings where decks are exposed.
For compact round portholes use 4070 headlight bricks with their hollow side studs facing out.
Use a narrow plate rim and glazed bridge wings. Fit only features present on the subject.
"""


def compact_bow(x, y, z, shell="Dark_Red", deck="Dark_Bluish_Grey"):
    # 10 studs wide for ships about 45–55 studs long. The rising stem faces -Z.
    for level in range(6):
        tip = z + 2 - level // 2
        place("50303", shell, x + 2, y + level, tip)
        place("41769", shell, x, y + level, tip + 5)
        place("41770", shell, x + 8, y + level, tip + 5)
        inside = rect(x + 2, tip + 7, x + 8, z + 14)
        shoulders = rect(x, tip + 9, x + 10, z + 14)
        fill(inside | shoulders, y + level, shell, kind="plate")
    # Leave the curved nose exposed. This deck crosses the joints between the side and center plates.
    fill(rect(x + 2, z + 4, x + 8, z + 10), y + 6, deck, kind="plate")
    fill(rect(x, z + 10, x + 10, z + 13), y + 6, deck, kind="plate")
    # Extend the next hull section from z+14. Bridge the exposed row at z+13, y+6.


def waterline_bow(x, y, z, hull_color="Dark_Red", deck_color="Dark_Bluish_Grey"):
    # At the origin, extend the midbody from z=17 and bridge the seam at y=7 on the exposed studs
    # at z=16. The deck top is y=8. Keep it low aft and raise the forecastle if needed.
    # Bow faces -Z. The fractional offset puts 64651's studs exactly on the grid.
    place("64651", hull_color, x, y, z + 0.45)
    # The center of the molding is recessed three plates below its gunwales.
    for start, end, inset in [(5, 6, 5), (6, 9, 4), (9, 13, 3)]:
        fill(rect(x + inset, z + start, x + 16 - inset, z + end), y + 4, hull_color)
    # Start the midbody here. Its studs rise to the level of the bow rim.
    fill(rect(x, z + 13, x + 16, z + 17), y, hull_color, kind="plate")
    fill(rect(x, z + 13, x + 16, z + 17), y + 1, hull_color, layers=2)
    # Overlapping deck plates tie the bow to the first midbody frame.
    for left in range(0, 16, 2):
        place("3795", deck_color, x + left, y + 7, z + 10, rot=90)
    # Bring the forward deck up to the same height and follow the curved rim.
    for start, end, inset in [(2, 3, 5), (3, 4, 4), (4, 5, 3), (5, 6, 2), (6, 10, 1)]:
        fill(rect(x + inset, z + start, x + 16 - inset, z + end), y + 7, deck_color, kind="plate")


def lattice_mast(x, y, z, color="Black"):
    # Set the 2x2 foot on deck studs. Keep the 30-plate open tower clear of the bridge.
    # Fit only if the subject has a tall open mast. For a small whip use 3957b on one stud.
    place("95347", color, x, y, z)
    place("3666", color, x - 2, y + 30, z)
    place("3023b", color, x, y + 30, z + 1)
    place("3957b", color, x, y + 31, z + 1)
    place("4073", "White", x - 2, y + 31, z)


def inclined_boom(x, y, z, color="Tan"):
    # Two studs across at the foot, six studs along the boom. Raise it 45 degrees toward +Z.
    cosine = math.sqrt(0.5)
    center_x = 20 * x + 20
    pivot_y = -8 * y - 24 + 10
    pivot_z = 20 * z + 10
    place_ldu("3937", color, (center_x, pivot_y - 10, pivot_z))

    # The hinge top's origin is 10 LDU above the common pin axis.
    rotation = (1, 0, 0, 0, cosine, -cosine, 0, cosine, cosine)
    top_origin = (center_x, pivot_y - 10 * cosine, pivot_z - 10 * cosine)
    hinge = place_ldu("3938", color, top_origin, rotation)

    # Seat the first two sockets of the 2x6 plate on the hinge's two studs.
    # Before tilting, its center is 18 LDU above the pin and 50 LDU aft.
    boom_origin = (center_x, pivot_y - (18 + 50) * cosine, pivot_z + (50 - 18) * cosine)
    boom_rotation = (0, 0, 1, cosine, cosine, 0, -cosine, cosine, 0)
    boom = place_ldu("3795", color, boom_origin, boom_rotation)
    connect(hinge, boom, "The first two sockets of the boom are seated on the tilted hinge top.")


def open_gallery(x, y, z, wall="Red", trim="Light_Bluish_Grey"):
    # One 1x12 side section running along Z above a studded hull. Three open bays,
    # pillars and a continuous rail. Keep the space behind it clear for the working deck.
    for offset in [0, 4, 8, 11]:
        place("3005", wall, x, y, z + offset)
    for offset in [0, 6]:
        place("3666", wall, x, y + 3, z + offset, rot=90)
    railing(x, y + 4, z, 12, style="lattice_low", color=trim, facing="left")
