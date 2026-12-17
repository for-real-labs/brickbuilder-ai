"""Build smooth waterline bows for display ships, cutters and icebreakers.
For a 10-stud-beam working ship, working_hull provides a studded deck at y+11. Match the foredeck
rake, bridge station, funnel spacing and aft working area to the ship in the reference.
Use bow="icebreaking" for a sloped icebreaking stem with raised coamings and anchor gear. For a high
forward bridge use winged_bridge. Its panoramic glazing sits three bricks above the weather deck,
with sheltered bridge wings, round side portholes and a tiled roof. Use glazed_wheelhouse for a low
single-story pilothouse.
Choose paired_derrick_deck for a ship with two midships cranes beside an engine casing; it includes
the boats and stacks at that station. Use separate deck_funnel, inclined_boom and working_deckhouse
assemblies for other arrangements. On a flight-deck ship, leave room aft for stern_flight_deck.
A display plaque is a small sloped panel on the side of the base. ice_surround(..., plaque=True)
seats a 2×8-stud label panel on the base. For a custom plinth reserve the same studded footprint for
deck_plaque. If stocked letters cannot fit the inscription, keep the plaque compact and tell the
customer which text needs a label.
"""


def compact_bow(x, y, z, shell="Red", deck="Dark_Bluish_Grey", height=9, icebreaking=False):
    """10×14-stud red raked forecastle, bow toward −Z. Choose height in plates to meet the main deck. Extend from z+14, bridging the exposed row at z+13, y+height. Includes tiled deck, flanking rails and winch."""
    if height < 2:
        raise ValueError("The bow needs at least two plate courses.")
    rake = 5 if icebreaking else 3
    for level in range(height):
        tip = z + rake - rake * level // (height-1)
        place("54383", shell, x + 2, y + level, tip)
        place("54384", shell, x + 5, y + level, tip)
        place("41769", shell, x, y + level, tip + 5)
        place("41770", shell, x + 8, y + level, tip + 5)
        inside = rect(x+2, tip+6, x+8, z+14)
        shoulders = rect(x, tip+9, x+10, z+14)
        fill(inside | shoulders, y+level, shell, kind="plate")

    if icebreaking:
        # Match the deck edge to the stem, then shape the coaming independently on its studs.
        top = y + height
        for off, shift, part_id in [(2, 0, "54383"), (5, 0, "54384"),
                                    (0, 5, "41769"), (8, 5, "41770")]:
            place(part_id, deck, x + off, top, z + shift)
        skin = rect(x+2, z+6, x+8, z+9) | rect(x, z+9, x+10, z+13)
        fill(skin, top, deck, kind="plate")
        place("15068", shell, x+4, top+1, z, facing="front")
        for off in (3, 6):
            place("50950", shell, x+off, top+1, z+3, facing="front")
            place("3062b", "Black", x+off, top+1, z+9)
        for off, station in [(1, 5), (8, 5), (0, 9), (9, 9)]:
            place("3633", shell, x+off, top+1, z+station, rot=90)
        capstan = rect(x+4, z+7, x+6, z+9)
        place("3941", deck, x+4, top+1, z+7)
        place("4032a", "Black", x+4, top+4, z+7)
        walk = rect(x+4,z+2,x+6,z+6) | rect(x+2,z+6,x+8,z+9) | rect(x+1,z+9,x+9,z+13)
        # Recess paired grates into the walking surface aft of the winch.
        grates = rect(x+3,z+10,x+4,z+12) | rect(x+6,z+10,x+7,z+12)
        for off in (3, 6):
            place("2412b", "Light_Bluish_Grey", x+off, top+1, z+10, rot=90)
        fill(walk-capstan-grates-{(x+3,z+9), (x+6,z+9)}, top+1, deck, kind="tile")
        return

    # The overlapping foredeck binds the port and starboard laminations.
    floor = rect(x+4, z+1, x+6, z+4) | rect(x+3, z+4, x+7, z+6)
    floor |= rect(x+2, z+6, x+8, z+10) | rect(x, z+10, x+10, z+13)
    fill(floor, y+height, deck, kind="plate")
    winch = rect(x+4, z+6, x+6, z+8)
    rails = rect(x+2, z+6, x+3, z+10) | rect(x+7, z+6, x+8, z+10)
    fill(floor-winch-rails, y+height+1, deck, kind="tile")
    place("4032a", "Black", x+4, y+height+1, z+6)
    place("3941", deck, x+4, y+height+2, z+6)
    place("4032a", "Black", x+4, y+height+5, z+6)
    for edge in [x+2, x+7]:
        railing(edge, y+height+1, z+6, 4, style="lattice_low", color=shell, facing="left")


