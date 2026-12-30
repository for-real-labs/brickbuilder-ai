"""Resolve clashes by nudging isolated branches around their existing stud axes."""

from time import monotonic

from .fit import pivot_groups, turn
from .surfaces import crossings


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
        for angle in (2, -2, 4, -4, 6, -6, 9, -9, 12, -12):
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
