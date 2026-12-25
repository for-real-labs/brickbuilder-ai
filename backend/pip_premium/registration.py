"""Try one conservative alignment of loose details before returning to the builder."""

from collections import Counter
from dataclasses import replace
from math import isfinite


def _best_seat(options):
    # Count even distant alternatives. A seat on the wrong stud can be closer
    # than the intended one, particularly when adjacent surfaces differ in height.
    support = Counter()
    for option in options:
        support[tuple(map(float, option["shift"]))] += option["aligned"]
    ranked = support.most_common(2)
    if not ranked or (len(ranked) == 2 and ranked[0][1] == ranked[1][1]):
        return None
    shift, _ = ranked[0]
    distance = sum(value * value for value in shift)
    # Allow one plate and the validator's rounding to 0.001 LDU.
    return shift if isfinite(distance) and 0 < distance <= 8.001**2 else None


def register(parts, repairs):
    """Return a rigid trial and a log of 0-based edits. All normal checks still have to run."""
    fixed, *loose = repairs["groups"]
    if repairs["conflicts"] or repairs["locked"] or not 1 <= len(loose) <= 3:
        return None
    if sum(map(len, loose)) > min(12, len(fixed) // 2) or any(len(group) > 6 for group in loose):
        return None
    changes = {}
    for k, group in enumerate(loose, 1):
        shift = _best_seat(repairs["translations"].get(k, []))
        if shift is None:
            return None
        changes.update(dict.fromkeys(group, shift))
    trial = list(parts)
    for i, shift in changes.items():
        trial[i] = replace(parts[i], xyz=parts[i].xyz + shift)
    return trial, changes