def waterline_bow(x, y, z, hull_color="Dark_Red", deck_color="Dark_Bluish_Grey"):
    """16×17-stud molded bow facing −Z, deck top y+8. Extend midbody at z+17 and bridge seam at y+7."""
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
    """2×2 stud foot, open 30-plate tower and wide radar yard. Use only when height suits the brief."""
    # Set the 2x2 foot on deck studs. Keep the 30-plate open tower clear of the bridge.
    # Fit only if the subject has a tall open mast. For a small whip use 3957b on one stud.
    place("95347", color, x, y, z)
    place("3666", color, x - 2, y + 30, z)
    place("3023b", color, x, y + 30, z + 1)
    place("3957b", color, x, y + 31, z + 1)
    place("4073", "White", x - 2, y + 31, z)


def inclined_boom(x, y, z, color="Tan"):
    """A slender, tan 2×6 boom physically hinged at 45°, rising toward +Z. Plant the 2×1 foot on a studded pedestal. Leave 5 studs of clear space aft."""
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
    # Round pulley cap on the outermost stud, rotated in the boom's frame.
    pulley_origin = (boom_origin[0]-10, boom_origin[1]-58*cosine, boom_origin[2]+42*cosine)
    pulley = place_ldu("98138", "Dark_Bluish_Grey", pulley_origin, boom_rotation)
    connect(boom, pulley, "The round pulley cap sits on the last stud of the boom.")


def open_gallery(x, y, z, wall="Red", trim="Light_Bluish_Grey"):
    """One 1×12 hull side, along Z. Three actual open bays with a supported grey railing. Base needs studs. Rail base at y+4."""
    # One 1x12 side section running along Z above a studded hull. Three open bays,
    # pillars and a continuous rail. Keep the space behind it clear for the working deck.
    for offset in [0, 4, 8, 11]:
        place("3005", wall, x, y, z + offset)
    for offset in [0, 6]:
        place("3666", wall, x, y + 3, z + offset, rot=90)
    railing(x, y + 4, z, 12, style="lattice_low", color=trim, facing="left")


def porthole_wall(x, y, z, length, side, wall="White", glass="Dark_Bluish_Grey"):
    """A 1-stud-thick, 3-plate-tall wall along Z with round sideways portholes every three studs. side=-1 points left, +1 right. Leave the outer face clear."""
    if length < 1 or side not in (-1, 1):
        raise ValueError("Use a positive wall length and side -1 or +1.")
    ports = set(range(1, length, 3))
    cells = {(x, z + k) for k in range(length) if k not in ports}
    fill(cells, y, wall)
    turn = (0, 0, -side, 0, 1, 0, side, 0, 0)
    tile_turn = (0, -side, 0, side, 0, 0, 0, 0, 1)
    for k in sorted(ports):
        cx, cy, cz = 20*x + 10, -8*y - 24, 20*(z+k) + 10
        host = place_ldu("87087", wall, (cx, cy, cz), turn)
        disk = place_ldu("98138", glass, (cx + 18*side, cy + 10, cz), tile_turn)
        require_joints(host, disk)


def glazed_wheelhouse(x, y, z, width=8, depth=6, wall="White", glass="Black"):
    """Wheelhouse at least 6×4 studs. Round side portholes below recessed panoramic windows, overhanging roof and tiled perimeter. Mount mast at y+9 on interior studs."""
    if width < 6 or depth < 4:
        raise ValueError("The wheelhouse needs at least six studs of width and four of depth.")
    porthole_wall(x, y, z, depth, -1, wall)
    porthole_wall(x + width - 1, y, z, depth, 1, wall)
    fill(rect(x+1, z, x+width-1, z+depth), y, wall)
    footprint = rect(x, z, x+width, z+depth)
    fill(footprint, y+3, wall, kind="plate")
    corners = {(x, z), (x+width-1, z), (x, z+depth-1), (x+width-1, z+depth-1)}
    fill(corners, y+4, wall)
    fill(footprint-corners, y+4, glass)
    roof = rect(x-1, z-1, x+width+1, z+depth+1)
    fill(roof, y+7, wall, kind="plate")
    fill(roof-footprint, y+8, wall, kind="tile")
    fill(footprint, y+8, wall, kind="plate")


