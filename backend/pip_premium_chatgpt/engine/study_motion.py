"""Edit connected subassemblies at measured joints and separable courses."""

from collections import Counter
from dataclasses import replace

import numpy as np

from . import parts, physical


def pivots(model, report, graph):
    """Find independent moving branches, grouping coaxial pairs by connectivity."""
    locks = {
        leaf: host
        for leaf, host in report["joint_pairs"]
        if model[leaf].part == "44567b"
    }
    if not locks:
        return
    adj = [set(row) for row in graph]
    for leaf, host in locks.items():
        adj[leaf].discard(host)
        adj[host].discard(leaf)
    for component in physical.components(adj):
        branch = set(component)
        leaves = branch & locks.keys()
        if not leaves or branch.intersection(locks.values()):
            continue
        hosts = {locks[i] for i in leaves}
        anchor = min(hosts)
        if not all(
            np.allclose(model[i].xyz[1:], model[anchor].xyz[1:], atol=1e-6, rtol=0)
            for i in hosts
        ):
            continue
        levels = [leaves]
        seen = set(leaves)
        while seen != branch:
            step = set().union(*(adj[i] for i in levels[-1])) - seen
            if not step:
                break
            levels.append(step)
            seen.update(step)
        yield anchor + 1, hosts, levels


def moving_branch(model, anchor):
    report, _, _, graph = physical.analyze(model)
    for key, hosts, levels in pivots(model, report, graph):
        if key == anchor:
            return hosts, levels
    raise ValueError(f"Missing independent locking hinge at {anchor}")


def alternate(model, anchor):
    """Rotate the entire moving component about the real shared pin line."""
    hosts, levels = moving_branch(model, anchor)
    host = model[anchor - 1]
    leaf = next(
        (model[i] for i in levels[0] if abs(model[i].xyz[0] - host.xyz[0]) < 1e-5), None
    )
    if leaf is None:
        raise ValueError("Unknown hinge mate")
    angle = next(
        a
        for a in parts.HINGE_PITCHES
        if np.allclose(parts.locking_leaf(host, a).matrix, leaf.matrix)
    )
    target = next(a for a in parts.HINGE_PITCHES if a != angle)
    rotation = parts.locking_leaf(host, target).matrix @ leaf.matrix.T
    origin = host.xyz + parts.HINGE_AXIS
    affected = set.union(*levels)
    if len(affected) <= len(hosts):
        raise ValueError("Hinge has no attached payload")
    posed = [
        replace(p, xyz=origin + rotation @ (p.xyz - origin), matrix=rotation @ p.matrix)
        if i in affected
        else p
        for i, p in enumerate(model)
    ]
    return posed, {
        "anchor": anchor, "hinges": len(hosts), "moving": len(affected), "degrees": [angle, target]
    }


def profile_cut(model, graph, label, y):
    """Find a complete one-brick course separating an upper module from a base."""
    cut = {
        i
        for i, p in enumerate(model)
        if p.section == label
        and p.xyz[1] == y
        and p.part in parts.RECT["brick"]
        and p.matrix[1, 1] == 1
    }
    if len(cut) < 2:
        return None
    sides = physical.components(
        [set(row) - cut if i not in cut else set() for i, row in enumerate(graph)]
    )
    groups = [set(c) for c in sides if not cut.intersection(c)]
    if len(groups) != 2:
        return None
    upper, lower = sorted(groups, key=lambda c: min(model[i].xyz[1] for i in c))
    if min(len(upper), len(lower)) < len(model) * 0.12:
        return None
    return cut, upper


def move(model, upper, delta):
    return [
        replace(p, xyz=p.xyz + delta) if i in upper else p for i, p in enumerate(model)
    ]


def profile_options(model, graph):
    courses = Counter(
        (p.section, int(p.xyz[1]))
        for p in model
        if p.part in parts.RECT["brick"] and p.matrix[1, 1] == 1
    )
    tried = 0
    for (label, y), count in courses.most_common():
        if label == "Main" or count < 2:
            continue
        result = profile_cut(model, graph, label, y)
        if not result:
            continue
        cut, upper = result
        # Favor a cut within the section over shifting its entire outline.
        if not any(
            model[i].section == label and i not in upper | cut
            for i in range(len(model))
        ):
            continue
        tried += 1
        for dz in (40, 20, -20):
            shifted = move(model, upper, [0, 24, dz])
            report = physical.analyze(
                [p for i, p in enumerate(shifted) if i not in cut]
            )[0]
            if report["exportable"] and report["assembly"]["replay_verified"]:
                yield f'studyProfile("{label}",{y},{dz}) removes {len(cut)} internal bricks, lowers the top by 24 and offsets it by Z {dz}.'
                break
        if tried >= 2:
            break


def guidance(model, report, graph):
    instructions = []
    for key, hosts, levels in pivots(model, report, graph):
        if len(levels) < 3:
            continue
        region = model[key - 1].section
        center = model[key - 1].xyz.astype(int).tolist()
        support = sorted({j + 1 for i in hosts for j in graph[i] if j not in levels[0]})
        instructions.append(
            f"Joint {key} in {region} at {center}, preserve supports {support}. Moving levels: "
            + str([sorted(i + 1 for i in level) for level in levels])
        )
    if not instructions:
        return ""
    outlines = list(profile_options(model, graph))
    return (
        """Retain working articulation. For each listed moving group use studyPivot(anchor,depth,color) to preserve its hinge pairs. Depth 0 keeps the full extension. Depth 2 trims to a short articulated tuft, retaining levels 0 through 2. Color applies only to the retained moving parts when stocked. Never delete these joints or substitute a rigid assembly. If the body is raised, use studyShift on the hinged section by the SAME amount. Do not use replace on this section. Do not remove its supports. New shape comes from relocating joints and trimming or recoloring the moving sweep. Both locking angles are checked.
"""
        + "\n".join(instructions)
        + (
            "\nFor a different species, actively change the torso proportions. Choose ONE of these tested course substitutions when appropriate. Use the given coordinates for all your other edits. This transformation runs last on the joined upper module including additions. Keep this course intact until then.\n"
            + "\n".join(outlines)
            if outlines
            else ""
        )
    )
