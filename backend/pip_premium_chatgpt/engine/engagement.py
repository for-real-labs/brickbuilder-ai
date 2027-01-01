"""Verify compound mounts against the loaded meshes in the receiver frame."""

from dataclasses import replace
from functools import lru_cache

import numpy as np

from . import contact, ldraw

# Host-local center, cylinder axis, half depth, radius and release travel (LDU).
# Only for signed relative poses. Exact seated limits differ from snap travel.
FLEX = {
    ("14704", "ball"): ((0, 4, -20), 2, 8, 8.1, 7),
    ("14419", "ball"): ((30, 4, 0), 0, 8, 8.1, 7),
    ("53989", "bar"): ((33, 17.5, 0), 0, 5, 4.1, 11),
    ("14418", "ball"): ((30, 4, 0), 0, 8, 8.1, 7),
    ("15712", "clip"): ((0, -6, 0), 2, 4, 7, 5),
    ("60897", "clip"): ((0, 4, -20), 1, 4, 7, 5),
    ("61252", "clip"): ((0, 2, -20), 0, 4, 7, 5),
    ("61252", "snap"): ((0, 2, -20), 0, 4, 7, 5),
    ("78256", "clip"): ((30, 4, 0), 1, 4, 7, 5),
    ("48729b", "clip"): ((0, 0, 0), 2, 4, 8.5, 9),
    ("2429", "hinge"): ((0, 4, 0), 1, 4, 8, 5),
    ("2449", "pin"): ((0, 67, 0), 1, 6, 6.5, 11),
    ("6541", "pin"): ((0, 10, 0), 2, 10, 7, 20),
    ("3700", "pin"): ((0, 10, 0), 2, 10, 8, 20),
    ("48171", "pin"): ((0, 10, 0), 2, 20, 7, 20),
    ("48172", "pin"): ((0, 10, 0), 2, 20, 8, 20),
    ("47455", "pin"): ((0, -10, 0), 1, 10, 8, 20),
    ("80563", "snap"): ((0, 0, 0), 1, 6, 10, 14),
    ("61332", "pin"): ((-10, 0, 0), 0, 10, 7, 20),
    ("4459", "pin"): ((10, 0, 0), 0, 10, 7, 20),
    ("2736", "axle"): ((15, 0, 0), 0, 3, 6, 5),
    ("35480", "bar"): ((10, 0, 0), 1, 4, 4.1, 16),
}


def captures(host, child, pull):
    """A coincident point alone is insufficient evidence of a clutch."""
    u = np.cross(pull, np.eye(3)[np.argmin(abs(pull))])
    u /= np.linalg.norm(u)
    v = np.cross(pull, u)
    hits = 0
    for t in np.arange(8) * np.pi / 4:
        offset = 0.75 * (u * np.cos(t) + v * np.sin(t))
        hits += contact.contact(host, replace(child, xyz=child.xyz + offset)) == 2
    return hits >= 6


@lru_cache(maxsize=512)
def verify(host, part, kind, offset, rotation, direction):
    a = ldraw.Instance(host, 0, np.zeros(3), np.eye(3))
    b = ldraw.Instance(
        part, 0, np.array(offset, dtype=float), np.reshape(rotation, (3, 3))
    )
    d = np.array(direction, dtype=float)
    if abs(np.linalg.norm(d) - 1) > 1e-6 or not captures(a, b, d):
        return False
    envelope = FLEX.get((host, kind))
    if (host, part, kind) == ("48172", "47455", "pin"):
        # The two opposite pin holes have separate engagement volumes.
        envelope = ((np.copysign(30, offset[0]), 10, 0), 0, 10, 7, 20)
    if envelope:
        center, axis, depth, radius, travel = envelope
        cylinder = (center, np.eye(3)[axis], (depth, radius, 0))
    elif contact.contact(b, a, d) != 2:
        return contact.contact(a, b) != 2
    else:
        travel = 7 if (host, part) == ("4070", "22484") else 3
    for step in np.arange(0, travel, 0.5):
        moved = replace(b, xyz=b.xyz + step * d)
        state = (
            contact.joint_crossing(a, moved, cylinder)
            if envelope
            else contact.contact(a, moved)
        )
        if state == 2:
            return False
    return contact.contact(replace(b, xyz=b.xyz + travel * d), a, d) != 2


def stud_fit(a, b, d):
    if not captures(a, b, d):
        return False
    if contact.contact(b, a, d) != 2:
        return True
    # During release a registered stud traverses its four-LDU clutch volume.
    # Only the standard seat test can allow crossings at the seated position.
    if contact.contact(a, b) != 1:
        return False
    frame = a.matrix.T
    pose = (
        np.r_[(frame @ b.matrix).ravel(), frame @ (b.xyz - a.xyz)]
        .round(7)
        .astype(float)
    )
    for step in np.arange(0.5, 4.01, 0.5):
        moved = pose.copy()
        moved[9:] += step * (frame @ d)
        if contact._test(a.part, b.part, moved.tobytes(), (), pose.tobytes()) == 2:
            return False
    return contact.contact(replace(b, xyz=b.xyz + 4.01 * d), a, d) != 2
