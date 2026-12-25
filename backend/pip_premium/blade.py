"""Editable straight-blade display frame for the isolated Premium workspace.

X coordinates run along the blade in studs. A side-mounted plate spans
two courses of the spine every 40 LDU. The centerline is Y=38, Z=0.
All colors, proportions, trim and motifs come from the design parameters.
"""

from math import atan2, degrees

from details import diamond, rest, triangles
from kit import Model, apply, mul, rx, ry, rz

OBJECT, STAND = "object.ldr", "stand.ldr"
PLATES = {1: 3024, 2: "3023b", 3: 3623, 4: 3710, 5: 78329, 6: 3666, 8: 3460, 10: 4477, 12: 60479}
DOUBLE = {2: 3022, 4: 3020, 6: 3795, 8: 3034, 10: 3832, 12: 2445}
TILES = {1: "3070b", 2: "3069b", 3: 63864, 4: 2431, 6: 6636, 8: 4162}
BRICKS = {1: 3005, 2: 3004, 3: 3622, 4: 3010, 6: 3009, 8: 3008}
# Base, relief, edge highlight. The wedge pair uses the base color.
FITTINGS = {
    "blue-violet": (272, 85, 1),
    "violet": (272, 85, 85),
    "blue": (272, 1, 1),
    "black": (0, 72, 0),
    "steel": (72, 71, 179),
    "gold": (179, 297, 297),
    "red": (320, 4, 320),
    "green": (288, 288, 288),
}
COLORS = {
    "black": 0,
    "brown": 70,
    "red": 320,
    "green": 288,
    "teal": 321,
    "violet": 85,
    "blue": 1,
    "gold": 297,
}
METALS = {"steel": (71, 179), "white": (15, 71), "ice-blue": (15, 212), "dark": (72, 0)}


def widths(count, parts, first=0):
    while count:
        n = first or max(size for size in parts if size <= count)
        yield n
        first = 0
        count -= n


def spine(model, length, base, edge, trim, *, wrapped=False):
    def row(parts, color, y, start, stop, first=0):
        for n in widths(stop - start, parts, first):
            model.add(parts[n], color, 20 * start + 10 * n, y, 0, group=OBJECT)
            start += n

    # The wrapped core replaces the spine to the left of the neck at X=-6.
    # Stagger long plate joints. The two bearings are deliberately at different heights.
    row(TILES, edge, -8, 0, length)
    start = -6 if wrapped else -27
    row(TILES, base, -8, start, -5, 1 if wrapped else 4)
    row(PLATES, base, -8, -5, 0)
    for y, first in ((0, 8), (72, 12)):
        row(PLATES, base, y, start, length, first)
    for y, first in ((32, 10), (40, 5)):
        row(PLATES, edge, y, -6 if wrapped else -28, length + (7 if wrapped else 5), first)
    row(PLATES, edge, 80, -5, length, 6)
    handle = [-6] if wrapped else [-28, -26, -24, -23, -17, -12, -8]
    seats = [*handle, -5, -3, -1, *range(0, length, 6), length]
    for y in (8, 48):
        start = seats[0]
        for x in seats:
            row(BRICKS, edge if start >= 0 else base, y, start, x)
            n = 1 if x in (-24, -6, -1) else 2
            model.add(
                47905 if n == 1 else 52107, edge if x >= 0 else base, 20 * x + 10 * n, y, 0, group=OBJECT
            )
            start = x + n

    for y in (-32, -72, 88, 128):
        for x in (-80, -40, -10):
            model.add(47905 if x == -10 else 52107, base, x, y, 0, group=OBJECT)
    for y in (-40, -48, 112, 120, 152):
        row(PLATES, base, y, -5, 0)
    row(TILES, trim, -80, -5, 0, 3)


