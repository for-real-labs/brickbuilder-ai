def build(m):
    shaft = m.add(3707, 0, 0, 0, 0, ry(-90))
    for z in (-50, 50):
        m.add(3700, 72, 0, -10, z)
    on_axle(m, shaft, 3648, 71)
    for z in (-70, 70):
        m.add(3713, 72, 0, 0, z)
    for x in (-20, 20):
        m.add(3713, 72, 0, 0, x)
    for x in (-35, 35):
        on_axle(m, shaft, 32123, 71, x)
    for z in (-50, 50):
        m.add(3004, 72, 0, -34, z)
    m.add(3795, 0, 0, -42, 0, ry(90))
