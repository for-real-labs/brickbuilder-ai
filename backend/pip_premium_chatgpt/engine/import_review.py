"""Read-only diagnostics for CAD studies that cannot yet enter assembly planning."""

from dataclasses import replace
from functools import cache

import numpy as np

from . import contact, ldraw, parts, physical


@cache
def catalog_id(number):
    """Only accept official identity redirects backed by identical LDraw geometry."""
    target = {"3023": "3023b", "6141": "4073", "3665": "3665a", "44302": "44302a"}.get(number)
    if not target or parts.colors(number) or not parts.colors(target):
        return number
    a, b = ldraw.geometry(number), ldraw.geometry(target)
    if all(np.array_equal(getattr(a, key), getattr(b, key)) for key in ("faces", "colors", "studs")):
        return target
    return number


def _review_instance(p):
    # Studio stores six decimal places. Composing nested submodels can
    # accumulate a few units of error in the last digit of a quarter turn.
    matrix = p.matrix
    if np.isfinite(matrix).all() and np.max(np.abs(matrix)) <= 1.00001:
        nearest = matrix.round()
        if (
            np.max(np.abs(matrix - nearest)) <= 1e-5 + 1e-12
            and np.array_equal(nearest.T @ nearest, np.eye(3))
            and np.linalg.det(nearest) == 1
        ):
            matrix = nearest
    return replace(p, part=catalog_id(p.part), matrix=matrix)


def canonicalize(model):
    """Resolve identity aliases and grid rotation roundoff in a private copy."""
    return [_review_instance(p) for p in model]


def diagnose(model):
    """Collect independent issues with 1-based references. Never authorize export."""
    if not 1 <= len(model) <= 8000:
        raise ValueError("Expected 1..8000 elements")
    changes, issues, selected, indices = [], [], [], []
    for i, p in enumerate(model, 1):
        original = p.part
        p = _review_instance(p)
        number = p.part
        if number != original:
            changes.append([i, original, number])
        colors = parts.colors(number)
        if not colors:
            issues.append([i, "unmapped_part", number])
            continue
        if p.color not in colors:
            issues.append([i, "unverified_color", p.color])
        if not np.isfinite(p.xyz).all() or np.max(abs(p.xyz)) > 10000:
            issues.append([i, "out_of_bounds"])
            continue
        # CAD rounding and an unsupported assembly angle are different problems.
        r = p.matrix
        if not np.allclose(r.T @ r, np.eye(3), atol=1e-6, rtol=0) or not np.isclose(
            np.linalg.det(r), 1, atol=1e-6, rtol=0
        ):
            issues.append([i, "non_rigid_transform"])
            continue
        try:
            physical.analyze([p], planning=False)
        except ValueError as exc:
            reason = str(exc).removesuffix(" on part 0")
            issues.append([i, "isolated_input", reason])
            if reason not in ("Invalid rotation", "Invalid placement"):
                continue
        indices.append(i)
        selected.append(p)

    # A screen of surface intersections does not establish a legal joint.
    # Flexible or preassembled mates can appear here, so report candidates only.
    candidates = []
    stats = {}
    if selected:
        def record(_, i, j):
            if len(candidates) < 10000:
                candidates.append([indices[i], indices[j]])

        stats = contact.inspect(selected, set(), record)
    return {
        "assembly_verified": False,
        "parts": len(model),
        "identity_aliases": changes,
        "issues": issues,
        "screened_parts": len(selected),
        "surface_screen": stats,
        "intersection_list_limit": 10000,
        "intersections_before_joint_review": candidates,
    }
