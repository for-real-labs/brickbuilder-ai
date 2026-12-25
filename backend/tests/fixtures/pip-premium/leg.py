def build(m):
    p, b, t, q = grid(m)
    # Rigid load fixture with four braced piston legs. Each mounts from below.
    p(0, 0, 8, 12, 12, 72)
    p(0, 0, 8, 6, 13, 70)
    p(0, 6, 8, 6, 13, 70)
    leg = m.child("leg")
    cp, cb, ct, cq = grid(leg)
    cp(0, 0, 4, 4, 0, 72)
    cp(0, 0, 4, 4, 1, 0)
    cp(1, 1, 2, 2, 2, 72)
    for x in range(4):
        cq(54200, x, 0, 2, 70)
        cq(54200, x, 3, 2, 70, 180)
    barrel = m.child("piston")
    pp, pb, pt, pq = grid(barrel)
    pp(0, 0, 2, 2, 0, 297)
    for x in (0, 1):
        for z in (0, 1):
            pq("3062b", x, z, 1, 71)
    pp(0, 0, 2, 2, 4, 297)
    leg.put(barrel, 1, 1, 3)
    cap = m.child("collar")
    pp, pb, pt, pq = grid(cap)
    pp(0, 0, 4, 4, 0, 70)
    for x, z, a in [(0, 0, 270), (2, 0, 180), (2, 2, 90), (0, 2, 0)]:
        pq(3941, x, z, 1, 70, a)
    leg.put(cap, 0, 0, 8)
    for x, z, a in [(0, 0, 0), (8, 4, 180), (0, 8, 0), (8, 12, 180)]:
        m.put(leg, x, z, 0, a)
