"""Adjustable tilted panel on a pair of hinges. Use for sloped canopies, ramps, roofs, wings, solar panels and display signs."""


def hinged_plane(x, y, z, angle=70):
    """Seat on four exposed studs (x..x+3 at y,z), angle 55 to 80 degrees. Keep two studs to the front free. Returns f(part,color,u,v,layer=1,turn=0). The studded face looks toward -Z. Center coordinates u,v in studs. u=0 above x, u increases to the right. v increases up and away. A dark green 4x2 plate occupies u=0..3,v=0..1 on layer 1. Attach a 1x4 plate at u=1.5,v=1,layer=2. Turn 90 degrees to run along v."""
    assert 55 <= angle <= 80
    # Two real hinges, four studs long in X, with an LDraw frame on the tilted face.
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    py = -8 * y - 14
    for u in (1, 3):
        px = (x + u) * 20
        pz = z * 20 + 10
        place_ldu("3937", 288, (px, py - 10, pz))
        place_ldu("3938", 2, (px, py - 10 * c, pz - 10 * s), (1, 0, 0, 0, c, -s, 0, s, c))

    def on_plane(part, color, u, v, layer=1, turn=0):
        b = math.radians(turn)
        p, q = math.cos(b), math.sin(b)
        depth = 10 + layer * 8
        pos = (x * 20 + 10 + 20 * u, py - depth * c - 20 * v * s, z * 20 + 10 - depth * s + 20 * v * c)
        matrix = (p, 0, q, s * q, c, -s * p, -c * q, s, c * p)
        return place_ldu(part, color, pos, matrix)

    on_plane("3020", 288, 1.5, 0.5)
    return on_plane
