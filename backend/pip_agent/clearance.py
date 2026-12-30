"""Try to separate a coarse overlap using the complete LDraw surfaces, including studs.

Clip complete faces to columns and intersect their depth bounds in three directions.
When bounds remain, check whether one surface lies in front on every shared ray.
A matched stud may occupy its authored socket. All other surfaces remain in the test.
"""

from __future__ import annotations

from functools import lru_cache

import networkx as nx
import numpy as np
from scipy.spatial import ConvexHull, QhullError

from .ldraw import LDrawError
from .shape import PLATE
from .surface_columns import clipped_columns, ordered_surfaces
from .vehicle import _bore_radius

MAX_TRIANGLES = 12_000
MAX_CUTS = 28
SEAM_PRECISION = 0.01  # LDU, for matching rounded edges in independently drawn LDraw primitives


def _split_seams(points, boundary, precision=SEAM_PRECISION):
    # Adjacent LDraw faces can represent the very same edge as one long edge and
    # two short edges. Split at vertices on the segment within the drawing precision.
    if not 0 < len(boundary) <= 1800:
        return boundary
    vertices = np.unique(boundary)
    segments = []
    for a, b in boundary:
        vector = points[b] - points[a]
        delta = points[vertices] - points[a]
        along = delta @ vector
        length = np.linalg.norm(vector)
        side = np.linalg.norm(np.cross(delta, vector), axis=1)
        between = (
            (along > precision * length) & (along < length * (length - precision)) & (side <= precision * length)
        )
        middle = vertices[between][np.argsort(along[between])]
        line = [a, *middle, b]
        segments.extend(zip(line, line[1:]))
    edges, counts = np.unique(np.sort(segments, axis=1), axis=0, return_counts=True)
    return edges[counts % 2 == 1]


def _box_faces(low, high):
    vertices = np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return vertices[[[a, b, c] for a, b, c, d in faces] + [[a, c, d] for a, b, c, d in faces]]


def _envelope(triangles, precision=SEAM_PRECISION):
    if not len(triangles) or not np.isfinite(triangles).all():
        return None
    lower, upper = triangles.min(axis=1), triangles.max(axis=1)
    outer = lower.min(axis=0, keepdims=True), upper.max(axis=0, keepdims=True)
    if np.any(outer[0] >= outer[1]):
        return None
    if len(triangles) > MAX_TRIANGLES:
        return _box_faces(outer[0][0], outer[1][0])
    # Weld numerical seams for topology only. Keep the original surface coordinates.
    vertices = triangles.reshape(-1, 3)
    points, ids = np.unique(np.rint(vertices / precision) * precision, axis=0, return_inverse=True)
    faces = ids.reshape(-1, 3)
    edges = np.concatenate([faces[:, (0, 1)], faces[:, (1, 2)], faces[:, (2, 0)]])
    edges, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    boundary = edges[(counts % 2 == 1) & (edges[:, 0] != edges[:, 1])]
    boundary = _split_seams(points, boundary, precision)
    if not len(boundary):
        return triangles
    # Two contours touching at one vertex do not bound a common opening. Cap
    # each contour separately. A convex cap contains all triangulations of it.
    caps = []
    for vertices in nx.biconnected_components(nx.from_edgelist(boundary)):
        patch = points[list(vertices)]
        if len(patch) < 3:
            continue
        if len(patch) == 3:
            caps.append(patch[None, :, :])
            continue
        try:
            _, singular, axes = np.linalg.svd(patch - patch[0], full_matrices=False)
            if singular[-1] > 1e-8:
                caps.append(patch[ConvexHull(patch).simplices])
            elif singular[1] > 1e-8:
                face = patch[ConvexHull((patch - patch[0]) @ axes[:2].T).vertices]
                caps.append(np.stack([np.broadcast_to(face[0], face[1:-1].shape), face[1:-1], face[2:]], axis=1))
        except QhullError:
            caps.append(_box_faces(patch.min(axis=0), patch.max(axis=0)))
    return np.concatenate([triangles, *caps])


