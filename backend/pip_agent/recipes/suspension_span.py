"""Twin hanging main cables, vertical suspenders and crown pins for a large suspension bridge.
For a suspended roadway, including cable bridges with two towers. Skip diagonal cable-stayed,
arch, beam, drawbridge and truss-only structures."""


def mainlines(surface, tower=70, color=4):
    """Build the deck and towers first. Use tower 56, 70 or 84 studs from center. D=surface is the top of the deck in plates. Deck runs along Z, x=-6..5, from z=-(tower+46) to +(tower+46) inclusive. Leave outer two columns on each side bare at z multiples of 7 through ±(tower+42), except towers. At z=±tower expose studs x=-5 and 4 at D+54, keep x<=-6 and x>=5 clear above D+46. Call mainlines(D,tower,color) once last. Color is the cable and hardware color (4 red, 0 black)."""

    def link(x, ay, az, by, bz, length):
        # Two angle connectors pivot on the transverse pins. Seat a common axle between them.
        axles = {
            2: "32062",
            3: "4519",
            4: "3705",
            5: "32073",
            6: "3706",
            7: "44294",
            8: "3707",
            9: "60485",
            10: "3737",
            11: "23948",
            12: "3708",
            16: "50451",
            32: "50450",
        }
        d = math.sqrt((by - ay) ** 2 + (bz - az) ** 2)
        assert 20 <= d - 20 * length <= 41, (d, length)
        v, w = (by - ay) / d, (bz - az) / d
        a = place_ldu("32013", color, (x, ay, az), (-1, 0, 0, 0, w, -v, 0, -v, -w))
        axle = place_ldu(
            axles[length],
            color,
            (x, (ay + by) / 2, (az + bz) / 2),
            (0, 1, 0, v, 0, w, w, 0, -v),
        )
        b = place_ldu("32013", color, (x, by, bz), (-1, 0, 0, 0, -w, v, 0, v, w))
        return a, axle, b

    def line(side, surface, stations):
        previous = None
        for n, (z, h) in enumerate(stations):
            top = -surface * 8
            x = 90 * side
            z = z * 20 + 10
            y = top - 14 - 20 * h - 30
            if h == 20:
                y = top - 14 - 54 * 8
                base = place_ldu("6541", color, (x, y - 10, z), (0, 0, 1, 0, 1, 0, -1, 0, 0))
                head = place_ldu("6558", color, (x + 20 * side, y, z))
                require_joints(base, head)
                place("3024", color, 4 if side == 1 else -5, surface + 57, int((z - 10) / 20))
                place("4073", 36, 4 if side == 1 else -5, surface + 58, int((z - 10) / 20))
            else:
                base = place_ldu(
                    "6541",
                    color,
                    (x + 20 * side, top - 24, z),
                    (0, 0, 1, 0, 1, 0, -1, 0, 0),
                )
                foot = place_ldu("4459", color, (x + 10 * side, top - 14, z))
                if n == 0:
                    head = place_ldu("4459", color, (x + 10 * side, y, z))
                else:
                    head = place_ldu("6558", color, (x + 20 * side, y, z))
                if h in (13, 14, 17):
                    axis = (0, 1, 0, -1, 0, 0, 0, 0, 1)
                    a = place_ldu("32013", color, (x, top - 14, z), (-1, 0, 0, 0, 0, 1, 0, 1, 0))
                    c = place_ldu("32013", color, (x, y, z), (-1, 0, 0, 0, 0, -1, 0, -1, 0))
                    short = {13: "32073", 14: "3706", 17: "60485"}
                    mid = top - 14 - 15 - 8 * 20
                    b1 = place_ldu("3707", color, (x, mid + 80, z), axis)
                    b2 = place_ldu(short[h], color, (x, mid - 10 * (h - 8), z), axis)
                    coupler = place_ldu("59443", color, (x, mid, z), (1, 0, 0, 0, 0, 1, 0, -1, 0))
                    require_joints(base, foot, a, b1, coupler, b2, c, head)
                else:
                    a, b, c = link(x, top - 14, z, y, z, h)
                    require_joints(base, foot, a, b, c, head)
            if previous:
                py, pz, pin = previous
                d = math.sqrt((y - py) ** 2 + (z - pz) ** 2)
                linkx = x + 20 * side * (1 if n % 2 else 2)
                a, b, c = link(linkx, py, pz, y, z, int((d - 20) / 20))
                require_joints(pin, a, b, c, head)
            previous = (y, z, head)

    # Each elevation step must land on an available axle length. Keep side spans fixed.
    profiles = {
        56: [2, 2, 3, 5, 7, 10, 13, 16],
        70: [2, 2, 3, 4, 5, 6, 8, 11, 14, 17],
        84: [2, 2, 2, 3, 3, 4, 5, 6, 8, 11, 14, 17],
    }
    assert color in (0, 4), "Choose black (0) or red (4)"
    assert tower in profiles, "Choose tower=56, 70 or 84"
    profile = profiles[tower] + [20, 16, 13, 10, 7, 4, 2]
    stations = [(i * 7, profile[abs(i)]) for i in range(1 - len(profile), len(profile))]
    module("Main cable and suspenders")
    for side in (-1, 1):
        line(side, surface, stations)
