"""Build tapered fan blades with a pale leaf clutching the underside of the beam."""

from pip_agent.kit import KitError


def frond(put, raw, frame, length, color, f, edge, side):
    if length not in (6, 8, 10, 12) or side not in (-1, 1):
        raise KitError("Choose a frond length of 6,8,10,12 and side 1 or -1")
    span = length - 2
    bars = {2: "3023", 4: "3710", 6: "3666"}
    widths = {4: [4], 6: [4, 2], 8: [6, 2], 10: [6, 4]}[span]
    for z in (0, side):
        for h in (0, 1):
            start = 0
            for w in widths if not h else reversed(widths):
                put(bars[w], color, start + (w - 1) / 2, h, z, f=f)
                start += w
    put("15068", color, 0.5, 2, side * 0.5, 90, f)
    for z in (0, side):
        for start in range(2, span - 2, 4):
            w = min(4, span - 2 - start)
            put(
                "61678" if w == 4 else "11477", color, start + (w - 1) / 2, 2, z, -90, f
            )
    put("61678", color, span - 0.5, 2, 0, 90, f)
    put("11477", color, span - 1.5, 2, side, -90, f)
    raw("3565", edge, frame(span - 2, 0, side, yaw=-90, parent=f))


def tapered_tip(put, raw, frame, color, f, edge, side):
    """Cantilever a long slope over a curved leaf from a 2x4 root."""
    if side not in (-1, 1):
        raise KitError("Choose side 1 or -1")
    put("3020", color, 1.5, 0, 0.5 * side, f=f)
    put("15068", color, 0.5, 1, 0.5 * side, 90, f=f)
    put("61678", color, 3.5, 1, side, 90, f=f)
    raw("85970", color, frame(2.5, 2, 0, yaw=-90, parent=f))
    raw("3565", edge, frame(3, 0, side, yaw=-90, parent=f))


def curved_stem(raw, frame, x, y, z, links, color, yaw, f, tip):
    """Stack pin joiners on a stud, then expose either a curved tip or a tilted stud."""
    if type(links) is not int or not 1 <= links <= 12:
        raise KitError("Choose 1 to 12 pin joiners")
    for j in range(links):
        raw("62462", color, frame(x, y + 5 * j + 2.5, z, roll=-90, parent=f))
        if j:
            raw("2780", 0, frame(x, y + 5 * j, z, roll=-90, parent=f))
    turn = frame(x, y + 5 * links, z, yaw=yaw, parent=f)
    bend = frame(pitch=90, parent=turn)
    raw("40378", color, bend)
    end = frame(0, 4.5, 6, pitch=45, parent=bend)
    if tip:
        raw("40379", color, frame(roll=180, parent=end))
        return None
    up = frame(pitch=-90, parent=end)
    raw("78258", color, frame(y=1, parent=up))
    mount = frame(y=3, parent=up)
    raw("85861", color, mount)
    return mount