def _separate(a, b):
    first, second = (a.min(axis=1), a.max(axis=1)), (b.min(axis=1), b.max(axis=1))
    lower = np.maximum(first[0].min(axis=0), second[0].min(axis=0))
    upper = np.minimum(first[1].max(axis=0), second[1].max(axis=0))
    if np.any(lower >= upper):
        return True
    cuts = []
    for axis, (start, end) in enumerate(zip(lower, upper)):
        coords = np.concatenate([array[:, axis] for array in (*first, *second)])
        values, counts = np.unique(coords[(coords > start) & (coords < end)], return_counts=True)
        common = values[np.argsort(-counts, kind="stable")[:MAX_CUTS]]
        cuts.append(np.sort(np.r_[start, common, end]))
    possible = np.ones(tuple(len(c) - 1 for c in cuts), dtype=bool)
    for axes in ((0, 2, 1), (1, 2, 0), (0, 1, 2)):
        near, far = clipped_columns(np.ascontiguousarray(a[:, :, list(axes)]), cuts[axes[0]], cuts[axes[1]])
        other_near, other_far = clipped_columns(
            np.ascontiguousarray(b[:, :, list(axes)]), cuts[axes[0]], cuts[axes[1]]
        )
        depth = cuts[axes[2]]
        start = np.maximum(np.maximum(near, other_near)[:, :, None], depth[:-1])
        end = np.minimum(np.minimum(far, other_far)[:, :, None], depth[1:])
        possible &= np.transpose(end > start, np.argsort(axes))
        if not possible.any():
            return True
    return False


def _in_open_corner(faces, other):
    """An unbounded right-angle notch can disappear when open seams are capped.

    Each triangle of the bracket must stay entirely on the outside of at least
    one of three perpendicular planes bounding the other part. The open octant
    then reaches infinity without crossing any surface, ruling out containment.
    """
    if not len(faces) or not len(other):
        return False
    low, high = other.min(axis=(0, 1)), other.max(axis=(0, 1))
    ends = (faces.max(axis=1) <= low, faces.min(axis=1) >= high)
    return any(np.all(a[:, 0] | b[:, 1] | c[:, 2]) for a in ends for b in ends for c in ends)


def _directions():
    # A diagonal line of sight can separate pieces beside a sloped or bevelled face.
    for direction in (
        (1, 1, 0),
        (1, -1, 0),
        (1, 0, 1),
        (1, 0, -1),
        (0, 1, 1),
        (0, 1, -1),
        (1, 1, 1),
        (1, -1, 1),
        (-1, 1, 1),
        (1, 1, -1),
    ):
        normal = np.asarray(direction) / np.linalg.norm(direction)
        u = np.cross(normal, (0.0, 0.0, 1.0))
        u /= np.linalg.norm(u)
        yield np.column_stack((u, np.cross(normal, u), normal))


def _ordered(a, b):
    for axes in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        if ordered_surfaces(a[:, :, list(axes)], b[:, :, list(axes)]):
            return True
    return False


