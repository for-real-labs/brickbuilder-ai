"""A matched pair of hinged, ribbed bat or dragon wings for a medium or large creature. Skip for feathered wings, insects, vehicles or folded wings."""


def skywings(cx, y, z, angle=70, web=323, bone=288, trim=297):
    """Adds 291 pieces. Face -Z. Green leading edge, aqua web, dark green ribs, gold tips. Use 60, 65, 70 or 75 degrees. Center cx between columns cx-1 and cx. Seat the included 2x16 beam on exposed studs at y in rows z,z+1 centered on cx (4x2 or more studs). Its footprint is x=cx-8..cx+7. Leave 32 studs each side, 55 plates high and z-3..z+12 clear ABOVE that beam, except the middle 8 columns cx-4..cx+3 stay clear for a neck. Returns to module('body')."""
    # A shoulder beam supports a mirrored pair. Positive v runs up the tilted panel.
    module("Wing yoke")
    place("4282", bone, cx - 8, y, z)
    straight = {1: "3024", 2: "3023b", 3: "3623", 4: "3710", 6: "3666", 8: "3460", 10: "4477", 12: "60479"}
    smooth = {1: "3070b", 2: "3069b", 3: "63864", 4: "2431", 6: "6636", 8: "4162"}
    assert angle in (60, 65, 70, 75)
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    pivot = -(y + 1) * 8 - 14
    rows = [
        [(4, 7)],
        [(4, 8)],
        [(5, 9), (14, 14)],
        [(5, 11), (14, 14)],
        [(6, 14)],
        [(6, 15), (23, 23)],
        [(7, 16), (22, 23)],
        [(7, 18), (21, 23)],
        [(8, 24)],
        [(8, 25), (29, 29)],
        [(9, 26), (28, 29)],
        [(9, 29)],
        [(10, 29)],
        [(10, 28)],
        [(11, 27)],
        [(11, 26)],
        [(12, 24)],
        [(12, 22)],
        [(13, 20)],
        [(13, 17)],
    ]
    area = set()
    for v, row in enumerate(rows):
        for lo, hi in row:
            for u in range(lo, hi + 1):
                area.add((u, v))
    for sign in [-1, 1]:
        module("Left wing" if sign < 0 else "Right wing")

        def at(part, col, u, v, layer, du=1, dv=0):
            inset = 10 + layer * 8
            x = cx * 20 + sign * (u + 0.5) * 20
            dx = du * sign
            return place_ldu(
                part,
                col,
                (x, pivot - c * inset - s * 20 * v, z * 20 + 10 - s * inset + c * 20 * v),
                (dx, 0, -dv, -s * dv, c, -s * dx, c * dv, s, c * dx),
            )

        for u in [4.5, 6.5]:
            place_ldu("3937", bone, (cx * 20 + sign * (u + 0.5) * 20, pivot - 10, z * 20 + 10))
            at("3938", 2, u, 0, 0)

        def strip(u, v, du, dv, length, layer, col, tiles=False):
            parts = smooth if tiles else straight
            while length:
                n = (
                    3
                    if length % 2 and length > 3 and (layer < 3 or layer == 4)
                    else max(k for k in parts if k <= length)
                )
                at(parts[n], col, u + du * (n - 1) / 2, v + dv * (n - 1) / 2, layer, du, dv)
                u += du * n
                v += dv * n
                length -= n

        for v, row in enumerate(rows):
            for lo, hi in row:
                strip(lo, v, 1, 0, hi + 1 - lo, 1, bone if v < 2 else web)
        for u in range(4, 30):
            start = min(k for k in range(20) if (u, k) in area)
            end = max(k for k in range(20) if (u, k) in area)
            band = min(end - start + 1, 4 if u < 15 else 3)
            if end - start + 1 > band:
                strip(u, start, 0, 1, end - start + 1 - band, 2, web)
            strip(u, end - band + 1, 0, 1, band, 2, 2)

        def strut(x1, z1, x2, z2, extra, col, claw=True):
            # Integer distances put the angled spars on two physical round studs.
            dx, dv = x2 - x1, z2 - z1
            d = round(math.sqrt(dx * dx + dv * dv))
            a, b = dx / d, dv / d
            for p, q in [(x1, z1), (x2, z2)]:
                at("4073", col, p, q, 3)
            n = d + 1 + extra
            strip(x1, z1, a, b, n, 4, col)
            if claw:
                strip(x1, z1, a, b, n - 1, 5, col, True)
                at("49668", trim, x1 + (n - 1) * a, z1 + (n - 1) * b, 5, -sign * b, sign * a)
            else:
                strip(x1, z1, a, b, n, 5, col, True)

        strut(5, 0, 13, 15, 0, 2, False)
        strip(14, 2, 0, 1, 13, 3, bone)
        strip(14, 3, 0, 1, 12, 4, bone, True)
        at("49668", trim, 14, 2, 4, sign, 0)
        strut(16, 16, 22, 8, 4, bone)
        strut(17, 18, 29, 9, 1, 2)
        # Claw at the wrist and small scales running down the shoulders.
        at("49668", 19, 15, 19, 3, -sign, 0)
        at("49668", trim, 16, 19, 3, -sign, 0)
        for u, v in [(8, 8), (10, 12), (12, 16), (19, 18), (23, 16), (26, 15)]:
            at("98138", bone, u, v, 3)
        at("4032a", bone, 13.5, 18.5, 3)
        at("14769", trim, 13.5, 18.5, 4)
    module("body")
