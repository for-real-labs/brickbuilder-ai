"""Conservative clearance for rotors with known central axle seats."""

import numpy as np

from ..assembly.wheels import axle_fit
from ..geometry import boxes

ROTORS = {"6041.dat", "41530.dat"}


def require_rotor_clearance(studio, parts):
    """Test the full swept cylinder in the installed frame, including later modules.

    This overestimates the occupied region near the tips. It is independent
    of the two static collision grids and never suppresses their findings.
    """
    rotors = {i: p for i, p in enumerate(parts) if p.name in ROTORS}
    if not rotors:
        return
    fixed = [p for p in parts if p.name not in ROTORS]
    if not fixed:
        raise ValueError("Rotor needs a shaft and support.")
    floor = boxes(studio.lib, fixed)[:, 1, 1].max()
    bounds = boxes(studio.lib, parts)
    centers = bounds.mean(axis=1)
    half = (bounds[:, 1] - bounds[:, 0]) / 2
    reaches = {}
    for i, blade in rotors.items():
        axis = blade.rotation[:, 2]
        if blade.name not in reaches:
            vertices = studio.lib.mesh(blade.name)[0].reshape(-1, 3)
            reaches[blade.name] = (
                np.max(np.linalg.norm(vertices[:, :2], axis=1)),
                np.max(abs(vertices[:, 2])),
            )
        radius, length = reaches[blade.name]
        # Adjacent rotors also need their entire swept envelopes. A
        # parked pair can otherwise miss a collision between moving tips.
        centers[i] = blade.xyz
        half[i] = radius * np.linalg.norm(blade.rotation[:, :2], axis=1) + length * abs(axis)
        if centers[i, 1] + half[i, 1] >= floor:
            raise ValueError(f"{blade.name} cannot turn clear of the supporting surface.")
    for blade in rotors.values():
        radius, length = reaches[blade.name]
        # Project conservative bounding boxes onto the shaft axis and
        # the perpendicular plane, regardless of installed orientation.
        local = (centers - blade.xyz) @ blade.rotation
        gaps = np.maximum(abs(local) - half @ abs(blade.rotation), 0)
        intrusions = (gaps[:, 2] <= length) & (np.linalg.norm(gaps[:, :2], axis=1) <= radius)
        shafts = 0
        for i in np.flatnonzero(intrusions):
            p = parts[i]
            if p is blade:
                continue
            if axle_fit(p, blade, gears=True):
                shafts += 1
            else:
                raise ValueError(f"{p.name} obstructs the turning clearance of {blade.name}.")
        if shafts != 1:
            raise ValueError(f"{blade.name} needs a single fully engaged axle.")
