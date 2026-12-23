"""Independent components for a light propeller aircraft. Choose what fits, design the cabin, fuselage, tail and livery yourself. All face -Z, centers between columns cx-1 and cx, return to module('Body')."""


def radial_motor(cx, y, z, rim=14, blade=0, tip=14, spinner=4):
    """Two-blade propeller, turntable, 6-stud round engine and mounting wall. Mount wall occupies x=cx-2..cx+1, z (one row), y..y+8. Seat it on exposed 4x1 studs at y and continue the nose behind it at z+1. Centerline at y+3. Leave z-6 to z-1 empty within 7 studs radius for the blades."""
    # Two rows of forward studs 5 plates (2 studs) apart carry the circular housing.
    module("Engine")
    place("30414", rim, cx - 2, y, z)
    for i in (3, 4):
        place("3710", rim, cx - 2, y + i, z)
    place("30414", rim, cx - 2, y + 5, z)

    def face(p, col, d, u=0, v=0, angle=0):
        a = math.radians(angle)
        c, s = math.cos(a), math.sin(a)
        return place_ldu(
            p,
            col,
            (cx * 20 + u, -8 * y - 24 + v, z * 20 - d),
            (c, 0, s, s, 0, -c, 0, 1, 0),
        )

    face("18897", 72, 24)
    for angle in range(0, 360, 90):
        face("79393", rim, 32, angle=angle)
    face("4032a", 0, 32)
    face("4032a", 179, 40)
    pitch = 63
    base = face("3680", 0, 48)
    wheel = face("3679", 0, 48, angle=pitch)
    connect(base, wheel, "Turntable pivot")

    def along(p, col, d, offset, turn=0):
        face(
            p,
            col,
            d,
            offset * math.cos(math.radians(pitch)),
            offset * math.sin(math.radians(pitch)),
            pitch + turn,
        )

    for side in (-1, 1):
        along("15573", blade, 56, side * 10, 90)
    face("3460", blade, 64, angle=pitch)
    for side in (-1, 1):
        along("3666", blade, 72, side * 60)
        along("2431", blade, 80, side * 60)
        along("3070b", tip, 80, side * 110)
    face("15573", 179, 80, angle=pitch)
    face("59900", spinner, 104, angle=pitch)
    module("Body")


def float_gear(cx, y, z, body=71, deck=179):
    """Two 4x30 floats with swept ends and diagonal braces. Set y=0 for ground, z at bow. Fuselage sits ON two 6x2 crossbars with free studs at y+19, x=cx-3..cx+2, rows z+8..9 and z+20..21. Span both with your bonded belly. Body and deck are float colors."""
    for x in (cx - 8, cx + 4):
        module("Float")
        for u in range(x, x + 4):
            place("42023", body, u, y, z, facing="front")
            place("42023", body, u, y, z + 24, facing="back")
        fill(rect(x, z + 6, x + 4, z + 24), y, body)
        for v in (2, 10, 18):
            place("3035", deck, x, y + 3, z + v, rot=90)
        for v in (0, 28):
            place("3020", deck, x, y + 3, z + v)
        place("3020", deck, x, y + 3, z + 26)
        for v, heading in [(0, "front"), (28, "back")]:
            for u in (0, 2):
                place("15068", deck, x + u, y + 4, z + v, facing=heading)
        for u in (0, 3):
            for v, p in [(2, "6636"), (10, "4162"), (18, "3069b"), (22, "6636")]:
                place(p, deck, x + u, y + 4, z + v, rot=90)
        for v in (2, 27):
            place("2412b", 72, x + 1, y + 4, z + v)
        place("2432", body, x + 1, y + 4, z + 3)
        for v, n in [(4, 4), (10, 10), (22, 5)]:
            fill(rect(x + 1, z + v, x + 3, z + v + n), y + 4, body, kind="tile")
        for v in (8, 20):
            place("3068b", deck, x + 2 if x > cx else x, y + 4, z + v)
    # 3 studs across, 10 plates up, 5 hole intervals along each paired liftarm.
    # Alternate the inner diagonals. A longer pin catches both sides of the top mount.
    module("Spreader")
    for v, side_brace in [(z + 8, 1), (z + 20, -1)]:
        place("2445", 72, cx - 6, y + 4, v)
        for side in (-1, 1):
            for h, offset in ((0, 5.5), (10, 2.5)):
                u = cx + side * offset
                place("6541", 72, u - 0.5, y + 5 + h, v)
                extra = side == side_brace and h == 10
                place_ldu(
                    "6558" if extra else "4459",
                    72,
                    (
                        u * 20,
                        -8 * (y + 5 + h) - 14,
                        (v + 1) * 20 - (10 if extra else 0),
                    ),
                    (0, 0, 1, 0, 1, 0, -1, 0, 0),
                )
            for dz in (25, 35):
                place_ldu(
                    "32063",
                    deck,
                    (cx * 20 + 80 * side, -8 * y - 94, v * 20 + dz),
                    (0.8, 0, -0.6 * side, -0.6 * side, 0, -0.8, 0, 1, 0),
                )
        inner = cx - side_brace * 0.5
        place("6541", 72, inner - 0.5, y + 5, v)
        place_ldu(
            "4459", 72, (inner * 20, -8 * y - 54, v * 20), (0, 0, 1, 0, 1, 0, -1, 0, 0)
        )
        for dz in (-15, -5):
            place_ldu(
                "32063",
                72,
                (cx * 20 + 20 * side_brace, -8 * y - 94, v * 20 + dz),
                (0.8, 0, 0.6 * side_brace, 0.6 * side_brace, 0, -0.8, 0, 1, 0),
            )
        place("3795", 72, cx - 3, y + 18, v)
    module("Body")


