"""Continuous translation of LDraw surfaces along the one or two legs of a guide motion."""

from functools import lru_cache

import numpy as np
from numba import njit

from .ldraw import LDrawError
from .sequence import NoSequence
from .surface_columns import depth_interval

# Resolve projected overlaps wider than 0.04 mm on independently faceted LDraw surfaces.
EDGE_PLAY = 0.1
DEPTH_PLAY = 0.005


@njit(cache=True)
def _hit(faces, low, high, fixed, lower, upper, normals, offset, start, stop):
    for i in range(len(faces)):
        lo = low[i] + offset
        hi = high[i] + offset
        for j in range(len(fixed)):
            if lower[j, 0] >= hi[0]:
                break  # fixed faces are sorted by left edge
            if (
                upper[j, 0] <= lo[0]
                or upper[j, 1] <= lo[1]
                or lower[j, 1] >= hi[1]
                or upper[j, 2] - lo[2] <= start
                or lower[j, 2] - hi[2] >= stop
            ):
                continue
            near, far = depth_interval(faces[i] + offset, fixed[j], normals[j], EDGE_PLAY)
            if -near > start and -far < stop:
                return True
    return False


class GuideReach:
    def __init__(self, library, placements, connectors, contacts=()):
        self.stud_pairs = {tuple(sorted((c.stud, c.receiver))) for c in contacts}
        self.connectors = connectors
        from .examples.vehicle_joints import reviewed_paths
        self.original = reviewed_paths(placements)
        self.pairs_checked = 0
        self.library = library
        self.placements = placements
        self.origins = np.asarray([p.position for p in placements])
        self.project = lru_cache(maxsize=128)(self._project)
        self.frames = lru_cache(maxsize=48)(self._frame)
        self.bounds = lru_cache(maxsize=24)(self._project_bounds)
        local = {}
        centres, radii = [], []
        for p in placements:
            if p.part not in local:
                try:
                    triangles = library.complete_surface(p.part)
                except LDrawError as exc:
                    raise NoSequence(str(exc)) from exc
                if not 0 < len(triangles) <= 30000 or not np.isfinite(triangles).all():
                    raise NoSequence(f"Missing or oversized motion geometry for {p.part}")
                low, high = triangles.min(axis=(0, 1)), triangles.max(axis=(0, 1))
                local[p.part] = (low + high) / 2, (high - low) / 2
            turn = np.reshape(p.matrix, (3, 3))
            centre, half = local[p.part]
            centres.append(turn @ centre + p.position)
            radii.append(abs(turn) @ half)
        self.centres, self.radii = np.array(centres), np.array(radii)

    @staticmethod
    def _frame(direction):
        normal = np.asarray(direction, dtype=float)
        normal /= np.linalg.norm(normal)
        u = np.cross(normal, np.eye(3)[np.argmin(abs(normal))])
        u /= np.linalg.norm(u)
        return np.column_stack((u, np.cross(normal, u), normal))

    def _project_bounds(self, direction):
        frame = self.frames(direction)
        centres = self.centres @ frame
        extent = self.radii @ abs(frame)
        return centres - extent, centres + extent

    def _project(self, part, matrix, direction, compress=()):
        frame = self.frames(direction)
        local = self.library.complete_surface(part)
        if compress:
            local = local.copy()
            for base, axis, span, radius in compress:
                axis = np.asarray(axis)
                delta = local - base
                along = delta @ axis
                across = delta - along[..., None] * axis
                distance = np.linalg.norm(across, axis=2)
                inside = (abs(along) <= span / 2 + 0.2) & (distance <= radius)
                scale = np.maximum(0, 1 - 5.75 / np.maximum(distance, 1e-9))
                local -= across * (inside * scale)[..., None]
        triangles = local @ (np.reshape(matrix, (3, 3)).T @ frame)
        normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        keep = abs(normals[:, 2]) > np.linalg.norm(normals, axis=1) * 1e-8
        triangles, normals = triangles[keep], normals[keep]
        low, high = triangles.min(axis=1), triangles.max(axis=1)
        order = np.argsort(low[:, 0])
        return triangles[order], low[order], high[order], normals[order]

    def tyre_on_rim(self, index, rim_index, motion=None):
        from .examples.vehicle_joints import reviewed_pair
        if motion and reviewed_pair(self.original, index, rim_index, motion):
            return True
        from .helpers.cars import STYLES

        rim, tyre = self.placements[rim_index], self.placements[index]
        frame = np.reshape(rim.matrix, (3, 3))
        tyre_axis = np.reshape(tyre.matrix, (3, 3))[:, 2]
        offset = frame.T @ np.subtract(tyre.position, rim.position)
        return abs(frame[:, 2] @ tyre_axis) > 0.999 and any(
            (style.wheel.rim, style.wheel.tyre) == (rim.part, tyre.part)
            and np.linalg.norm(offset - style.wheel.tyre_offset) < 0.25
            for style in STYLES.values()
        )

    def obstacle(self, members, fixed, motion, neighbors):
        from .examples.vehicle_joints import reviewed_pair
        outward = tuple(-v for v in motion.direction)
        stop = motion.distance if motion.approach else np.inf
        legs = [(outward, np.zeros(3), stop)]
        if motion.approach:
            legs.append((motion.approach, np.asarray(outward) * stop, np.inf))
        indices = np.asarray(sorted(fixed))
        for leg, (direction, shift, end) in enumerate(legs):
            frame = self.frames(direction)
            low, high = self.bounds(direction)
            offset = shift @ frame
            for i in members:
                lo, hi = low[i] + offset, high[i] + offset
                mask = (
                    (high[indices, :2] > lo[:2]).all(axis=1)
                    & (low[indices, :2] < hi[:2]).all(axis=1)
                    & (high[indices, 2] > lo[2] + DEPTH_PLAY)
                    & (low[indices, 2] < hi[2] + end)
                )
                for j in indices[mask]:
                    if reviewed_pair(self.original, i, j, motion):
                        continue
                    p, q = self.placements[i], self.placements[j]
                    mating = not leg and j in neighbors[i]
                    start = self.mating_travel(i, j, direction) if mating else DEPTH_PLAY
                    if start >= end:
                        continue
                    self.pairs_checked += 1
                    if self.pairs_checked > 80_000:
                        raise NoSequence("The supplied approach paths exceed the surface review budget")
                    own = self.project(p.part, p.matrix, direction)
                    other = self.project(q.part, q.matrix, direction)
                    if len(own[0]) * len(other[0]) > 32_000_000:
                        raise NoSequence("The parts on this approach exceed the surface review budget", (i, j))
                    translation = (self.origins[i] - self.origins[j] + shift) @ frame
                    if not _hit(*own[:3], *other, translation, start, end - DEPTH_PLAY):
                        continue
                    if mating:
                        male_i = self.shanks(i, j, direction)
                        male_j = self.shanks(j, i, direction)
                        if male_i or male_j:
                            own = self.project(p.part, p.matrix, direction, male_i)
                            other = self.project(q.part, q.matrix, direction, male_j)
                            if not _hit(*own[:3], *other, translation, start, end - DEPTH_PLAY):
                                continue
                    return int(j)
        return None

    def mating_travel(self, i, j, direction):
        pair = (min(i, j), max(i, j))
        names = {self.placements[i].part, self.placements[j].part}
        # The spindle ball seats along the cup axis through the grooved lip.
        if names == {"32494", "92906"} and pair in self.connectors.joints:
            cup = i if self.placements[i].part == "92906" else j
            axis = np.reshape(self.placements[cup].matrix, (3, 3))[:, 2]
            if (1 if cup != i else -1) * np.dot(axis, direction) > 0.999:
                return 12.05
        if pair in self.stud_pairs:
            return 4.05  # standard stud height
        return 2.05 if self.shanks(i, j, direction) or self.shanks(j, i, direction) else DEPTH_PLAY

    def shanks(self, i, j, direction):
        """Compress only an aligned, seated pin/axle shank. Keep its housing and collars."""
        p = self.placements[i]
        turn = np.reshape(p.matrix, (3, 3))
        other = self.placements[j]
        other_turn = np.reshape(other.matrix, (3, 3))
        holes = [(other_turn @ h.base + other.position, other_turn @ h.axis)
                 for h in self.library.cylinders(other.part) if h.inside and 5.5 <= h.radius <= 7]
        holes.extend((other_turn @ h.position + other.position, other_turn @ h.axis)
                     for h in self.library.ports(other.part) if h.kind.endswith("_hole"))
        spans = []
        for port in self.library.ports(p.part):
            if port.kind != "axle" or port.length < 5:
                continue
            axis = turn @ port.axis
            if abs(axis @ direction) < 0.999:
                continue
            origin = turn @ port.position + p.position
            if any(abs(axis @ bore) > 0.999 and np.linalg.norm(np.cross(base - origin, axis)) < 0.5
                   for base, bore in holes):
                centre = port.position + np.asarray(port.axis) * (port.length / 2)
                spans.append((tuple(centre), port.axis, port.length, 6.15))
        return tuple(spans)
