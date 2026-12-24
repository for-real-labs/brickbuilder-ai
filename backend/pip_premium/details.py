"""Optional techniques for a Premium sandbox. All distances are LDU.
The origin for reliefs is the center of the studded face under its studs.
Local X is right, -Y up, -Z out. Rotate the whole construction with rot.
Supply colors available in refs/stock.json and verify with check_model.
"""

from math import sqrt

from kit import I, apply, mul, rx, ry


def _face(model, group, origin, rot):
    def add(part, color, x, y, z, angle=0):
        xyz = [a + b for a, b in zip(origin, apply(rot, (x, y, z)))]
        model.add(part, color, *xyz, mul(rot, rx(90), ry(angle)), group)

    return add


def triangles(model, group, origin, base, accent, rot=I):
    """Three raised triangular tiles in a pyramid, open center, apex -Y.
    Needs 6x5 fully studded backing. Each jumper centers a rotated tile.
    Use rz(90) for a right-pointing pyramid on a 5x6 backing.
    """
    add = _face(model, group, origin, rot)
    for y in (-40, 40):
        add(6636, base, 0, y, -8)
    for x in (-50, 50):
        add(63864, base, x, 0, -8, 90)
    for x in (-30, 30):
        add("3070b", base, x, -20, -8)
    add("3068b", base, 0, 10, -8)
    # The tile's socket is half a stud off center along both local axes.
    for x, y, angle in ((0, -20, 0), (-30, 10, 90), (30, 10, 90)):
        add(15573, base, x, y, -8, angle)
        add(35787, accent, x, y + sqrt(200), -16, 135)


def diamond(model, group, origin, base, accent, rot=I):
    """3x3 studded backing. Repeat every 60 LDU for a band or woven grip.
    The center plate exposes a single stud above a tiled field.
    """
    add = _face(model, group, origin, rot)
    for y in (-20, 20):
        add(63864, base, 0, y, -8)
    for x in (-20, 20):
        add("3070b", base, x, 0, -8)
    add(3024, base, 0, 0, -8)
    add("3068b", accent, 0, 0, -16, 45)


def rest(model, group, origin, color, latch=False):
    """2x3 studded support cap. Origin at center of top bearing plane.
    Backing surface is 8 LDU below it. The center row can retain two studs.
    """
    x, y, z = origin
    for offset in (-20, 0, 20):
        part = "3023b" if latch and offset == 0 else "3069b"
        model.add(part, color, x, y, z + offset, I, group)
