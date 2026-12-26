def build(m):
    p, b, t, q = grid(m)
    blue = 1
    for z, d in ((1, 6), (7, 8), (15, 6)):
        p(2, z, 4, d, 1, 0)
    p(3, 2, 2, 4, 2, 0)
    p(3, 16, 2, 4, 2, 0)
    for z in [1, 6, 15, 20]:
        p(0, z, 8, 1, 2, 0)
        for x in [0, 6]:
            b(x, z, 2, 1, 3, blue)
    for z in [1, 20]:
        q(30414, 2, z, 3, 0, 180 if z == 20 else 0)
    for z in [6, 15]:
        b(2, z, 4, 1, 3, 0)
    for z in [2, 16]:
        p(3, z, 2, 4, 3, 0)
        p(3, z, 2, 4, 4, 0)
    p(0, 7, 8, 8, 2, 0)
    for x in [1, 5]:
        p(x, 7, 2, 8, 3, 72)
    p(3, 7, 2, 8, 3, 72)
    for x in [2, 4]:
        p(x, 7, 2, 8, 4, 0)
    for x in [0, 7]:
        p(x, 7, 1, 8, 3, 0)
    # connect underside across seams
    for x in [0, 6]:
        for z in [6, 14]:
            p(x, z, 2, 2, 1, 0)
    roller = m.child("roller")
    wheel(roller, 0, 0, 0, -1, rim=297)
    for z in (4, 18):
        m.put(roller, 2, z, 2)
        m.put(roller, 6, z, 2, 180)
    cap = m.child("deck")
    grid(cap)[0](0, 0, 4, 4, 0, 0)
    for z in [2, 16]:
        m.put(cap, 2, z, 5)
    arch = m.child("fender")
    fender(arch, 0, 0, 0, blue)
    for x in [0, 6]:
        for z in [1, 15]:
            m.put(arch, x, z, 6)
    for z in [1, 20]:
        lamp = m.child("headlamps" if z == 1 else "tail-lights")
        lamp.add(3710, blue, 0, -8, 0)
        lamp.add("2412b", 0, 0, -16, 0)
        for x in (-30, 30):
            lamp.add(98138, 46 if z == 1 else 36, x, -16, 0)
        m.put(lamp, 4, 1 if z == 1 else 21, 4.75, rot=mul(ry(0 if z == 1 else 180), rx(90)))
    bonnet = m.child("bonnet")
    cp, cb, ct, cq = grid(bonnet)
    cp(0, 0, 4, 6, 0, blue)
    cp(0, 0, 4, 6, 1, blue)
    for x, pid, c in [(0, 50950, blue), (1, 24309, 15), (3, 50950, blue)]:
        cq(pid, x, 0, 2, c)
    for x, c in [(0, blue), (1, 15), (2, 15), (3, blue)]:
        cp(x, 3, 1, 3, 2, c)
        cp(x, 3, 1, 3, 3, c)
        ct(x, 3, 1, 3, 4, c)
    m.put(bonnet, 2, 1, 6)
    engine = m.child("Vents")
    cp, cb, ct, cq = grid(engine)
    cp(0, 0, 4, 6, 0, blue)
    cp(0, 0, 4, 6, 1, blue)
    for x, pid, c in [(0, 50950, blue), (1, 24309, 15), (3, 50950, blue)]:
        cq(pid, x, 3, 2, c, 180)
    for x in [0, 3]:
        cp(x, 0, 1, 3, 2, blue)
        cq(50950, x, 0, 3, blue, 180)
    for z in range(3):
        cp(1, z, 2, 1, 2, 72)
        cq("2412b", 1, z, 3, 0)
    m.put(engine, 2, 15, 6)
    for i in [0, 1]:
        wall = m.child("sill" + str(i))
        cp, cb, ct, cq = grid(wall)
        cp(0, 0, 2, 8, 0, blue)
        cb(0, 0, 2, 8, 1, blue)
        cp(0, 0, 2, 8, 4, 0)
        cp(0, 0, 2, 8, 5, blue)
        for z in [0, 4]:
            cq(61678, 0, z, 6, blue, 180 if z else 0)
        ct(1, 3 if not i else 1, 1, 4, 6, 0)
        cp(1, 7 if not i else 0, 1, 1, 6, blue)
        m.put(wall, 0 if not i else 8, 7 if not i else 15, 4, 180 if i else 0)
    seat = m.child("bucket")
    cp, cb, ct, cq = grid(seat)
    cp(0, 0, 2, 3, 0, 0)
    cq(15068, 0, 0, 1, 70)
    cb(0, 2, 2, 1, 1, 70)
    cq(85984, 0, 2, 4, 70, 0)
    for x in [2, 4]:
        m.put(seat, x, 10, 5)
    glass = m.child("canopy")
    cp, cb, ct, cq = grid(glass)
    cb(1, 0, 4, 2, 0, 0)
    cp(1, 0, 4, 2, 3, 72)
    cp(1, 0, 4, 2, 4, blue)
    cq(92583, 0, 0, 5, 40)
    m.put(glass, 1, 7, 5)
    rear = m.child("rear-glass")
    cp, cb, ct, cq = grid(rear)
    cb(1, 1, 4, 1, 0, 0)
    cp(1, 1, 4, 1, 3, 72)
    cp(1, 1, 4, 1, 4, blue)
    cq(3823, 1, 0, 5, 40, 180)
    for x in [0, 5]:
        cb(x, 1, 1, 1, 6, blue)
        cp(x, 1, 1, 1, 9, blue)
        cp(x, 1, 1, 1, 10, blue)
    cp(0, 0, 6, 2, 11, blue)
    m.put(rear, 1, 13, 5)
    roof = m.child("roof")
    cp, cb, ct, cq = grid(roof)
    cp(0, 0, 6, 4, 0, blue)
    stripes(ct, 0, 0, 6, 1, [(1, c) for c in [blue, blue, 15, 15, blue, blue]])
    m.put(roof, 1, 9, 16)
