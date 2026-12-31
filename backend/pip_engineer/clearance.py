"""Resolve clashes by nudging isolated branches around their existing stud axes."""

from time import monotonic

import numpy as np

from .fit import pivot_groups, turn
from .surfaces import crossings


def alignments(parts, pivot, group):
    """Include exact grid alignment when a rotated corner grazes a neighbor."""
    base = parts[pivot].matrix
    for i in sorted(group):
        local = base.T @ parts[i].matrix
        if abs(local[1, 1]) < 0.999:
            continue
        correction = (np.degrees(np.arctan2(local[2, 0], local[0, 0])) + 45) % 90 - 45
        if 0.01 < abs(correction) <= 12.001:
            yield float(correction)
        return


def adjust(parts, pairs, hits, seconds=5):
    """Only move a branch that eliminates all of its own intersections."""
    if not 1 <= len(hits) <= 6:
        return None
    deadline = monotonic() + seconds
    groups = sorted(
        pivot_groups(parts, pairs, minimum=1), key=lambda item: len(item[1])
    )
    pending = [tuple(hit) for hit in hits]
    for pivot, group in groups:
        relevant = [(a, b) for a, b in pending if (a in group) != (b in group)]
        if not relevant:
            continue
        for angle in (
            *alignments(parts, pivot, group),
            2,
            -2,
            4,
            -4,
            6,
            -6,
            9,
            -9,
            12,
            -12,
        ):
            if monotonic() >= deadline:
                return None
            trial = turn(parts, pivot, group, angle)
            if next(crossings(trial, group), None) is None:
                parts = trial
                pending = [pair for pair in pending if pair not in relevant]
                if not pending:
                    return parts
                break
    return None


def leaf_sockets(parts, hits, allowed):
    """Try the smaller listed plant under an adjacent single-stud cap."""
    from dataclasses import replace

    if not allowed or "2682a" not in allowed or len(hits) > 8:
        return None
    trial = list(parts)
    for a, b in hits:
        if parts[a].part == "3024":
            a, b = b, a
        leaf, stud = parts[a], parts[b]
        if leaf.part not in ("30093", "2682a") or stud.part != "3024":
            return None
        offset = stud.matrix.T @ (leaf.xyz - stud.xyz)
        if max(abs(offset[0]), abs(offset[2])) > 1 or abs(offset[1] + 8) > 1:
            return None
        cap = parts[a - 1]
        if (
            not a
            or cap.part != "3024"
            or cap.section != leaf.section
            or np.linalg.norm(cap.xyz - stud.xyz) > 20.01
        ):
            return None
        trial[a] = replace(leaf, part="2682a", xyz=cap.xyz.copy())
        trial[a - 1] = replace(cap, xyz=cap.xyz + cap.matrix @ np.array([0, -8, 0]))
    return trial