class Face:
    """Place relief on either face. Layer 0 seats on the side studs of the spine."""

    def __init__(self, model, side):
        self.model = model
        self.side = side
        self.rotation = ry(0 if side == 1 else 180)

    def add(self, part, color, x, row, layer, spin=0, *, bearing=False, origin=(0, 38), angle=0):
        x, y, _ = apply(rz(angle), (20 * x, 20 * row, 0))
        rot = mul(rz(angle), rx(90 * self.side), ry(spin))
        depth = 10 + 8 * (layer + (0 if bearing else 1))
        self.model.add(part, color, origin[0] + x, origin[1] + y, -self.side * depth, rot, OBJECT)

    def strip(self, parts, color, start, row, layer, spans):
        for n in spans:
            self.add(parts[n], color, start + n / 2, row, layer)
            start += n

    def blade(self, length, edge, fuller, mark, trim, *, wrapped=False):
        repeats = [12] * ((length - 16) // 12)
        self.strip(DOUBLE, edge, 0, -1.5, 0, [8, *repeats, 8])
        self.strip(DOUBLE, edge, 0, 1.5, 0, [*repeats, 10, 6])
        self.strip(PLATES, edge, 0, 0, 0, [6, 10, *repeats])
        # A six-stud wedge above a four-stud wedge lengthens the taper by two studs.
        extension = 2 if wrapped else 0
        tip = length + extension
        self.add(PLATES[4 + extension], edge, length + 2 + extension / 2, 0, 0)
        wide = wrapped or fuller == 212
        if wide:
            self.strip(DOUBLE, edge, 8, 0.5, 1, widths(length - 8, DOUBLE))
            self.strip(PLATES, edge, 8, -1, 1, widths(length - 8, PLATES, 6))
            for r in (-1, 0, 1):
                tone = edge if wrapped and r else fuller
                self.strip(TILES, tone, 8, r, 2, widths(length - 8, TILES))
            self.add(PLATES[2 + extension], edge, length + 1 + extension / 2, 0, 1)
            self.add(TILES[2 + extension], fuller, length + 1 + extension / 2, 0, 2)
        else:
            self.strip(PLATES, edge, 8, 0, 1, [*repeats, 10])
            self.strip(TILES, fuller, 8, 0, 2, widths(length - 12, TILES))
            self.add(6636, edge, length - 1, 0, 2)
        for sign in (-1, 1):
            top = sign * self.side > 0
            half_span = 1 if wide else 2
            for x in range(8 + half_span, length, 2 * half_span):
                self.add(
                    85984 if wide else 88930,
                    15 if wrapped and edge == 71 else edge,
                    x,
                    sign * (2 if wide else 1.5),
                    1,
                    0 if top else 180,
                    bearing=True,
                )
            if wrapped:
                self.add(78444 if top else 78443, edge, length + 3, sign * 1.5, 0, -90)
                self.add(41769 if top else 41770, edge, length + 2, sign * 1.5, 1, -90)
            else:
                self.add(43722 if top else 43723, edge, length + 1.5, sign * 1.5, 0, -90)
                self.add(24307 if top else 24299, edge, length + 1, sign * 1.5, 1, -90)
            self.add(
                TILES[2 + extension],
                fuller if wide and not wrapped else edge,
                length + 1 + extension / 2,
                sign,
                2,
            )
            self.add(15573, edge, tip + 2.5 + (sign < 0), 0.5 * sign, 1, 90)
            if sign < 0:
                self.add("3070b", edge, tip + 2.5, sign, 1)
            self.add(65426 if top else 65429, edge, tip + 4, sign, 2, -90)
        self.add(22385, fuller if wide else edge, tip + 3.5, 0, 3, -90)
        self.collar(mark, edge, trim)

    def collar(self, mark, edge, trim):
        # Five plates bridge pairs of offset jumpers. The field is
        # six studs wide across the blade and the apex points towards the tip.
        if mark == "three triangles in a pyramid":
            for x in (1.5, 2.5, 3.5, 4.5, 5.5):
                for y in (-1.5, 1.5):
                    self.add(15573, edge, x, y, 1, 90)
                self.add("3070b", edge, x, 0, 1)
                self.add(3666, edge, x, 0, 2, 90)
            triangles(
                self.model,
                OBJECT,
                (70, 38, -34 * self.side),
                edge,
                trim,
                mul(self.rotation, rz(90 * self.side)),
            )
        else:
            for x in (1.5, 2.5, 3.5, 4.5, 5.5):
                self.add(78329, edge, x, 0, 1, 90)
                for y in (-2, 2):
                    self.add("3070b", edge, x, y, 2)
                if x in (1.5, 5.5) or mark == "none":
                    self.add(63864, edge, x, 0, 2, 90)
            if mark == "diamond":
                diamond(self.model, OBJECT, (70, 38, -26 * self.side), edge, trim, self.rotation)
        for x in (0.5, 6.5, 7.5):
            self.add(78329, edge, x, 0, 1, 90)
            self.add(63864, edge, x, 0, 2, 90)
            for y in (-2, 2):
                self.add("3070b", trim if x == 0.5 else edge, x, y, 2)

    def guard(self, style, colors, gem, trim):
        base, relief, highlight = colors
        for x, sign in ((-4, 1), (-2, -1)):
            self.add(3832, base, x, -0.5 * sign, 0, 90)
            self.add("3023b", base, x, 5 * sign, 0)
        self.add(4477, base, -0.5, -0.5, 0, 90)
        self.add(3024, base, -0.5, 5, 0)
        for x in (-4.5, -0.5):
            self.add("3070b", trim, x, 0, 1)
        self.add(3623, relief, -2.5, 0, 1)
        self.add(3623, relief, -2.5, 0, 2)
        for x in (-3.5, -1.5):
            self.add("3070b", highlight, x, 0, 3)
        if gem == "none":
            self.add("3070b", relief, -2.5, 0, 3)
        else:
            self.add(3024, trim, -2.5, 0, 3)
            self.add("3068b", COLORS[gem], -2.5, 0, 4, 45)
        for sign in (-1, 1):
            for r in (1, 3, 4):
                self.strip(TILES, relief if r == 1 else base, -5, r * sign, 1, [3, 2] if r % 2 else [2, 3])
            if style == "straight":
                for r in (2, 5):
                    self.strip(TILES, trim if r == 5 else base, -5, r * sign, 1, [2, 3])
                continue
            self.add("3070b", base, -4.5, 2 * sign, 1)
            self.add(3024, base, -3.5, 2 * sign, 1)
            self.add(63864, base, -1.5, 2 * sign, 1)
            self.add("3069b", relief, -4, 5 * sign, 1)
            self.add(3024, base, -2.5, 5 * sign, 1)
            self.add("3069b", relief, -1, 5 * sign, 1)
            self.wing(sign, colors)

    def wing(self, sign, colors):
        # 3-4-5 brace between the exposed studs. Bridge both skins at two
        # points on the outer edge so the tip cannot rotate on a single stud.
        base, relief, highlight = colors
        origin = (-70, 38 + 40 * sign)
        angle = sign * degrees(atan2(4, 3))

        def place(part, shade, u, v, layer, spin=0):
            self.add(part, shade, u, -sign * v, layer, spin, origin=origin, angle=angle)

        place(3031, base, 1.5, -0.5, 2)
        place(50304 if sign == self.side else 50305, base, 7.5, 0, 2, -90)
        place(3795, base, 3.5, -0.5, 3)
        place(4477, relief, 5.5, 1, 3)
        place(2431, relief, 1.5, -2, 3)
        place(63864, relief, 0, 0, 3, 90)
        for v, shade in ((-1, relief), (0, highlight)):
            place(93273, shade, 2.5, v, 3, 90)
        place("3068b", base, 5.5, -0.5, 4)
        place(4162, highlight, 4.5, 1, 4)
        place("3069b", highlight, 9.5, 1, 4)
        place("3070b", highlight, 11, 1, 3)
        place("3069b", base, 7.5, 0, 3)
        for u in (7.5, 10.5):
            for k in (0, 1):
                place("3023b", base, u, 1, k)
            if self.side == 1:
                rot = rz(angle)
                x, y, _ = apply(rot, (20 * u, -20 * sign - 10, 0))
                self.model.add(52107, base, origin[0] + x, origin[1] + y, 0, rot, OBJECT)

    def handle(self, colors, binding, wrap, trim):
        base, relief, highlight = colors
        self.strip(DOUBLE, base, -23, -0.5, 0, [8, 10])
        self.strip(PLATES, base, -23, 1, 0, [10, 8])
        for x in (-22.5, -6.5, -5.5):
            self.add(3623, relief, x, 0, 1, 90)
            self.add(63864, trim if x != -6.5 else base, x, 0, 2, 90)
        for i in range(5):
            x = -20.5 + 3 * i
            if wrap == "crossed":
                diamond(self.model, OBJECT, (20 * x, 38, -18 * self.side), binding, base, self.rotation)
            else:
                for c in (-1, 0, 1):
                    self.add(63864, base if wrap == "bands" and not c else binding, x + c, 0, 1, 90)
        for y in (-1, 0, 1):
            self.add(78329, relief, -25.5, y, 0)
        for sign in (-1, 1):
            self.add(3623, base, -25.5, 2 * sign, 0)
            self.add(63864, relief, -25.5 + 2 * sign, 0, 1, 90)
            self.add(63864, base, -25.5, 2 * sign, 2)
        for x in (-26.5, -25.5, -24.5):
            self.add(78329, base, x, 0, 1, 90)
        self.add(15068, highlight, -26, -0.5, 2, 90, bearing=True)
        self.add("3069b", relief, -26, 1, 2)
        for y in (-1, 0, 1):
            self.add(54200, relief, -24.5, y, 2, -90, bearing=True)


def wrapped_grip(model, base, binding, trim):
    """Four outward-facing rails tie a horizontal core to studs on both sides of the guard."""
    along = rz(-90)
    for x in range(-440, -120, 40):
        model.add(4733, base, x, 38, 0, along, OBJECT)
        for distance in (24, 32):
            model.add(3024, base, x + distance, 38, 0, along, OBJECT)

    for turn in (0, 90, 180, 270):
        wrap_face(model, turn, base, binding, trim)

    # Two offset courses convert the central stud to a square seat for the cone.
    def cap(part, color, distance, y=0, z=0, spin=0):
        model.add(part, color, -440 - distance, 38 + y, z, mul(along, ry(spin)), OBJECT)

    cap(3623, base, 8)
    for y in (-20, 0, 20):
        cap(3623, base, 16, y, spin=90)
        cap(34103, base, 24, y, spin=90)
    cap(3021, trim, 32)
    for z in (-10, 10):
        cap(34103, trim, 40, z=z)
    cap("3943b", trim if base in (288, 320) else base, 88)
    cap("4032a", trim, 96)
    cap("3942c", base, 144)
    cap(98138, trim, 152)


def wrap_face(model, turn, base, binding, trim):
    """The lowest diamond rests on the tiled bearing at Y=80."""
    # The supplier has turquoise 1x2 tiles and plates but no matching 1x1 tile.
    end = base if binding == 3 else binding
    rotation = rx(turn)

    def put(part, color, x, layer, row=0, spin=0):
        _, y, z = apply(rotation, (0, -18 - 8 * layer, 20 * row))
        model.add(part, color, 20 * x, 38 + y, z, mul(rotation, ry(spin)), OBJECT)

    # Stagger the two layers. The wider side rails reach onto the neck.
    for layer in (0, 1):
        if turn in (90, 270):
            for parts, row, spans in (
                (DOUBLE | {3: 3021}, layer - 0.5, (10, 4, 3) if not layer else (8, 3, 6)),
                (PLATES, 1 - 2 * layer, (12, 5) if not layer else (6, 8, 3)),
            ):
                start = -22
                for n in spans:
                    put(parts[n], base, start + n / 2, layer, row)
                    start += n
        else:
            start = -22
            for n in (8, 8) if not layer else (10, 6):
                put(PLATES[n], base, start + n / 2, layer)
                start += n

    if turn in (90, 270):
        for row in (-1, 1):
            for x in range(-21, -7, 2):
                put("3069b", binding, x, 2, row)
            put("3070b", end, -7.5, 2, row)
        put(63864, trim, -5.5, 2, spin=90)
        put(63864, base, -6.5, 2, spin=90)
    else:
        put("3070b", trim, -6.5, 2)
    for i in range(5):
        x = -20.5 + 3 * i
        put(3024, binding, x, 2)
        put("3068b", base, x, 3, spin=45)
        if i < 4:
            put("3069b", binding, x + 1.5, 2)
    for x in (-21.5, -7.5):
        put("3070b", end, x, 2)


def display(model, colors, trim, binding, mark):
    base, _relief, _ = colors
    black = 0

    def up(part, shade, x, y, z, spin=0):
        model.add(part, shade, 20 * x, y, 20 * z, ry(spin), STAND)

    def front(part, shade, x, y, z, spin=0):
        model.add(part, shade, 20 * x, y, z, mul(rx(90), ry(spin)), STAND)

    # Alternate the seams in a hollow 48 x 9 plinth.
    for x in (-10, 6, 22):
        for y in (312, 352):
            up(92438, black, x, y, -0.5)
    for x in (-2, 14):
        up(92438, trim, x, 320, 0.5)
    for x in (-14, 26):
        up(41539, trim, x, 320, 0.5)
    for x in range(-14, 30, 8):
        for y in (312, 352):
            up(3460, black, x, y, 4)
        up(3460, trim, x, 320, -4)
        up(4162, base, x, 304, -4)
        up(4162, base, x, 304, 4)
    for x in range(-16, 32, 4):
        up(30414, black, x, 328, -4)
        up(3010, black, x, 328, 4)
        front(2431, base, x, 338, -98)
    for x in (-17.5, 29.5):
        up(3010, black, x, 328, -1.5, 90)
        up(3622, black, x, 328, 2, 90)
    for x in (-14, -6, 0, 6, 12, 18, 26):
        up(3001, black, x, 328, 0.5, 90)

    used = set()
    for x, latch in ((26, True), (-14, False)):
        rest(model, STAND, (20 * x, 88 if latch else 80, 0), trim, latch)
        if not latch:
            up(3021, trim, x, 88, 0, 90)
        for i in range(9):
            y = 96 + 24 * i
            if i in (0, 7):
                for j in range(3):
                    up(3021, trim if j == 1 else base, x, y + 8 * j, 0, 90)
            elif i in (3, 5):
                y = 168 if i == 3 else 208
                for dx in (-0.5, 0.5):
                    up(87087, base, x + dx, y, -1)
                up(3003, black, x, y, 0.5)
            elif i == 4:
                for offset in (192, 200, 232):
                    up(3021, black, x, offset, 0, 90)
                front(3021, base, x, 198, -38, 90)
                front(15573, base, x, 198, -46)
                for offset in (178, 218):
                    front("3069b", trim, x, offset, -46)
                front("3068b", binding, x, 198, -54, 45)
            elif i == 8:
                for z in (-1, 0, 1):
                    for sign in (-1, 1):
                        up("3040b", black, x + 0.5 * sign, 288, z, -90 * sign)
            else:
                up(3002, black, x, y, 0, 90)
        for z in (-2, 2):
            up(85984, trim, x, 312, z, 0 if z < 0 else 180)
            used.update((c, z) for c in (x - 1, x))
        for z in (-1, 0, 1):
            used.update((c, z) for c in range(x - 2, x + 2))

    # Center the crest in the open space between the lower guard and right post.
    if mark != "none":
        x = 12
        for y in (288, 248, 208):
            up(30414, base, x, y, -2)
            for dx in (-2.5, 2.5):
                up(87087, base, x + dx, y, -2)
            up(3009, black, x, y, -1)
            if y != 208:
                for j in (1, 2):
                    up(3795, base, x, y - 8 * j, -1.5)
        up(3795, trim, x, 200, -1.5)
        for z in (-2, -1):
            up(6636, base, x, 192, z)
        for y in (228, 268):
            front(3795, base, x, y, -58)
        front(3666, base, x, 298, -58)
        if mark == "diamond":
            for dx in (-1.5, 1.5):
                diamond(model, STAND, (20 * (x + dx), 258, -58), base, binding)
            for y in (218, 298):
                front(6636, trim, x, y, -66)
        else:
            triangles(model, STAND, (20 * x, 258, -58), base, trim)
        used.update((c, z) for c in range(x - 3, x + 3) for z in (-1, -2, -3))

    for z in range(-3, 4):
        x = -18
        while x < 30:
            if (x, z) in used:
                x += 1
                continue
            n = max(n for n in TILES if x + n <= 30 and all((c, z) not in used for c in range(x, x + n)))
            up(TILES[n], black, x + n / 2, 304, z)
            x += n


def build(length, guard, fittings, binding, wrap, metal, gem, mark):
    model = Model()
    length = {"short": 40, "medium": 52, "long": 64}[length]
    colors = FITTINGS[fittings]
    edge, fuller = METALS[metal]
    trim = 297 if gem == "gold" or fittings == "gold" else 179
    wrapped = wrap == "four-sided"
    spine(model, length, colors[0], edge, trim, wrapped=wrapped)
    if wrapped:
        # Use dark turquoise where stocked. The matching stand tiles come in azure.
        wrapped_grip(model, colors[0], 3 if binding == "teal" else COLORS[binding], trim)
    for side in (1, -1):
        face = Face(model, side)
        face.blade(length, edge, fuller, mark, trim, wrapped=wrapped)
        face.guard(guard, colors, gem, trim)
        if not wrapped:
            face.handle(colors, COLORS[binding], wrap, trim)
    display(model, colors, trim, COLORS[binding], mark)
    for group in (STAND, OBJECT):
        model.add(group, 16, 0, 0, 0)
    model.save()
