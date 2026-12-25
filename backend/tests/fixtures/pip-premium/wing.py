def build(m):
    p, b, t, q = grid(m)
    p(0, 5, 12, 2, 0, 70)
    p(4, 1, 4, 6, -1, 0)
    # rigid spar with handed and tapered feathers
    for hand in (-1, 1):
        for length in (3, 6):
            blade = m.child(("left" if hand < 0 else "right") + str(length))
            feather(blade, 0, 0, 0, length, hand, 70, 297)
            for x in [0] if length == 3 else [2, 4]:
                m.put(blade, x if hand < 0 else 10 - x, 7 - length, 1)
