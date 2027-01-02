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
    """Recheck the 60° and 70° collars with aligned facets on the round handle only."""
    if clip.part == "61252" and handle.part == "26047":
        from .parts import tilt_rotation

        if not diagonal_clips([handle, clip], lambda *_: None):
            return False
        # Only the inscribed 16-sided bar is re-clocked to the nearest
        # facet of the clip bore. The supports stay at the actual angle.
        center = handle.xyz + handle.matrix @ BAR
        neutral = handle.matrix @ tilt_rotation(2.5)
        return _bar_mesh_clear(clip, handle, neutral, center - neutral @ BAR)
    if clip.part != "15712" or handle.part != "26047":
        return False
    expected = mounted(clip, 60, handle.color)
    if not np.allclose(handle.matrix, expected.matrix, atol=1e-7, rtol=0):
        return False
    if not np.allclose(handle.xyz, expected.xyz, atol=1e-6, rtol=0):
        return False
    neutral = mounted(clip, 0, handle.color)
    return _bar_mesh_clear(clip, handle, neutral.matrix, neutral.xyz)


def _bar_mesh_clear(clip, handle, matrix, xyz):
    from .contact import _checker

    faces = geometry(handle.part).faces
    radius = np.linalg.norm(faces[:, :, 1:] - BAR[1:], axis=2)
    bar = np.all((np.abs(faces[:, :, 0]) <= 4.0001) & (np.abs(radius - 4) < 0.002), axis=1)
    if bar.sum() != 32:
        return False
    # Keep both arms and the plate in the actual pose for the full mesh test.
    mesh = faces @ handle.matrix.T + handle.xyz
    mesh[bar] = faces[bar] @ matrix.T + xyz
    mesh = np.ascontiguousarray((mesh - clip.xyz) @ clip.matrix, dtype=float)
    host = np.ascontiguousarray(geometry(clip.part).faces, dtype=float)
    return not _checker()(mesh.ctypes.data, len(mesh), host.ctypes.data, len(host), 0, 0, None)


def diagonal_clips(model, issue):
    """A 61252 grips a 26047 on an upright stud at a 45-degree heading."""
    from .parts import tilt_rotation

    clips = defaultdict(list)
    axis = np.array([0, 2, -20])
    for j, p in enumerate(model):
        if p.part == "61252":
            clips[tuple(np.rint(p.xyz + p.matrix @ axis))].append(j)
    pairs = {}
    for i, p in enumerate(model):
        if p.part != "26047" or not np.array_equal(p.matrix[:, 1], [0, 1, 0]):
            continue
        if abs(abs(p.matrix[0, 0]) - 2**-0.5) > 1e-7:
            continue
        center = p.xyz + p.matrix @ BAR
        for j in clips.get(tuple(np.rint(center)), ()):
            clip = model[j]
            if np.max(abs(clip.xyz + clip.matrix @ axis - center)) > 1e-6:
                continue
            if not np.allclose(clip.matrix, p.matrix @ tilt_rotation(70), rtol=0, atol=1e-7):
                continue
            if j in pairs or i in pairs.values():
                issue("duplicate_clip_hinge", i, j)
                continue
            pairs[j] = i
    return pairs


def wall_lanterns(model):
    """Resolve a 48729b stem in an open wall stud and its hanging lantern."""
    from . import hollow_studs, mechanical
    from .contact import contact

    poses = {}
    for i, p in enumerate(model):
        if p.part in {"48729b", "37776", "3062b"}:
            poses[p.part, tuple(p.xyz), tuple(p.matrix.flat)] = i
    result = {}
    for i, p in enumerate(model):
        if p.part != "87087" or not np.array_equal(p.matrix[:, 1], [0, 1, 0]):
            continue
        # The shaft ends five units inside the wall face. The lantern's
        # handle runs through the clip center, perpendicular to the stem.
        center = p.xyz + p.matrix @ [0, 10, -36]
        arm = p.matrix @ np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]])
        clip = poses.get(("48729b", tuple(center), tuple(arm.flat)))
        lamp = poses.get(("37776", tuple(center), tuple(p.matrix.flat)))
        glass = poses.get(("3062b", tuple(center + [0, 22, 0]), tuple(p.matrix.flat)))
        if None in (clip, lamp, glass):
            continue
        if mechanical.mesh_digest(p.part) != hollow_studs.MESHES[p.part]:
            continue
        # Registered mechanical profiles pin the glass and clip meshes.
        # Only the snap-fit of the handle into the elastic jaws is internal.
        if contact(model[clip], p) or contact(model[clip], p, -arm[:, 1]):
            continue
        if contact(model[glass], model[lamp]) or contact(model[glass], model[lamp], (0, 1, 0)):
            continue
        if not _clear_lantern_body(model[lamp], model[clip]):
            continue
        result[i] = (clip, lamp, glass)
    return result


def _clear_lantern_body(lamp, clip):
    """Recheck everything outside the 8 LDU bar captured by the clip jaws."""
    from .contact import _checker

    faces = geometry(lamp.part).faces
    radius = np.linalg.norm(faces[:, :, 1:], axis=2)
    bar = np.all((radius < 4.002) & (abs(faces[:, :, 0]) <= 5.751), axis=1)
    if bar.sum() != 64:
        return False
    body = np.ascontiguousarray(faces[~bar] @ lamp.matrix.T + lamp.xyz, dtype=float)
    jaw = np.ascontiguousarray(geometry(clip.part).faces @ clip.matrix.T + clip.xyz, dtype=float)
    return not _checker()(body.ctypes.data, len(body), jaw.ctypes.data, len(jaw), 0, 0, None)