def winged_bridge(x, y, z, width=8, depth=6, wall="White", glass="Black", wings=True):
    """Tall forward pilothouse; wings=False gives an enclosed bridge with exposed wraparound glazing. With wings the roof overhangs by one stud; an enclosed bridge stays within width×depth. Mount a mast on the central 2×depth roof strip at y+15."""
    if width < 6 or depth < 6 or width % 2:
        raise ValueError("Choose an even bridge width of at least six studs and depth of at least six.")
    walls = ring(x, z, x+width, z+depth)
    ends = rect(x+1,z,x+width-1,z+1) | rect(x+1,z+depth-1,x+width-1,z+depth)
    fill(walls, y, wall)
    fill(ends, y+3, wall)
    for side, col in [(-1, x), (1, x+width-1)]:
        porthole_wall(col, y+3, z, depth, side, wall)
    fill(walls, y+6, wall)
    floor = rect(x-1,z,x+width+1,z+depth) if wings else rect(x,z,x+width,z+depth)
    fill(floor, y+9, wall, kind="plate")
    corners = {(col, row) for col in (x, x+width-1) for row in (z, z+depth-1)}
    fill(corners, y+10, wall)
    fill(walls-corners, y+10, glass)
    if wings:
        for col in (x-1, x+width):
            place("3633", wall, col, y+10, z+1, rot=90)
    roof = rect(x-1,z-1,x+width+1,z+depth+1) if wings else floor
    fill(roof, y+13, wall, kind="plate")
    mid = x + width//2
    seat = rect(mid-1,z,mid+1,z+depth)
    fill(roof-seat, y+14, wall, kind="tile")
    fill(seat, y+14, wall, kind="plate")


def deck_plaque(x, y, z, color="Black", facing="right"):
    """Compact outboard-facing sign for a requested inscription, 2×8 studs along Z. Place on exposed plinth studs. Supplies a smooth label face."""
    if facing not in ("left", "right"):
        raise ValueError("The plaque can face left or right.")
    place("3034", "Light_Bluish_Grey", x, y, z, rot=90)
    for station in (z, z+4):
        place("3037", color, x, y+1, station, facing=facing)
    place("4162", color, x + (1 if facing == "left" else 0), y+4, z, rot=90)


def deck_funnel(x, y, z, color="Tan", smooth_base=False):
    """A vented, tapered 4×4 ship funnel, 13 plates high. Center it on a clear studded machinery roof; use separate stations for twin stacks."""
    place("87081" if smooth_base else "6222", color, x, y, z)
    place("3943b", color, x, y+3, z)
    place("3941", "Black", x+1, y+9, z+1)
    place("4032a", "Black", x+1, y+12, z+1)


