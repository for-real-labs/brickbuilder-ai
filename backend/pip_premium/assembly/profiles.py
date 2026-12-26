"""Measure a part once, in local coordinates. All distances are in LDraw units."""

import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..geometry import placement
from .wheels import WheelFits

# Two samples along a stud's height, ten across a unit brick. Cast along
# all three axes because library meshes can have open seams and internal faces.
PITCH = 2
MAX_CELLS = 2_000_000


def _scan(triangles, shape):
    """Rasterize intersections with parallel rays and alternate inside/outside."""
    a, b, c = triangles.transpose(1, 0, 2)
    u, v = b - a, c - a
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    lo = np.maximum(0, np.floor(triangles.min(1)[:, :2]).astype(int))
    hi = np.minimum(shape[:2], np.ceil(triangles.max(1)[:, :2]).astype(int))
    count = np.prod(np.maximum(hi - lo, 0), axis=1)
    count[abs(det) < 1e-8] = 0
    if count.sum() > 6_000_000:
        raise ValueError("Part mesh exceeds the surface sampling limit.")
    crossings = np.zeros((*shape[:2], shape[2] + 1), dtype=np.uint8)
    # Limit scratch arrays even for a single very wide triangle.
    ends = count.cumsum()
    starts = ends - count
    for start in range(0, ends[-1], 100_000):
        rays = np.arange(start, min(start + 100_000, ends[-1]))
        i = ends.searchsorted(rays, side="right")
        x, y = lo[i].T + np.divmod(rays - starts[i], hi[i, 1] - lo[i, 1])
        # Avoid rays exactly through a shared edge.
        dx, dy = x + 0.50017 - a[i, 0], y + 0.50031 - a[i, 1]
        s = (dx * v[i, 1] - dy * v[i, 0]) / det[i]
        t = (dy * u[i, 0] - dx * u[i, 1]) / det[i]
        mask = (s >= 0) & (t >= 0) & (s + t <= 1)
        z = np.floor(a[i, 2] + s * u[i, 2] + t * v[i, 2] + 0.5).astype(int)
        np.bitwise_xor.at(crossings, (x[mask], y[mask], z[mask].clip(0, shape[2])), 1)
    inside = np.bitwise_xor.accumulate(crossings, axis=2)
    return inside[:, :, :-1] & (1 - inside[:, :, -1:])


def _sample(triangles, pitch=None):
    pitch = PITCH if pitch is None else pitch
    lower = np.floor(triangles.min((0, 1)) / pitch)
    size = np.maximum(1, np.ceil(triangles.max((0, 1)) / pitch) - lower).astype(int)
    if np.prod(size) > MAX_CELLS:
        raise ValueError("Part is too large to sample.")
    local = triangles / pitch - lower
    votes = np.zeros(size, np.uint8)
    for axes in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
        votes.transpose(axes)[:] += _scan(local[:, :, axes], size[list(axes)])
    return lower * pitch, votes >= 2


# A receiving cavity must admit a stud AND have opposing material to grip
# it near the rim. Test both axial and diagonal supports (underside tubes).
_INNER = np.array([(x, z) for x in range(-5, 6, 2) for z in range(-5, 6, 2) if x*x + z*z <= 30])
# Sample the central strip of each flat bearing as well as its edges.
# This catches short curved walls without favouring one orientation.
_RING = np.array([
    [(7, t), (5, 5), (t, 7), (-5, 5), (-7, t), (-5, -5), (t, -7), (5, -5)]
    for t in (-3, -1, 1, 3)
]).reshape(-1, 2)


def _sockets(triangles, origin, solid):
    # Only planar lips can stop a stud. Include recessed lips on stepped slopes.
    flat = triangles[np.ptp(triangles[:, :, 1], axis=1) < 0.001]
    levels = np.unique(flat[:, 0, 1].round(3))
    lo = origin[[0, 2]]
    hi = lo + PITCH * np.array(solid.shape)[[0, 2]]
    x, z = (np.arange(np.ceil((low + 6) / 10) * 10, high - 5, 10) for low, high in zip(lo, hi))
    centers = np.array(np.meshgrid(x, z)).reshape(2, -1).T
    if not len(centers):
        return
    indices = ((centers - lo) / PITCH).astype(int)
    inside = indices[:, None] + _INNER // PITCH
    rim = indices[:, None] + _RING // PITCH
    padded = np.pad(solid, ((1, 1), (0, 0), (1, 1)))
    used = set()
    for level in reversed(levels):
        y = round((level - origin[1]) / PITCH)
        if y < 2 or y > solid.shape[1] or y in used:
            continue
        used.add(y)
        clear = ~solid[inside[:, :, 0], y-2:y, inside[:, :, 1]].any(axis=(1, 2))
        if not clear.any():
            continue
        walls = padded[rim[:, :, 0]+1, y-2:y, rim[:, :, 1]+1].all(axis=2)
        if y < solid.shape[1]:
            walls &= ~padded[rim[:, :, 0]+1, y, rim[:, :, 1]+1]
        walls = walls.reshape(len(centers), 4, 8).any(axis=1)
        # Every semicircle must have a bearing surface. A corner socket
        # often uses two perpendicular walls and one diagonal tube.
        opposed = np.logical_and.reduce([
            np.roll(walls, n, axis=1)[:, :4].any(axis=1) for n in range(8)
        ])
        for cx, cz in centers[clear & opposed & (walls.sum(1) >= 3)]:
            yield (cx, level, cz)


