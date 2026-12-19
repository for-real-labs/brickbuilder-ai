"""Plan a deck on the bench when building it in place would trap its underside."""

from dataclasses import replace

from .kit import Build
from .sequence import NoSequence, Plan


def _section(planner, build, boxes, contacts, fits, members):
    indices = sorted(members)
    local = {original: i for i, original in enumerate(indices)}
    section = Build([build.placements[i] for i in indices],
                    [(local[a], local[b], note) for a, b, note in build.links if a in local and b in local])
    studs = [replace(c, stud=local[c.stud], receiver=local[c.receiver])
             for c in contacts if c.stud in local and c.receiver in local]
    joints = {(local[a], local[b]) for a, b in fits if a in local and b in local}
    plan = planner.plan(section, studs, {local[i]: boxes[i] for i in indices}, joints)
    return replace(plan, order=tuple(indices[i] for i in plan.order))


def turntable_plan(planner, build, boxes, contacts, fits):
    """Only detach panels joined exclusively to an upright turntable top from above."""
    parts = build.placements
    tops = {i for a, b in fits for i, j in ((a, b), (b, a))
            if parts[i].part == "3679" and parts[j].part == "3680" and parts[i].matrix[4] == 1}
    if not tops or len(tops) > 8 or len(boxes) != len(parts) or not all(boxes.values()):
        return None
    seats = {(c.stud, c.receiver) for c in contacts if c.stud in tops and c.axis[1] < -0.99999}
    # The top, its bearing and all of the lower structure stay in the main model.
    edges = {(c.stud, c.receiver) for c in contacts} - seats
    edges.update(fits)
    edges.update((a, b) for a, b, _ in build.links if (a, b) not in seats and (b, a) not in seats)
    neighbors = [set() for _ in parts]
    for a, b in edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    panels = []
    remaining = set(range(len(parts)))
    for top in sorted(tops):
        anchors = {j for i, j in seats if i == top}
        if not anchors:
            return None
        panel = set()
        queue = [min(anchors)]
        while queue:
            i = queue.pop()
            if i not in panel:
                panel.add(i)
                queue.extend(neighbors[i] - panel)
        if not anchors <= panel or panel & tops or not panel < remaining:
            return None
        # A single pivot must be the only joint across the cut.
        if any(i != top and j in panel for i, j in seats):
            return None
        remaining -= panel
        panels.append(panel)
    # Check the complete downward insertion, including previously installed panels.
    fixed = set(remaining)
    for panel in panels:
        bottom = max(box[4] for i in panel for box in boxes[i])
        obstacles = {i for i in fixed if any(box[1] < bottom - 1e-6 for box in boxes[i])}
        if any(not planner._clear_below(i, panel, boxes) for i in obstacles):
            return None
        fixed.update(panel)
    try:
        base, *leaves = [_section(planner, build, boxes, contacts, fits, group)
                         for group in [remaining, *panels]]
    except NoSequence:
        return None
    order, steps = list(base.order), list(base.steps)
    for leaf in leaves:
        offset = steps[-1]
        order.extend(leaf.order)
        steps.extend(offset + step for step in leaf.steps)
    return Plan(tuple(order), tuple(steps), base.together, panels=tuple(leaves))
