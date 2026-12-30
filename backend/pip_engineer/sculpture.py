"""Reusable mounting and surface details in local coordinates."""

from pip_agent.kit import KitError


def cover_layout(wide):
    """Raw LDraw origins (stud, plate, stud, yaw) from the center of the wide end."""
    if not wide:
        yield "3020", 0, 1, -3.5, 90
        yield "50956", -0.5, 4, 0, 0
        yield "50955", 0.5, 4, 0, 0
        return
    for z in (-1.5, -7.5):
        yield "3020", 0, 1, z, 90
    for side in (-1, 1):
        yield "3710", side * 1.5, 1, -3.5, 90
        yield "42022", side * 0.5, 4, 0, 0
        yield "61678", side * 0.5, 4, -7.5, 0
    yield "50956", -1.5, 4, 0, 0
    yield "50955", 1.5, 4, 0, 0


def blade_layout(length, side, color, edge, place, frame, parent, *, hooked=False):
    """Taper a wide shell over a contrasting lower strip. Mount at the first stud of the straight edge."""
    if length not in (10, 12) or side not in (-1, 1):
        raise KitError("Use a 10 or 12 stud blade and a side of -1 or 1")

    def add(pid, x, h, z, angle=0, shade=color):
        place(pid, shade, frame(x, h, z, yaw=angle, parent=parent))

    long = length == 12
    strip = "3666" if long else "3710"
    mid = length / 2 - 1.5
    add("3022", 0.5, 1, 0.5 * side)
    if not hooked:
        add(strip, mid, 1, 0)
        add(strip, mid, 0, 0)
        add("3795" if long else "3020", mid, -1, 0.5 * side, shade=edge)
        add("3034" if long else "3795", mid + 1, -2, 1.5 * side, shade=edge)
    pid = {10: {1: "50955", -1: "50956"}, 12: {1: "42061", -1: "42060"}}[length][side]
    add(pid, 0, 4, 0, -90)
    add("2431" if long else "3069b", 1.5 if long else 0.5, 5, 0)
    if hooked:
        # Tie the shell to the underside without trapping a stack of plates.
        add("3005", 2, 1, side)
        add("3024", 2, -2, side)
        add("87087", length - 6, 0, 2 * side, -90, edge)
        socket = frame(length - 5.3, -1.25, 2 * side, yaw=90, parent=parent)
        # Both mating cylinders have 16 facets. Clock the tip by three facets.
        tip = frame(roll=-90 * side, parent=socket)
        place("40379", edge, frame(roll=side * 67.5, parent=tip))
        add("3795" if long else "3020", mid, -3, 1.5 * side, shade=edge)
        add("11477", length - 7.5, -3, 2 * side, 90, edge)
        return
    add("87087", length - 5, 1, 2 * side, -90, edge)
    add("11477", length - 6.5, -2, 2 * side, 90, edge)
    socket = frame(length - 4.3, -0.25, 2 * side, roll=90, parent=parent)
    place("11089", edge, frame(yaw=180 if side > 0 else 0, parent=socket))