@dataclass(frozen=True)
class Port:
    kind: str
    point: np.ndarray
    axis: np.ndarray


@dataclass
class Profile:
    samples: np.ndarray
    ports: list[Port]


class Profiles:
    def __init__(self, library):
        self.library = library
        self._round_studs = False
        self.wheels = WheelFits(library)
        self.get = lru_cache(maxsize=384)(self._measure)
        self.fine_samples = lru_cache(maxsize=64)(self._fine_samples)
        self._children = lru_cache(maxsize=4096)(self._read)

    def enable_round_studs(self):
        """Include open studs molded into round parts in this studio only."""
        if not self._round_studs:
            self._round_studs = True
            self.get.cache_clear()

    def _fine_samples(self, name):
        # Independently sample plastic at 1 LDU. Leave socket and port detection
        # on their calibrated grid and keep both caches local to this studio.
        origin, solid = _sample(self.library.mesh(name)[0], pitch=1)
        points = np.argwhere(solid)
        if not len(points):
            raise ValueError(f"Unable to measure fine plastic for {name}.")
        return origin + points + .5

    def _read(self, name):
        lines = self.library.files[name].read_text(errors="replace").splitlines()
        items = []
        inverted = False
        for line in lines:
            if line.strip() == "0 BFC INVERTNEXT":
                inverted = True
            elif line.split(maxsplit=1)[:1] == ["1"]:
                items.append((placement(line), inverted))
                inverted = False
        return items

    def _features(self, name, offset, matrix):
        for child, inverted in self._children(name):
            key = child.name
            at = offset + matrix @ child.xyz
            frame = matrix @ child.rotation
            axis = frame[:, 1]
            if self._round_studs and key in ("stud6.dat", "stud6a.dat"):
                # The missing outer arc follows the wall of a round element.
                # Recognize the stud at its original scale. Its central hole
                # alone provides no evidence of a usable bar insertion path.
                if not inverted and np.allclose(frame.T @ frame, np.eye(3), atol=1e-5):
                    yield Port("stud", at, -axis)
            elif key in ("stud.dat", "stud2.dat", "stud2a.dat", "stud10.dat", "stud15.dat", "stud17.dat"):
                if abs(np.linalg.norm(axis) - 1) < 0.01:
                    yield Port("stud", at, -axis)
                    if key in ("stud2.dat", "stud2a.dat"):
                        yield Port("bore", at - 2 * axis, axis * 2)
            elif re.fullmatch(r"(?:connect|confric)\d*\.dat", key):
                yield Port("pin", at, -axis)
            elif key == "peghole.dat":
                yield Port("hole", at, axis)
            elif key in ("4-4cyli.dat", "4-4cylo.dat"):
                if not np.allclose(np.linalg.norm(frame[:, [0, 2]], axis=0), 4, atol=0.01):
                    continue
                length = np.linalg.norm(axis)
                if inverted and length >= 3:
                    yield Port("bore", at + axis / 2, axis / 2)
                elif not inverted and length >= 8:
                    yield Port("bar", at, axis)
            elif key in ("5-8cyli.dat", "5-8cylo.dat"):
                if (np.allclose(np.linalg.norm(frame[:, [0, 2]], axis=0), 4, atol=0.01)
                        and abs(np.linalg.norm(axis) - 8) < 0.01):
                    yield Port("clip", at + axis / 2, axis / 8)
            elif self.library.files[key].parent.name == "s" or key in self.library.titles or key.startswith(
                ("stug", "connhole", "beamhole", "clip")
            ):
                yield from self._features(key, at, frame)

    def _measure(self, name):
        triangles = self.library.mesh(name)[0]
        if not len(triangles):
            raise ValueError(f"No mesh for {name}")
        origin, solid = _sample(triangles)
        samples = origin + (np.argwhere(solid) + 0.5) * PITCH
        ports = list(self._features(name, np.zeros(3), np.eye(3)))
        ports.extend(Port("socket", np.array(xyz), np.array([0., 1., 0.]))
                     for xyz in _sockets(triangles, origin, solid))
        return Profile(samples, ports)
