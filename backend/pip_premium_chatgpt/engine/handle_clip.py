"""Measured single clip and round handle joint, as in Water's Edge steps 155–159."""

from collections import defaultdict

import numpy as np

from .ldraw import Instance, geometry
from .parts import ROOF_ROTATIONS, rotation

# 15712 grips along Z. The 26047 handle runs along local X, 2 LDU below
# the stud plane. Restrict clocking to mesh-verified positions.
CLIP = np.array([0, -6, 0])
BAR = np.array([0, 2, -20])
ANGLES = (-45, -22.5, 0, 22.5, 45, 60)


def mounted(clip, degrees, color):
    if clip.part != "15712" or degrees not in ANGLES:
        raise ValueError("Unsupported handle joint")
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    frame = clip.matrix @ np.array([[0, c, s], [0, s, -c], [-1, 0, 0]])
    center = clip.xyz + clip.matrix @ CLIP
    return Instance("26047", color, center - frame @ BAR, frame, clip.section)


def clip_frame(matrix):
    """Upright clips or clips on a verified, pitched stud plane."""
    if np.array_equal(matrix[:, 1], [0, 1, 0]) and np.array_equal(matrix, matrix.round()):
        return True
    return any(
        np.max(abs(matrix - frame @ rotation(turn))) < 1e-7
        for frame in ROOF_ROTATIONS.values()
        for turn in ("L", "R")
    )


def joints(model, issue):
    """Return exact seated pairs. The spatial index alone never grants a fit."""
    clips = defaultdict(list)
    for i, p in enumerate(model):
        if p.part == "15712" and clip_frame(p.matrix):
            clips[tuple(np.rint(p.xyz + p.matrix @ CLIP))].append(i)
    occupied = set()
    pairs = {}
    for j, p in enumerate(model):
        if p.part != "26047":
            continue
        center = p.xyz + p.matrix @ BAR
        for i in clips.get(tuple(np.rint(center)), ()):
            clip = model[i]
            if np.max(abs(center - clip.xyz - clip.matrix @ CLIP)) > 1e-6:
                continue
            if not any(
                np.max(abs(p.matrix - mounted(clip, angle, p.color).matrix)) < 1e-7
                for angle in ANGLES
            ):
                continue
            if i in occupied or j in pairs:
                issue("duplicate_clip_hinge", i, j)
                continue
            occupied.add(i)
            pairs[j] = i
    return pairs


def seated_bar_clear(clip, handle):
    """Recheck the 60° collar with aligned facets on the round handle only."""
    from .contact import _checker

    if clip.part != "15712" or handle.part != "26047":
        return False
    expected = mounted(clip, 60, handle.color)
    if not np.allclose(handle.matrix, expected.matrix, atol=1e-7, rtol=0):
        return False
    if not np.allclose(handle.xyz, expected.xyz, atol=1e-6, rtol=0):
        return False
    faces = geometry(handle.part).faces
    radius = np.linalg.norm(faces[:, :, 1:] - BAR[1:], axis=2)
    bar = np.all((np.abs(faces[:, :, 0]) <= 4.0001) & (np.abs(radius - 4) < 0.002), axis=1)
    if bar.sum() != 32:
        return False
    # Keep both arms and the plate in the actual pose for the full mesh test.
    mesh = faces @ handle.matrix.T + handle.xyz
    neutral = mounted(clip, 0, handle.color)
    mesh[bar] = faces[bar] @ neutral.matrix.T + neutral.xyz
    mesh = np.ascontiguousarray((mesh - clip.xyz) @ clip.matrix, dtype=float)
    host = np.ascontiguousarray(geometry(clip.part).faces, dtype=float)
    return not _checker()(mesh.ctypes.data, len(mesh), host.ctypes.data, len(host), 0, 0, None)