def tools_for(put, frame, world, sheet, raw):
    def fairing(x, y, z, color, f=world, wide=False):
        """Pair tapered shells on a short saddle so studs clear the narrow ends."""
        for pid, dx, h, dz, yaw in cover_layout(wide):
            raw(pid, color, frame(x + dx, y + h, z + dz, yaw, parent=f))

    def blade(length, color, f=world, edge=379, side=1, hooked=False):
        blade_layout(length, side, color, edge, raw, frame, f, hooked=hooked)

    def vane(length, color, f=world, edge=None, side=1):
        """A two-stud-wide tapered beam. Its mounting stud is at the origin."""
        if length not in (6, 8, 10, 12) or side not in (-1, 1):
            raise KitError("Choose length 6/8/10/12, side -1 or 1")
        mid = side * 0.5
        plate = {6: "3020", 8: "3795", 10: "3034", 12: "3832"}[length]
        put(plate, color, (length - 3) / 2, 0, mid, f=f)
        put("15068", color, 0.5, 1, mid, 90, f)
        for row in [0, side]:
            shade = edge if edge is not None and row == side else color
            for start in range(2, length - 4, 4):
                width = min(4, length - 4 - start)
                put(
                    "93273" if width == 4 else "11477",
                    shade,
                    start + (width - 1) / 2,
                    1,
                    row,
                    -90,
                    f,
                )
        put("43710" if side == 1 else "43711", color, length - 2.5, 1, mid, -90, f)
        put("54200", color, length - 4, 4, 0, 90, f)

    def plume(length, color, f=world, edge=71, side=1, curved=False):
        """Three-wide overlapping vane with a curved, projecting lower rim."""
        vane(length, color, f, side=side)
        n = length - 4
        put(
            {2: "3022", 4: "3020", 6: "3795", 8: "3034"}[n],
            color,
            2 + (n - 1) / 2,
            -1,
            1.5 * side,
            f=f,
        )
        if n == 8:
            put("61678", color, 3.5, 0, 2 * side, -90, f)
        if n == 6:
            put("11477", color, 2.5, 0, 2 * side, 90, f)
        if curved:
            # A 10 LDU bar sits flush with a hollow side stud. The bend
            # points away from the stem on either mirrored side.
            if n >= 4:
                put("11477", color, length - 5.5, 0, 2 * side, 90, f)
            put("87087", color, length - 4, 0, 2 * side, -90, f)
            put("54200", color, length - 4, 3, 2 * side, -90, f)
            mount = frame(length - 3.3, 1.75, 2 * side, roll=90, parent=f)
            raw("11089", edge, frame(yaw=180 if side > 0 else 0, parent=mount))
        else:
            put("61678", edge, length - 4.5, 0, 2 * side, -90, f)

    def tilt(x, y, z, angle, color, f=world):
        """Hinge about the local X axis. Return a frame on the moving leaf."""
        put("3937", color, x, y, z, 180, f)
        joint = frame(x, y + 1.75, z, pitch=angle, parent=f)
        put("3938", color, 0, -0.75, 0, 180, joint)
        return frame(y=1.25, parent=joint)

    def bank(x, y, z, angle, color, f=world):
        """Four-stud-wide tilting saddle on a vertical centerline, facing +X."""
        if angle == 0:
            raise KitError("Use a fixed frame for zero bank")
        direction = -90 if angle > 0 else 90
        base = frame(x, y, z, yaw=direction, parent=f)
        for dx in (-1, 1):
            moving = tilt(dx, 0, 0, -abs(angle), color, base)
        return frame(yaw=-direction, parent=frame(-1, 0, 0, parent=moving))

    def sweep(x, y, z, color, f=world):
        """Two opposite 45-degree round elbows return to vertical, then one hinge."""
        a = frame(x, y, z, parent=f)
        raw("7324", color, frame(yaw=180, parent=a))
        # Socket centers in the 7324 part file are 23.432 and 56.568 LDU apart
        # on the local axes. Each opposing-stud brick spans exactly one stud.
        b = frame(-23.432 / 20, 56.568 / 8, roll=-45, parent=a)
        raw("47905", color, frame(y=1.25, z=-0.5, pitch=90, parent=b))
        c = frame(y=2.5, parent=b)
        raw("7324", color, c)
        d = frame(23.432 / 20, 56.568 / 8, roll=45, parent=c)
        raw("47905", color, frame(y=1.25, z=-0.5, pitch=90, parent=d))
        support = frame(y=2.5, z=0.5, yaw=90, parent=d)
        put("35480", color, 0, 0, 0, f=support)
        end = tilt(0, 1, 0, -21, color, support)
        put("3062b", color, 0.5, 0, 0, f=end)
        return frame(0.5, 3, 0, yaw=-90, parent=end)

    def bend(x, y, z, rise, reach, color, f=world):
        """Stack round sections with a pair of opposing hinges. Top frame on last stud."""
        if any(type(n) is not int or not 1 <= n <= 48 for n in (rise, reach)):
            raise KitError("Choose 1 to 48 round sections per straight run")
        for i in range(rise):
            put("3062b", color, x, y + 3 * i, z, f=f)
        start = frame(x, y + 3 * rise, z + 0.5, yaw=-90, parent=f)
        put("35480", color, 0, 0, 0, f=start)
        mid = tilt(0, 1, 0, -23, color, start)
        for i in range(reach):
            put("3062b", color, -0.5, 3 * i, 0, f=mid)
        end = tilt(0, 3 * reach, 0, -45, color, frame(yaw=180, parent=mid))
        put("3062b", color, 0.5, 0, 0, f=end)
        return frame(0.5, 3, 0, yaw=-90, parent=end)

    def dais(rx, rz, color, f=world):
        """Five plates high with interlocked quarter-circle corners."""
        if any(type(n) is not int or not 6 <= n <= 18 for n in (rx, rz)):
            raise KitError("Use integer half extents from 6 to 18")
        core = [
            (x, z)
            for x in range(-rx, rx + 1)
            for z in range(-rz, rz + 1)
            if abs(x) <= rx - 4 or abs(z) <= rz - 4
        ]
        sheet(core, color, 0, f, layers=4)
        deck = core[:]
        for sx, sz, ang in [(1, -1, 0), (-1, -1, 90), (-1, 1, 180), (1, 1, -90)]:
            for pid, inset, y in [
                ("2577", 1.5, 0),
                ("30565", 1.5, 3),
                ("6003", 2.5, 4),
            ]:
                put(pid, color, sx * (rx - inset), y, sz * (rz - inset), ang, f)
            deck.extend(
                (sx * (rx - i), sz * (rz - j))
                for i in range(4)
                for j in range(4)
                if i == 3 or j == 3 or (i and j)
            )
        sheet(
            [(x, z) for x, z in core if abs(x) <= rx - 6 or abs(z) <= rz - 6],
            color,
            4,
            f,
            layers=1,
        )
        return deck

    return {
        "fairing": fairing,
        "vane": vane,
        "plume": plume,
        "blade": blade,
        "tilt": tilt,
        "bank": bank,
        "bend": bend,
        "sweep": sweep,
        "dais": dais,
    }
