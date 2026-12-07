"""Join the ends of neighboring Technic axle segments in a suspension bridge's main cable.
Use this for straight or angled upper suspension cables that must read as one continuous line without overlapping rods.
This fitting connects rod to rod and keeps the existing cable profile and deck hangers.
"""
import math


# Supply two existing cable runs in increasing Z order. Each is
# (placement_id, (x, y, z) at axle center, (dy, dz) unit direction toward +Z, length in studs).
# With a bridge along Z, choose side=-1 or +1 to put the link outside the cable.
# For a straight span, place both axle axes on the same line. Compare their projected
# endpoints first. Leave a small gap for the fitting and keep the rods from overlapping.
# At a requested joint-to-deck hanger, test one splice and its own hanger together.
# Keep the collar and hanger clear of the link. Count the seams and match one seated
# hanger to each before mirroring. Each brace must reach a real deck attachment.
# [] means no fit. Change the stock lengths or attachment stations before repeating.
def cable_splice(first, second, side, color=4):
    a, (x, y1, z1), (v1, w1), studs1 = first
    b, (x2, y2, z2), (v2, w2), studs2 = second
    if side not in (-1, 1) or abs(x - x2) > 0.001 or z2 <= z1:
        return []
    for v, w in ((v1, w1), (v2, w2)):
        if w <= 0 or abs(v*v + w*w - 1) > 0.00001:
            return []
    if v1*v2 + w1*w2 < 0.9:
        return []

    # Put the pin bores on the inside of the bend. Each cross block slides inward from
    # its own axle end until the two bores are exactly one stud (20 LDU) apart.
    normal = -1 if v1*w2 > v2*w1 else 1
    end1_y, end1_z = y1 + 10*studs1*v1, z1 + 10*studs1*w1
    end2_y, end2_z = y2 - 10*studs2*v2, z2 - 10*studs2*w2
    gap_y = end2_y - end1_y + normal*20*(w2 - w1)
    gap_z = end2_z - end1_z - normal*20*(v2 - v1)
    vy, vz = v1 + v2, w1 + w2
    speed2 = vy*vy + vz*vz
    dot = gap_y*vy + gap_z*vz
    disc = dot*dot - speed2*(gap_y*gap_y + gap_z*gap_z - 400)
    if disc < 0:
        return []
    inset = (math.sqrt(disc) - dot) / speed2
    if inset < 10 - 0.0001 or inset > 20*min(studs1, studs2) - 10:
        return []

    def collar(y, z, v, w):
        block = place_ldu('6536', color, (x, y, z), (0, 0, -normal, v, normal*w, 0, w, -normal*v, 0))
        py, pz = y + normal*20*w, z - normal*20*v
        pin = place_ldu('4459', 0, (x + 10*side, py, pz), (1,0,0, 0,1,0, 0,0,1))
        return block, pin, py, pz

    c1, p1, ay, az = collar(end1_y - inset*v1, end1_z - inset*w1, v1, w1)
    c2, p2, by, bz = collar(end2_y + inset*v2, end2_z + inset*w2, v2, w2)
    dy, dz = (by - ay)/20, (bz - az)/20
    beam = place_ldu('43857', color, (x + 20*side, (ay + by)/2, (az + bz)/2),
                     (0, 1, 0, -dz, 0, dy, dy, 0, dz))
    chain = [a, c1, p1, beam, p2, c2, b]
    require_joints(*chain)
    return chain
