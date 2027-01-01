"""Offer rigid section turns between known connector frames in a reviewed model."""

import hashlib
from collections import defaultdict
from dataclasses import dataclass, replace

import numpy as np

from . import articulated, section_motion
from .seated_figure import pivot


@dataclass
class Pose:
    root: int
    moving: list[int]
    fixed: set[int]
    turn: np.ndarray

    def describe(self, model, key):
        root = model[self.root]
        angle = np.degrees(np.arccos(np.clip((self.turn.trace() - 1) / 2, -1, 1)))
        tip = max(self.moving, key=lambda i: np.linalg.norm(model[i].xyz - root.xyz))
        start = model[tip].xyz
        end = root.xyz + self.turn @ (start - root.xyz)
        return (
            f'studyRotate("{key}") {root.section}, {len(self.moving)} pcs, '
            f"{angle:.1f} degrees, far end {start.round().astype(int).tolist()} "
            f"to {end.round().astype(int).tolist()}"
        )


def options(model, graph):
    # A joint can have several bearings. Cut only those edges that still
    # engage the moving root at the same center in the proposed orientation.
    turns = defaultdict(dict)
    for (host, root), fit in articulated.matches(model):
        if fit["kind"] not in {"pin", "hinge", "snap", "ball", "clip"}:
            continue
        anchor, child = model[host], model[root]
        for alt in articulated.fits(anchor.part):
            if alt["part"] != child.part or alt["kind"] != fit["kind"]:
                continue
            if not np.allclose(alt["offset"], fit["offset"], atol=1e-6, rtol=0):
                continue
            frame = anchor.matrix @ np.reshape(alt["rotation"], (3, 3))
            turn = frame @ child.matrix.T
            if np.allclose(turn, np.eye(3), atol=1e-6):
                continue
            key = tuple(int(x) for x in np.rint(turn.ravel() * 1e6))
            turns[root][key] = turn

    result = {}
    for root, choices in sorted(turns.items()):
        for key, turn in sorted(choices.items()):
            moved = replace(model[root], matrix=turn @ model[root].matrix)
            fixed = {
                i
                for i in graph[root]
                if any(articulated.matches([model[i], moved]))
                and any(articulated.matches([model[i], model[root]]))
            }
            if not fixed:
                continue
            moving = section_motion.cut(graph, root, {(root, i) for i in fixed})
            if fixed.intersection(moving) or len(moving) > len(model) // 2:
                continue
            # Reordering or adding fixtures must never retarget a saved pose.
            identity = repr((key, moving, sorted(fixed))).encode()
            token = hashlib.sha256(identity).hexdigest()[:12]
            result[f"{root + 1}-{token}"] = Pose(root, moving, fixed, turn)
    return result


def apply(model, poses, removed, shifts):
    occupied = set()
    anchors = set()
    for pose in poses:
        moving = set(pose.moving)
        if moving & (occupied | anchors) or pose.fixed & occupied:
            raise ValueError("Overlapping study rotations")
        if any(
            i + 1 in removed or model[i].section in shifts for i in moving | pose.fixed
        ):
            raise ValueError("Cannot cut or shift a rotated assembly or its bearings")
        pivot(model, pose.moving, model[pose.root].xyz.copy(), pose.turn)
        occupied.update(moving)
        anchors.update(pose.fixed)
