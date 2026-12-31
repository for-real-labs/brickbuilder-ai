"""Check a double clip lid against the rest of the assembled model."""

from dataclasses import replace

import numpy as np

from .oriented import Body
from .parts import CLIP_AXIS, CLIP_ROTATIONS, profile, tilt_rotation
from .physical import analyze, components


def has_closed_lid(parts):
    """Recognize a level or downward-pitched double-clip hood."""
    clips = [p for p in parts if p.part == "60470a"]
    return len(clips) == 2 and all(p.matrix[2, 1] <= 0 for p in clips)


def _boxes(p):
    # Include the studs, which are usually omitted from body envelopes.
    spec = profile(p.part)
    body = Body.from_profile(p, spec)
    bodies = body.segments(p) if p.part in ("60470a", "48336", "3937", "3938", "44567b", "60471", "14417", "22890", "14418") else [body]
    if p.part == "3679":
        # Only the central pin extends through the lower half of the base.
        # Enclose the rotating pin radially to avoid sweeping a square corner
        # into the four stationary studs underneath it.
        bodies = [
            Body(p.xyz + p.matrix @ [0, 2, 0], p.matrix, np.array([17.5, 2, 17.5])),
            Body(p.xyz + p.matrix @ [0, 6, 0], p.matrix, np.array([4.4, 2, 4.4])),
        ]
    yield from bodies
    for stud in spec.studs:
        center = p.xyz + p.matrix @ (stud[:3] + 2 * stud[3:])
        yield Body(center, p.matrix, np.where(stud[3:] != 0, 2.0, 6.0))


def _check_arc(parts, moving, pairs, pivot, travel, *, refine=None):
    """Enclose each half-degree interval, including motion between samples.

    The radial speed of every point is bounded by its distance from the
    axle. Enlarge each midpoint box by that arc length in Y and Z. X is
    invariant. This is conservative, especially at curved panel edges.
    """
    steps = int(np.ceil(2 * abs(travel)))
    turns = np.array([tilt_rotation(travel * (k + 0.5) / steps) for k in range(steps)])
    shell = [(j, b) for j, p in enumerate(parts) if j not in moving for b in _boxes(p)]
    ids = np.array([j for j, _ in shell])
    lower, upper = np.array([b.box() for _, b in shell]).transpose(1, 0, 2)
    for i in moving:
        for b in _boxes(parts[i]):
            delta = b.center - pivot
            radius = np.linalg.norm((abs(delta) + abs(b.axes) @ b.half)[1:])
            margin = radius * np.radians(abs(travel) / (2 * steps))
            centers = turns @ delta + pivot
            ext = np.abs(turns @ b.axes) @ b.half + [0, margin, margin]
            lo, hi = centers - ext, centers + ext
            keep = ((lower < hi.max(0) - 1e-6) & (upper > lo.min(0) + 1e-6)).all(1)
            # A forward lid above its hinge can close flush against a fixed
            # nose. For 0..90 degrees the forward position of every such
            # point is bounded by its initial z (dy*sin + dz*cos <= dz).
            # This exact bound avoids expanding the closed edge into the nose.
            start_lo, start_hi = b.box()
            if 0 < travel <= 90 and start_hi[1] <= pivot[1] and start_lo[2] >= pivot[2]:
                keep &= lower[:, 2] < start_hi[2] - 1e-6
                # At a smooth landing plate the vertical gap can start
                # at zero too. For dy <= 0 and dz >= 0, the largest
                # dy*cos - dz*sin is at an endpoint of the quarter turn.
                dy, dz = start_hi[1] - pivot[1], start_lo[2] - pivot[2]
                t = np.radians(travel)
                bottom = pivot[1] + max(dy, dy * np.cos(t) - dz * np.sin(t))
                keep &= lower[:, 1] < bottom - 1e-6
            # Only the clip's own received bar may share its volume.
            keep &= ids != pairs.get(i, -1)
            for j in np.flatnonzero(keep):
                overlap = ((lo < upper[j] - 1e-6) & (hi > lower[j] + 1e-6)).all(1)
                if not overlap.any():
                    continue
                # Raked lamps can sit in the empty corners of their world
                # bounds. Project both boxes on each set of face normals.
                # Include the entire interval's motion in every projection.
                fixed = shell[j][1]
                axes = turns[overlap] @ b.axes
                gap = fixed.center - centers[overlap]
                rel = fixed.axes.T @ axes
                drift = np.array([0, margin, margin])
                on_fixed = abs(gap @ fixed.axes)
                span = fixed.half + abs(rel) @ b.half + drift @ abs(fixed.axes)
                possible = (on_fixed < span - 1e-6).all(1)
                local = abs(np.einsum("kji,kj->ki", axes, gap))
                span = b.half + abs(rel.transpose(0, 2, 1)) @ fixed.half
                span += abs(axes.transpose(0, 2, 1)) @ drift
                if (possible & (local < span - 1e-6).all(1)).any():
                    if refine and refine(i, int(ids[j])):
                        continue
                    raise ValueError(f"Blocked lid path between parts {i} and {ids[j]}")
    return steps


def open_lid(parts, adj, angle=None):
    """Detach only the two bar contacts to identify the complete moving group."""
    links = [set(row) for row in adj]
    pairs = {}
    for i, p in enumerate(parts):
        if p.part == "60470a":
            hosts = [
                j
                for j in links[i]
                if parts[j].part == "48336"
                and np.allclose(
                    p.xyz + p.matrix @ CLIP_AXIS, parts[j].xyz + parts[j].matrix @ CLIP_AXIS
                )
            ]
            if len(hosts) != 1:
                raise ValueError("Missing pivot bar")
            pairs[i] = hosts[0]
            links[i].remove(hosts[0])
            links[hosts[0]].remove(i)
    groups = components(links)
    moving = [set(g) for g in groups if set(pairs) <= set(g)]
    if len(pairs) != 2 or len(groups) != 2 or len(moving) != 1 or set(pairs.values()) & moving[0]:
        raise ValueError("The two clips must carry one independent lid")
    moving = moving[0]
    left, right = [parts[i] for i in pairs]
    pivot = left.xyz + left.matrix @ CLIP_AXIS
    other = right.xyz + right.matrix @ CLIP_AXIS
    if not np.allclose(pivot[1:], other[1:]) or not np.allclose(left.matrix, right.matrix):
        raise ValueError("Lid pivots must be coaxial")
    start = round(np.degrees(np.arctan2(left.matrix[2, 1], left.matrix[1, 1])))
    if angle is None:
        # Retain the standard 50° pose and give shallow hoods at least
        # 55° travel from the closed position.
        angle = max(50, start + 55) if start <= 0 else 50
    if angle not in CLIP_ROTATIONS or angle <= 0:
        raise ValueError("Choose a raised clip pose")
    if start >= angle:
        raise ValueError("The lid must start below the raised pose")
    steps = _check_arc(parts, moving, pairs, pivot, angle - start)
    pitch = tilt_rotation(angle - start)
    raised = [
        replace(p, xyz=pivot + pitch @ (p.xyz - pivot), matrix=pitch @ p.matrix)
        if i in moving
        else p
        for i, p in enumerate(parts)
    ]
    report, _, _, end = analyze(raised, planning=False)
    if not report["valid"] or adj != end:
        raise ValueError(f"Invalid raised pose {report['errors'][:2]}")
    return raised, {
        "start_deg": start,
        "end_deg": angle,
        "travel_deg": angle - start,
        "moving_parts": len(moving),
        "sweep_intervals": steps,
        "contact_graph_preserved": True,
    }