def ice_surround(x, y, z, width, length, beam, plaque=False, plaque_side="right", broken_ice=False):
    """Low rectangular sea-ice plinth. Set width to beam+6 or more; center the hull over the studded channel at y+2. Smooth ice floes on dark water flank both sides. plaque=True fits one compact sloped label panel into the outer edge."""
    if beam < 1 or width < beam+4 or length < 3:
        raise ValueError("Leave at least two studs of ice on each side of a positive-width channel.")
    if broken_ice and length < 4:
        raise ValueError("Two separate end floes need at least four studs of length.")
    if plaque and length < 8:
        raise ValueError("The display plaque needs eight studs of length.")
    if plaque_side not in ("left", "right"):
        raise ValueError("The plaque side must be left or right.")
    sign_x = x if plaque_side == "left" else x+width-2
    sign_z = z+(length-8)//2
    sign = rect(sign_x, sign_z, sign_x+2, sign_z+8) if plaque else set()
    fill(rect(x, z, x+width, z+length), y, "Dark_Blue", kind="plate", layers=2)
    margin = (width-beam)//2
    for right in [False, True]:
        edge = x+width-margin if right else x
        strip = rect(edge, z, edge+margin, z+length)
        ice = set()
        corners = set()
        for step in range(0, length, 7):
            start = z+step + ((1 if right else 0) if step else 0)
            end = min(start+4+(step//7 + (1 if right else 0))%3, z+length)
            footprint = rect(edge, start, edge+margin, end)
            if end-start >= 3 and margin >= 2:
                cut_x = edge if right else edge+margin-2
                cut = rect(cut_x, end-2, cut_x+2, end)
                if not (cut & sign):
                    corners |= cut
                    place("35787", "White", cut_x, y+2, end-2, rot=180 if right else 0)
                    footprint -= cut
            if end-start >= 4:
                # Four small irregular floe edges expose dark water between real rounded tiles.
                patch_x = edge+margin-2 if right else edge
                patch = rect(patch_x, start, patch_x+2, start+2)
                for dx, dz, tile, rotation in [(0,0,"24246",90), (1,0,"25269",180),
                                               (0,1,"25269",0), (1,1,"24246",270)]:
                    tint = "Light_Aqua" if (dx+dz+step)%5 == 0 else "White"
                    if (patch_x+dx,start+dz) not in sign:
                        place(tile, tint, patch_x+dx, y+2, start+dz, rot=rotation)
                footprint -= patch
                corners |= patch
            ice |= footprint
        fill(ice-sign, y+2, "White", kind="tile")
        gaps = strip-ice-corners-sign
        if broken_ice:
            # Small fragments interrupt the dark water between the larger sheets.
            for row in range(z+1, z+length-1):
                col = edge + (row-z+(1 if right else 0)) % margin
                if (col,row) in gaps:
                    tint = "Light_Aqua" if (row-z)%3 == 0 else "White"
                    place("25269", tint, col, y+2, row, rot=90*((row-z)%4))
                    gaps.remove((col,row))
        fill(gaps, y+2, "Dark_Blue" if broken_ice else "Medium_Blue", kind="tile")
    if broken_ice:
        # The hull starts two studs behind this edge and ends two studs before the other edge.
        # Break each end cap into white floes over exposed water, including the central channel.
        for edge_z in (z, z+length-2):
            for i in range(0, beam-1, 2):
                col = x+margin+i
                if i % 4:
                    place("35787", "White", col, y+2, edge_z, rot=90 if edge_z == z else 270)
                else:
                    for dx, dz, turn in ((0,0,90), (1,0,180), (1,1,270), (0,1,0)):
                        place("25269", "Light_Aqua" if i == 0 and dx == dz == 0 else "White",
                              col+dx, y+2, edge_z+dz, rot=turn)
    if plaque:
        deck_plaque(sign_x, y+2, sign_z, facing=plaque_side)


def working_deckhouse(x, y, z, width=6, length=14, wall="White", deck="Dark_Bluish_Grey"):
    """Low machinery house or hangar with two rows of sideways portholes, a ribbed end door and roof grilles. Needs width≥6, length≥6; mount funnels and cranes on the center roof studs at y+8."""
    if width < 6 or length < 6:
        raise ValueError("The working deckhouse needs a footprint of at least 6×6 studs.")
    shell = ring(x, z, x+width, z+length)
    door = rect(x+2, z+length-1, x+4, z+length)
    # The end of the machinery space admits air on each side, below the portholes.
    intakes = set()
    for edge in (x, x+width-1):
        for dz in (length-5, length-3):
            vehicle_fitting(edge, y, z+dz, "wall_louver", wall, facing="left" if edge == x else "right")
            intakes |= rect(edge, z+dz, edge+1, z+dz+2)
    fill(shell-door-intakes, y, wall)
    place("2877", deck, x+2, y, z+length-1, rot=180)
    porthole_wall(x, y+3, z, length, -1, wall)
    porthole_wall(x+width-1, y+3, z, length, 1, wall)
    ends = rect(x+1, z, x+width-1, z+1) | rect(x+1, z+length-1, x+width-1, z+length)
    fill(ends, y+3, wall)
    roof = rect(x, z, x+width, z+length)
    fill(roof, y+6, wall, kind="plate")
    center = rect(x+1, z+1, x+width-1, z+length-1)
    fill(center, y+7, deck, kind="plate")
    vents = set()
    for dz in range(1, length-1, 4):
        for edge in [x, x+width-1]:
            place("2412b", deck, edge, y+7, z+dz, rot=90)
            vents |= rect(edge, z+dz, edge+1, z+dz+2)
    fill(roof-center-vents, y+7, deck, kind="tile")


def rescue_launch(x, y, z, color="Orange"):
    """A 2×6 rescue boat along Z, with curved orange ends, recessed cockpit and white keel. Place on studs beside the machinery house."""
    place("3795", "White", x, y, z, rot=90)
    place("15068", color, x, y+1, z, facing="front")
    place("15068", color, x, y+1, z+4, facing="back")
    for edge in [x, x+1]:
        place("3069b", "Light_Bluish_Grey", edge, y+1, z+2, rot=90)


def paired_derrick_deck(x, y, z, wall="White", deck="Dark_Bluish_Grey", machinery="Tan"):
    """8×19 studs, forward end at −Z. A workboat engine house with paired midships derricks, two orange enclosed launches, low forward exhaust, larger aft funnel and raised grille banks. Place on a clear deck behind the bridge; next clear deck begins at z+19."""
    for side in (x, x+6):
        place("3795", "White", side, y, z, rot=90)
        place("15068", "Orange", side, y+1, z, facing="front")
        place("15068", "Orange", side, y+1, z+4, facing="back")
        place("3022", "Orange", side, y+1, z+2)
        place("3068b", "Orange", side, y+2, z+2)
        fill(rect(side,z+6,side+2,z+8), y, machinery, layers=3)
        inclined_boom(side, y+9, z+7, machinery)
    # A narrow auxiliary stack leaves a visible walkway beside each boat.
    place("3941", machinery, x+3, y, z+2)
    place("3941", machinery, x+3, y+3, z+2)
    place("3941", machinery, x+3, y+6, z+2)
    place("3941", "Black", x+3, y+9, z+2)
    place("3941", "Black", x+3, y+12, z+2)
    place("14769", "Black", x+3, y+15, z+2)
    working_deckhouse(x+1, y, z+8, 6, 11, wall, deck)
    roof = y+8
    for side in (x+2, x+4):
        vehicle_fitting(side, roof, z+9, "slatted_skylight", deck)
        vehicle_fitting(side, roof, z+16, "slatted_skylight", deck)
    # Size the service walkway around the principal stack, to leave the skylights exposed.
    fill(rect(x+2,z+11,x+6,z+12), roof, deck, kind="tile")
    deck_funnel(x+2, roof, z+12, machinery, smooth_base=True)
    place("14769", "Black", x+3, roof+13, z+13)


def stern_flight_deck(x, y, z, aircraft="Red", deck="Dark_Bluish_Grey"):
    """8×10 marked flight deck, bow at −Z. Parked 2×6 helicopter has a glazed nose, tail fin, skids and crossed blades. Allow one extra stud aft for the tail. Place on bare stern deck studs; aircraft=None leaves the H clear."""
    pad = rect(x,z,x+8,z+10)
    fill(pad, y, deck, kind="plate")
    marking = rect(x+1,z+1,x+2,z+6) | rect(x+6,z+1,x+7,z+6) | rect(x+2,z+3,x+6,z+4)
    seats = rect(x+3,z+5,x+5,z+9) if aircraft else set()
    fill(marking, y+1, "White", kind="tile")
    fill(pad-marking-seats, y+1, deck, kind="tile")
    if aircraft:
        for edge in (x+3,x+4):
            place("3710", "Black", edge, y+1, z+5, rot=90)
        place("3020", aircraft, x+3, y+2, z+5, rot=90)
        place("15068", "Black", x+3, y+3, z+5, facing="front")
        place("3022", aircraft, x+3, y+3, z+7)
        place("3023b", aircraft, x+3, y+4, z+7)
        place("3623", aircraft, x+4, y+4, z+8, rot=90)
        place("54200", aircraft, x+4, y+5, z+10, facing="back")
        place("4073", "Black", x+3, y+5, z+7)
        # Crossing the hub leaves both blades attached over the fuselage.
        place("3666", "Black", x+1, y+6, z+7)
        place("3666", "Black", x+3, y+7, z+4, rot=90)


def radar_mast(x, y, z, color="Black", whip=True):
    """A compact raked radar mast with a 2×4 foot along Z, signal lights, crossarm and radar antenna. Leave a clear 6×4 envelope above the bridge."""
    fill(rect(x, z, x+2, z+4), y, color, kind="plate")
    place("3039", color, x, y+1, z, facing="front")
    place("3003", color, x, y+1, z+2)
    place("3020", color, x-1, y+4, z+2)
    place("4073", "Trans_Red", x-1, y+5, z+2)
    place("4073", "Trans_Green", x+2, y+5, z+2)
    if whip:
        place("3039", color, x, y+5, z+2, facing="front")
        place("3666", color, x-2, y+8, z+3)
        place("4073", "White", x, y+9, z+3)
        place("3957b", color, x+1, y+9, z+3)
    else:
        place("3003", color, x, y+5, z+2)
        place("3039", color, x, y+8, z+2, facing="front")
        place("3710", color, x-1, y+11, z+3)
        place("3023b", color, x, y+12, z+3)
        place("98138", "Trans_Clear", x+1, y+13, z+3)


def sloped_forecastle(x, y, z, shell, deck):
    """10×14 blunt icebreaking bow with solid inverted slopes, a raised stem, twin bitts and a winch. Joins the working hull at station 14."""
    # Two inverted slopes rake the stem. Successive left/right wedge bricks fair the
    # shoulders in plan, moving the lower courses aft. The exposed margins act as coamings.
    for col in (x+4,x+5):
        place("2449", shell, col, y+1, z+1, facing="front")
    for course in range(3):
        start = 4-course
        core = rect(x+4,z+3,x+6,z+start)
        supported = set()
        for index, edge in enumerate((2, 1, 0)):
            station = z+start+3*index
            opposite = 8-edge
            place("6564", shell, x+edge, y+1+3*course, station)
            place("6565", shell, x+opposite, y+1+3*course, station)
            core |= rect(x+edge+2, station, x+opposite, station+3)
            supported |= rect(x+edge+1, station, x+opposite+1, station+3)
        core |= rect(x, z+start+9, x+10, z+14)
        # The two molded stem parts already occupy the central cells of station two.
        core -= rect(x+4,z+1,x+6,z+3)
        fill(core, y+1+3*course, shell)
        if course == 0:
            floor = core | supported | rect(x+4,z+2,x+6,z+3)
            fill(floor-rect(x,z+13,x+10,z+14), y, "Black", kind="plate")
            place("4477", "Black", x, y, z+13)
    weather = rect(x+4,z+1,x+6,z+2) | rect(x+3,z+2,x+7,z+5) | rect(x+2,z+5,x+8,z+8)
    weather |= rect(x+1,z+8,x+9,z+11) | rect(x,z+11,x+10,z+13)
    fill(weather, y+10, deck, kind="plate")
    seats = rect(x+4,z+2,x+6,z+5) | rect(x+4,z+7,x+6,z+9)
    for edge in (x+1, x+8):
        seats |= rect(edge,z+8,edge+1,z+12)
        place("3633", shell, edge, y+11, z+8, rot=90)
    for edge in (x+3, x+6):
        seats |= rect(edge,z+3,edge+1,z+6)
        place("50950", shell, edge, y+11, z+3, facing="front")
        seats |= rect(edge,z+9,edge+1,z+10)
        place("3062b", "Black", edge, y+11, z+9)
        place("98138", "Light_Bluish_Grey", edge, y+14, z+9)
    for edge in (x+3, x+6):
        seats |= rect(edge,z+10,edge+1,z+12)
        place("2412b", "Light_Bluish_Grey", edge, y+11, z+10, rot=90)
    place("15068", shell, x+4, y+11, z+2, facing="front")
    place("3069b", shell, x+4, y+11, z+4)
    place("3941", deck, x+4, y+11, z+7)
    place("14769", "Black", x+4, y+14, z+7)
    fill(weather-seats, y+11, deck, kind="tile")


def working_hull(x, y, z, length=50, shell="Red", deck="Dark_Bluish_Grey", stripe=None, markings=None, bow="fine", stripe_station=14):
    """Complete 10-stud-beam waterline workboat hull, 38–64 studs long, bow toward −Z. Choose bow="sloped" for a blunt molded icebreaking stem with deck winch, "icebreaking" for a deeper rake and fitted forecastle, "fine" for the standard profile. Includes open aft ports and continuous outer railings. Mount houses on x+1..x+8, z+15..length−4, deck top y+11. Optional stripe=(wide,narrow) starts at stripe_station along both sides. markings maps (side x=0 or 9, station z, course 0..8) to an inlaid color; mirror lettering on opposite sides."""
    if not 38 <= length <= 64:
        raise ValueError("Choose a hull length from 38 to 64 studs, or build a custom hull.")
    if bow not in ("icebreaking", "sloped", "fine"):
        raise ValueError("Choose an icebreaking, sloped or fine bow.")
    if bow == "sloped":
        sloped_forecastle(x, y, z, shell, deck)
    else:
        compact_bow(x, y+1, z, shell, deck, icebreaking=bow == "icebreaking")
    # A narrow waterline forward, a wide midbody and two tapered steps at the transom.
    stern = length-4
    aft = rect(0,14,10,stern) | rect(1,stern,9,length-2) | rect(2,length-2,8,length)
    bottom = rect(4,3,6,9) | rect(2,9,8,14) | rect(1,11,9,15) | aft
    if bow in ("icebreaking", "sloped"):
        bottom = (rect(4,6,6,12) | rect(2,12,8,14) | rect(1,13,9,14)) if bow == "icebreaking" else set()
        # Full-width transverse plates couple the thin hull walls across the hollow midbody.
        for station in range(14, stern-1, 2):
            place("3832", "Black", x, y, z+station)
        if stern % 2:
            place("4477", "Black", x, y, z+stern-1)
        place("3034", "Black", x+1, y, z+stern)
        place("3795", "Black", x+2, y, z+stern+2)
    fill({(x+i,z+j) for i,j in bottom}, y, "Black", kind="plate")
    walls = {(i,j) for i,j in aft if (i-1,j) not in aft or (i+1,j) not in aft
             or (i,j-1) not in aft or (i,j+1) not in aft}
    frames = {(i,j) for i,j in aft-walls if i == 4 or j in range(16,length,6)}
    fill({(x+i,z+j) for i,j in frames}, y+1, shell, layers=3)
    courses = []
    for h in range(9):
        colors = {}
        for i,j in sorted(walls):
            # Three-stud open bays cut through the outer hull with a sill, uprights and lintel.
            if i in (0,9) and 27 <= j < stern-1 and (j-27)%6 < 3 and 4 <= h <= 6:
                continue
            color = shell
            if stripe and i in (0,9):
                offset = j-(stripe_station+h//3)
                if 0 <= offset < 3:
                    color = stripe[0]
                elif offset == 3:
                    color = stripe[1]
            if markings and i in (0,9):
                color = markings.get((i,j,h), color)
            if color not in colors:
                colors[color] = set()
            colors[color].add((x+i,z+j))
        courses.append(colors)
    # Use bricks through a uniform three-plate run. Use plates only where a stripe or a port interrupts it.
    for start in [0, 3, 6]:
        group = courses[start:start+3]
        for color in group[0]:
            common = group[0][color] & group[1].get(color, set()) & group[2].get(color, set())
            fill(common, y+1+start, color)
            for course in group:
                if color in course:
                    course[color] -= common
        for level in range(3):
            for color in group[level]:
                fill(group[level][color], y+1+start+level, color, kind="plate")
    # Cross the back lip of the bow with the main deck. Leave interior studs for the builder.
    top = aft | rect(0,13,10,14)
    if bow in ("icebreaking", "sloped"):
        # A single deck plate crosses both narrowing joints above the transom.
        place("3031", deck, x+3, y+10, z+stern-1)
        top -= rect(3,stern-1,7,stern+3)
    fill({(x+i,z+j) for i,j in top}, y+10, deck, kind="plate")
    run = 4*((stern-15)//4)
    for edge in [x,x+9]:
        railing(edge, y+11, z+15, run, style="lattice_low", color="Light_Bluish_Grey", facing="left")