class SurfaceClearance:
    def __init__(self, library, connectors=None):
        self._library = library
        self._connectors = connectors
        self._sockets = lru_cache(maxsize=128)(self._part_sockets)
        self._single_socket = lru_cache(maxsize=128)(self._single_stud_socket)
        self._bounds = lru_cache(maxsize=128)(self._face_bounds)
        self._part = lru_cache(maxsize=256)(
            lambda part, precision, seats: _envelope(
                library.without_seated_studs(part, seats) if seats else library.complete_surface(part), precision
            )
        )

    def _part_sockets(self, part):
        from .connectors import stud_sockets
        return stud_sockets(self._library, part)

    def _single_stud_socket(self, part):
        """Use a measured socket on one-stud plates with a single mating point."""
        sockets = self._sockets(part)
        if not sockets:
            return None
        unique = {(tuple(base), tuple(axis)) for base, axis in sockets}
        if len(unique) != 1:
            return None
        (base, axis), = unique
        if base != (0, PLATE, 0) or axis != (0, -1, 0):
            return None
        frames = self._library.geometry(part).studs
        bounds = self._bounds(part)
        # A tooth can extend the footprint of a flat plate. Taller profiles
        # such as arches can have additional attachment points below the socket.
        if (len(frames) == 1 and np.allclose(frames[0], (0, 0, 0, *axis)) and bounds is not None
                and bounds[2][:, 1].max() <= PLATE + SEAM_PRECISION):
            return np.array(base), np.array(axis)
        return None

    def _seats(self, stud, receiver):
        if self._connectors is None:
            return ()
        turn, other = (np.reshape(p.matrix, (3, 3)) for p in (stud, receiver))
        offset = np.subtract(stud.position, receiver.position)
        sockets = self._sockets(receiver.part)
        matched = []
        for frame in self._library.geometry(stud.part).studs:
            position = other.T @ (turn @ frame[:3] + offset)
            axis = other.T @ turn @ frame[3:]
            if any(np.linalg.norm(position - base) < 0.01 and axis @ inward > 0.99999 for base, inward in sockets):
                matched.append(tuple(frame))
        return tuple(matched)

    def _face_bounds(self, part):
        faces = self._library.complete_surface(part)
        if not len(faces) or len(faces) > MAX_TRIANGLES or not np.isfinite(faces).all():
            return None
        return faces, faces.min(axis=1), faces.max(axis=1)

    def possible_stud_contact(self, stud, receiver, axis):
        """A coarse stud probe can land in a void. Look for plastic beside the stud."""
        try:
            frames = self._library.geometry(stud.part).studs
            bounds = self._bounds(receiver.part)
        except (LDrawError, OSError):
            return True
        if bounds is None or len(frames) > 256:
            return True
        turn, other = (np.reshape(p.matrix, (3, 3)) for p in (stud, receiver))
        matching = frames[np.linalg.norm(frames[:, 3:] @ turn.T - axis, axis=1) < 0.001]
        if not len(matching):
            return True
        normal = other.T @ np.asarray(axis, dtype=float)
        normal /= np.linalg.norm(normal)
        bases = (matching[:, :3] @ turn.T + np.subtract(stud.position, receiver.position)) @ other
        if receiver.part == "87580" and self._connectors is not None:
            return any(normal @ inward > 0.99999 and (np.linalg.norm(bases - base, axis=1) < SEAM_PRECISION).any()
                       for base, inward in self._sockets(receiver.part))
        socket = self._single_socket(receiver.part) if self._connectors is not None else None
        if socket is not None:
            base, inward = socket
            return bool(normal @ inward > 0.99999 and (np.linalg.norm(bases - base, axis=1) < SEAM_PRECISION).any())
        u = np.cross(normal, np.eye(3)[np.argmin(abs(normal))])
        u /= np.linalg.norm(u)
        plane = np.column_stack((u, np.cross(normal, u)))
        # A standard stud is 4 LDU tall and has a 6 LDU radius. Include 0.35 LDU
        # radial play for faceted walls, rounding and small clearances in real sockets.
        radius = 6.35
        extent = radius * np.sqrt((plane * plane).sum(axis=1)) + 2 * abs(normal)
        faces, low, high = bounds
        for base in bases:
            middle = base + 2 * normal
            nearby = faces[(high >= middle - extent).all(axis=1) & (low <= middle + extent).all(axis=1)] - base
            depth = nearby @ normal
            # A plane touching only the stud base or tip supplies no side wall.
            sides = nearby[(depth.max(axis=1) > 0.05) & (depth.min(axis=1) < 3.95) & (np.ptp(depth, axis=1) > 0.01)]
            if len(sides):
                projected = sides @ plane
                gap = np.maximum(0, np.maximum(projected.min(axis=1), -projected.max(axis=1)))
                if (np.linalg.norm(gap, axis=1) <= radius).any():
                    return True
        # Some official parts simplify internal geometry and explicitly describe the socket.
        return any(np.linalg.norm(turn @ np.asarray(seat[3:]) - axis) < 0.001 for seat in self._seats(stud, receiver))

    def clear_from_below(self, first, second):
        """Every shared X/Z column must leave the moving part clear from beneath."""
        try:
            a = self._part(first.part, SEAM_PRECISION, ())
            b = self._part(second.part, SEAM_PRECISION, ())
        except (LDrawError, OSError):
            return False
        if a is None or b is None:
            return False
        moving = a @ np.reshape(first.matrix, (3, 3)).T
        fixed = b @ np.reshape(second.matrix, (3, 3)).T + np.subtract(second.position, first.position)
        cuts = []
        for axis in (0, 2):
            low = max(moving[..., axis].min(), fixed[..., axis].min())
            high = min(moving[..., axis].max(), fixed[..., axis].max())
            if low >= high:
                return True
            cuts.append(np.linspace(low, high, MAX_CUTS + 1))
        moving_low, _ = clipped_columns(np.ascontiguousarray(moving[:, :, (0, 2, 1)]), *cuts)
        _, fixed_high = clipped_columns(np.ascontiguousarray(fixed[:, :, (0, 2, 1)]), *cuts)
        return bool(np.all(fixed_high <= moving_low))

    def _inside_mudguard_opening(self, guard, other):
        # 18974's wheel opening faces local -Z, around (0, 42). Convex caps
        # across seams in its curved lip can close part of that opening.
        # Bound all of the other part in a cylinder open to the exterior.
        guard_mesh = self._bounds(guard.part)
        other_mesh = self._bounds(other.part)
        if guard_mesh is None or other_mesh is None:
            return False
        frame = np.reshape(guard.matrix, (3, 3))
        turn = np.reshape(other.matrix, (3, 3))
        offset = np.subtract(other.position, guard.position)
        points = (other_mesh[0] @ turn.T + offset) @ frame - (0, 42, 0)
        back = points[..., 2].max()
        if back >= 0:  # behind the wheel opening, use the full solid-envelope check
            return False
        faces, low, _ = guard_mesh
        # Include entire triangles straddling the inner sidewall plane.
        outward = faces[low[:, 2] <= back + SEAM_PRECISION]
        if not len(outward):
            return True
        opening = _bore_radius(outward - (0, 42, 0), 2)
        return np.linalg.norm(points[..., :2], axis=2).max() + SEAM_PRECISION < opening

    def separates(self, first, second):
        # The closed door uses the box's exact origin and frame in helpers.furniture.
        # Flat LDraw drafts lose the attach() metadata for this nested pair.
        if ({first.part, second.part} == {"4345b", "4346"} and first.position == second.position
                and first.matrix == second.matrix):
            return True
        if {first.part, second.part} == {"56898", "56904"}:
            # Adjacent dual wheels share a spindle. The tyre is 36 LDU wide
            # and the adjacent rim projects into the hollow centre at its lip.
            tyre, rim = (first, second) if first.part == "56898" else (second, first)
            frame = np.reshape(tyre.matrix, (3, 3))
            shift = frame.T @ np.subtract(rim.position, tyre.position)
            if (np.linalg.norm(shift[:2]) < 0.01 and abs(abs(shift[2]) - 36) < 0.01
                    and abs(frame[:, 2] @ np.reshape(rim.matrix, (3, 3))[:, 2]) > 0.99999):
                return True
        guard, other = (first, second) if first.part == "18974" else (second, first)
        if guard.part == "18974":
            try:
                if self._inside_mudguard_opening(guard, other):
                    return True
            except (LDrawError, OSError):
                return False
        delta = np.subtract(second.position, first.position)
        for precision, allow_seats in ((SEAM_PRECISION, False), (1e-7, False), (SEAM_PRECISION, True)):
            try:
                a_seats = self._seats(first, second) if allow_seats else ()
                b_seats = self._seats(second, first) if allow_seats else ()
                if allow_seats and not (a_seats or b_seats):
                    continue
                a, b = self._part(first.part, precision, a_seats), self._part(second.part, precision, b_seats)
            except (LDrawError, OSError):
                return False
            if a is None or b is None:
                return False
            # Work around the first origin to preserve precision on translated models.
            moving = a @ np.reshape(first.matrix, (3, 3)).T
            fixed = b @ np.reshape(second.matrix, (3, 3)).T + delta
            if allow_seats:
                for piece, seats, shift, other_faces in (
                    (first, a_seats, 0, fixed), (second, b_seats, delta, moving)
                ):
                    if seats:
                        faces = self._library.without_seated_studs(piece.part, seats)
                        if _in_open_corner(faces @ np.reshape(piece.matrix, (3, 3)).T + shift, other_faces):
                            return True
            if _separate(moving, fixed) or _ordered(moving, fixed):
                return True
            if any(ordered_surfaces(moving @ frame, fixed @ frame) for frame in _directions()):
                return True
        return False
