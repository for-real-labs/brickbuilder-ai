"""Additional assembly checks for a removable object on a display stand."""

import numpy as np

from .assembly import inspect
from .assembly.fit import Bodies, contacts
from .geometry import expand


def check_lift(profiles, groups, parts):
    """Test each module in its actual mounted pose and the entire upward path."""
    root = groups[next(iter(groups))]
    if [part.name for part in root] != ["stand.ldr", "object.ldr"] or any(part.name not in groups for part in root):
        raise ValueError("Use only stand.ldr then object.ldr as the two references in the root.")
    split = len(expand(groups, "stand.ldr"))
    for name, module in (("stand", parts[:split]), ("object", parts[split:])):
        review = inspect(profiles, module)
        if not review.instructions:
            raise ValueError(f"Independent {name} assembly failed. {review.report['error'][:500]}")

    sites = {}
    links = contacts(parts, profiles, sites)
    studs = set()
    stand = set(range(split))
    up = (0, -1, 0)
    bodies = Bodies(parts, profiles)
    for i in range(split, len(parts)):
        for j, axes in links[i].items():
            if j in stand:
                if not any(np.dot(direction, up) > 0.9999 for direction in axes):
                    raise ValueError(f"Connection #{i} to #{j} prevents straight upward release.")
                studs.update(sites.get((j, i), ()))
        obstacle = bodies.blocker(i, up, stand)
        if obstacle is not None:
            raise ValueError(f"Stand part #{obstacle} blocks lifting object part #{i}.")
    if not 2 <= len(studs) <= 4:
        raise ValueError(f"Found {len(studs)} retaining studs. Use 2 to 4 and tile the other bearing surfaces.")
    check_clearance(profiles, parts, split)
    return len(studs)


def check_clearance(profiles, parts, split):
    """Recheck the display at 0.4 mm spacing. Thin wedge overlaps can fall between coarse samples."""
    fine = Bodies(parts, profiles, fine=True)
    hit = next(fine.collisions(), None)
    if hit:
        i, j = hit
        raise ValueError(f"Fine mesh conflict between #{i} {parts[i].name} and #{j} {parts[j].name}.")
    stand = set(range(split))
    for i in range(split, len(parts)):
        obstacle = fine.blocker(i, (0, -1, 0), stand)
        if obstacle is not None:
            raise ValueError(f"Fine mesh obstruction lifting object part #{i} past stand part #{obstacle}.")
