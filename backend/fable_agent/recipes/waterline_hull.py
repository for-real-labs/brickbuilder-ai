"""Build a flat-bottom waterline ship or icebreaker with a tapered bow, colored hull stripes and hull numbers under a piece limit.
Use brick-height courses for the hull core. Spend single plates only where the hull markings change within a course.
Support deck fittings on studded plates and test the hull and deck together before adding the ship's superstructure.
"""


def waterline_hull(x, y, z, half_widths, courses, hull, waterline, deck, marking=None):
    # The ship runs along +X. Each station gives the number of studs on either side
    # of the centerline z. Example stern-to-bow profile: [2, 3, 3, 3, 3, 2, 1, 0].
    # marking(station, side, plate_above_waterline) returns a hull color; side is -1 or +1.
    # For a word or hull number beginning at station start, read its bitmap column
    # i=station-start on the -Z side and width-1-i on the +Z side. View both faces.
    # A one-stud tip has a single face color. Keep both sides' markings off the tip.
    if not half_widths or min(half_widths) < 0 or courses < 1:
        raise ValueError("Supply nonnegative half-widths and at least one brick course")
    footprint = set()
    faces = []
    for station, half in enumerate(half_widths):
        column = x + station
        footprint.update(rect(column, z-half, column+1, z+half+1))
        faces.append(((column, z-half), station, -1))
        if half:
            faces.append(((column, z+half), station, 1))
    # A longitudinal keel ties the tapered stations together. Offset its second
    # course by one stud to bridge the seams in the first course.
    keel = rect(x, z, x+len(half_widths), z+1)
    fill(keel, y, waterline, kind="plate")
    fill(footprint-keel, y, waterline, kind="plate")
    first = rect(x, z, x+1, z+1)
    fill(first, y+1, hull, kind="plate")
    fill(keel-first, y+1, hull, kind="plate")
    fill(footprint-keel, y+1, hull, kind="plate")
    for station, half in enumerate(half_widths):
        fill(rect(x+station, z-half, x+station+1, z+half+1), y+2, hull, kind="plate")
    for course in range(courses):
        bottom = 3 * course
        solid = {hull: footprint.copy()}
        fine = [{}, {}, {}]
        if marking:
            for cell, station, side in faces:
                colors = [marking(station, side, bottom+i) for i in range(3)]
                if colors == [hull, hull, hull]:
                    continue
                solid[hull].remove(cell)
                if colors[0] == colors[1] == colors[2]:
                    solid.setdefault(colors[0], set()).add(cell)
                else:
                    for i, color in enumerate(colors):
                        fine[i].setdefault(color, set()).add(cell)
        level = y + 3 + bottom
        for color, cells in solid.items():
            fill(cells, level, color)
        for i, bands in enumerate(fine):
            for color, cells in bands.items():
                fill(cells, level+i, color, kind="plate")
    deck_y = y + 3 + 3*courses
    fill(footprint, deck_y, deck, kind="plate")
    return deck_y + 1
