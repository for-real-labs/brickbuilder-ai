"""Choose a stud-supported elevation for an upright part at the script's chosen footprint."""
from dataclasses import replace

from .checks import colliding_pairs, hash_boxes, stud_contacts, world_boxes


def upper_seat(piece, placed, shapes, clearance, material):
    shape = shapes.get(piece.part)
    own = world_boxes(shape, piece)
    if not own:
        return None
    x0, z0 = min(b[0] for b in own), min(b[2] for b in own)
    x1, z1 = max(b[3] for b in own), max(b[5] for b in own)
    nearby, boxes, levels = [], {}, set()
    for other in placed:
        support = shapes.get(other.part)
        # Side studs can enter a neighboring part even when the two nominal footprints only touch.
        local = [b for b in world_boxes(support, other)
                 if b[0] < x1 + 8 and x0 - 8 < b[3] and b[2] < z1 + 8 and z0 - 8 < b[5]]
        if not local:
            continue
        boxes[len(nearby)] = local
        nearby.append(other)
        m = other.matrix
        tx, ty, tz = other.position
        for sx, sy, sz, dx, dy, dz in support.studs:
            if m[3]*dx + m[4]*dy + m[5]*dz > -0.999:
                continue
            wx = tx + m[0]*sx + m[1]*sy + m[2]*sz
            wz = tz + m[6]*sx + m[7]*sy + m[8]*sz
            if x0 < wx < x1 and z0 < wz < z1:
                levels.add(round(ty + m[3]*sx + m[4]*sy + m[5]*sz, 5))
    if not levels:
        return None
    # LDraw Y points down. Start with the uppermost studs, then try any
    # lower terraces that the part's actual underside can reach.
    index = len(nearby)
    for y in sorted(levels):
        origin = (piece.position[0], piece.position[1] + y, piece.position[2])
        candidate = replace(piece, position=origin)
        boxes[index] = world_boxes(shape, candidate)
        pieces = [*nearby, candidate]
        cells = hash_boxes(boxes)
        if any(index in pair for pair in colliding_pairs(pieces, boxes, cells)):
            continue
        if any(c.receiver == index and c.axis == (0, -1, 0)
               and clearance.possible_stud_contact(pieces[c.stud], candidate, c.axis)
               for c in stud_contacts(pieces, shapes, boxes, cells)):
            if not any(index in pair for pair in material.collisions(pieces)):
                return origin
    return None