def high_wing(cx, y, z, span=64, paint=14, cap=4, band=15, braces=True, roundels=False):
    """Cambered wing, curved tips, lights, optional tiled roundels in cap and band colors. Span 48/56/64/72. Seat center on cabin roof studs at y. Covers rows z..z+7, height 3 plates plus fuel caps. With braces, keep body at most 6 wide and supply a 1x8 plate centered at cx, base y-22, row z+3, as a floor tie. Leave end studs exposed at y-21 for lower anchors. For a cantilever wing pass braces=False and omit tie."""
    module("High wing")
    assert span in (48, 56, 64, 72)
    h = span // 2
    # Eight stud chord, staggered skins and curved leading and trailing edges.
    x = cx - h + 6
    while x < cx + h - 6:
        n = min(16, cx + h - 6 - x)
        if n == 12:
            n = 8
        place(
            {4: "3035", 8: "41539", 16: "92438"}[n],
            paint,
            x,
            y,
            z,
            rot=90 if n == 4 else 0,
        )
        x += n
    for sign in (-1, 1):

        def edge(distance, width, sign=sign):
            return cx - h + distance if sign < 0 else cx + h - distance - width

        # Two lower plates bond the rounded tip to the cambered section.
        place("3035", cap, edge(2, 4), y, z, rot=90)
        place("3020", cap, edge(0, 2), y, z + 2, rot=90)
        for front in (True, False):
            a = (180 if sign < 0 else 90) if front else (270 if sign < 0 else 0)
            place("79491", cap, edge(0, 2), y, z + (0 if front else 6), rot=a)
            place("30357", cap, edge(0, 3), y + 1, z + (0 if front else 5), rot=a)
            place("27925", cap, edge(0, 2), y + 2, z + (0 if front else 6), rot=a - 90)
            place("25269", cap, edge(1, 1), y + 2, z + (1 if front else 6), rot=a - 90)
            place("3069b", cap, edge(2, 1), y + 2, z + (0 if front else 6), rot=90)
        place("3021", cap, edge(0, 3), y + 1, z + 3)
        place("3460", cap, edge(3, 1), y + 1, z, rot=90)
        place("4162", cap, edge(3, 1), y + 2, z, rot=90)
        place("87079", cap, edge(1, 2), y + 2, z + 2, rot=90)
        place("3070b", 36 if sign < 0 else 34, edge(0, 1), y + 2, z + 2)
        place("63864", cap, edge(0, 1), y + 2, z + 3, rot=90)
    for x in range(cx - h + 4, cx + h - 4, 8):
        place("3035", paint, x, y + 1, z + 2)
    for x in range(cx - h + 4, cx + h - 4, 2):
        tone = band if x in (cx - h + 4, cx + h - 6) else paint
        for offset, direction in ((0, "front"), (6, "back")):
            edge_color = 47 if offset == 0 and abs(x + 1 - cx) == 13 else tone
            place("15068", edge_color, x, y + 1, z + offset, facing=direction)
        # Flush inspection grilles above the lights and two small fuel caps.
        station = abs(x + 1 - cx)
        if roundels and station in (15, 17):
            if station == 15:
                start = cx - 18 if x < cx else cx + 14
                for dx, dz, angle in [(0, 0, 90), (2, 0, 0), (0, 2, 180), (2, 2, 270)]:
                    place("27925", band, start + dx, y + 2, z + 2 + dz, rot=angle)
                place("14769", cap, start + 1, y + 2, z + 3)
        elif station == 13:
            place("2412b", 72, x, y + 2, z + 2)
            place("2412b", 179, x, y + 2, z + 3)
            place("3068b", paint, x, y + 2, z + 4)
        elif station == 5:
            place("3069b", paint, x, y + 2, z + 2)
            place("15573", paint, x, y + 2, z + 3)
            place("98138", 179, x + 0.5, y + 3, z + 3)
            place("3068b", paint, x, y + 2, z + 4)
        else:
            place("87079", tone, x, y + 2, z + 2, rot=90)
    if braces:
        module("Lift struts")
        for side in (-1, 1):
            for distance, b in [(3.5, y - 21), (15.5, y - 3)]:
                u = cx + side * distance
                place("6541", paint, u - 0.5, b, z + 3)
                place_ldu(
                    "4459",
                    72,
                    (u * 20, -b * 8 - 14, (z + 4) * 20),
                    (0, 0, 1, 0, 1, 0, -1, 0, 0),
                )
            r = math.sqrt(120 * 120 + 72 * 72)
            c = 120 / r
            s = 72 / r
            place_ldu(
                "32278",
                179,
                (cx * 20 + 190 * side, -8 * y + 82, z * 20 + 90),
                (s, 0, c * side, c * side, 0, -s, 0, 1, 0),
            )
    module("Body")
