"""World space contacts and collision queries for Premium's assembly search."""

from collections import defaultdict
from functools import lru_cache

import numpy as np
from scipy.spatial import cKDTree

from .profiles import PITCH

TOL = 0.18
# Radius of the inscribed sample, slightly shrunk for mesh tessellation.
CONTACT = PITCH * 0.58


def key(vector):
    return tuple(float(x) for x in vector.round(5).flat)


def _matches(plug, socket):
    """Yield legal directions for moving the socket away from the plug."""
    at, direction = plug
    target, normal = socket
    if direction @ normal < -0.9999 and np.linalg.norm(at - target) < TOL:
        yield direction


def contacts(parts, profiles, stud_sites=None, *, joint_kinds=None):
    by_kind = defaultdict(list)
    for i, p in enumerate(parts):
        for port in profiles.get(p.name).ports:
            by_kind[port.kind].append((i, p.xyz + p.rotation @ port.point, p.rotation @ port.axis))
    links = [{} for _ in parts]

    def join(i, j, directions, kind):
        if i == j:
            return
        # Simultaneous contacts must all release with the same translation.
        choices = {key(v) for v in directions}
        if j in links[i]:
            choices = {v for v in choices if any(np.dot(v, w) > 0.9999 for w in links[j][i])}
        if joint_kinds is not None:
            joint_kinds.setdefault((min(i, j), max(i, j)), set()).add(kind)
        links[j][i] = choices
        links[i][j] = {tuple(-x for x in v) for v in choices}

    for male, female in (("stud", "socket"), ("pin", "hole")):
        sockets = by_kind[female]
        if not sockets:
            continue
        tree = cKDTree([p for _, p, _ in sockets])
        for i, pos, axis in by_kind[male]:
            for k in tree.query_ball_point(pos, TOL):
                j, center, normal = sockets[k]
                # A pin projects into the mouth of a bore. A stud projects
                # opposite the outward normal of the underside.
                for direction in _matches((pos, axis), (center, normal if male == "stud" else -normal)):
                    if stud_sites is not None and male == "stud":
                        stud_sites.setdefault((min(i, j), max(i, j)), set()).add(key(pos))
                    join(i, j, [direction], male)
    for kind in ("bore", "clip"):
        seats = by_kind[kind]
        if not seats:
            continue
        tree = cKDTree([p for _, p, _ in seats])
        for i, pos, span in by_kind["bar"]:
            length = np.linalg.norm(span)
            axis = span / length
            for k in tree.query_ball_point(pos + span / 2, length / 2 + 2):
                j, center, normal = seats[k]
                depth = (center - pos) @ axis
                # Bores carry a half-span. Require at least 2 LDU of axial
                # engagement. Clips must sit completely on the bar.
                if kind == "bore":
                    half = np.linalg.norm(normal)
                    normal = normal / half
                    clearance = 2 - half
                else:
                    clearance = 4
                if (abs(normal @ axis) > 0.9999 and clearance - TOL <= depth <= length - clearance + TOL
                        and np.linalg.norm(center - pos - depth * axis) < TOL):
                    join(i, j, [axis, -axis], "bar-" + kind)
    wheels = getattr(profiles, "wheels", None)
    if wheels:
        indices = [i for i, p in enumerate(parts) if p.name in wheels.names]
        if indices:
            centers = cKDTree([parts[i].xyz for i in indices])
            for a, i in enumerate(indices):
                for b in centers.query_ball_point(parts[i].xyz, wheels.radius):
                    if a >= b:
                        continue
                    j = indices[b]
                    match = wheels.match(parts[i], parts[j])
                    if match:
                        d = match.outward
                        join(i, j, [d, -d] if match.reversible else [d], match.kind)
    return links


class PairTests:
    """Pure local-frame tests shared across proposals using the same measured library and pitch."""

    def __init__(self, profiles, fine):
        self.profiles = profiles
        self.pitch = 1 if fine else PITCH
        self.contact = .58 if fine else CONTACT
        self.samples = profiles.fine_samples if fine else lambda name: profiles.get(name).samples
        self.test = lru_cache(maxsize=30000)(self._intersects)
        self._tree = lru_cache(maxsize=96)(self._index)

    def _index(self, name):
        return cKDTree(self.samples(name))

    def _intersects(self, moving, fixed, offset, rotation, pull):
        points = self.samples(moving) @ np.reshape(rotation, (3, 3)).T + offset
        if pull is None:
            # Test only the portion of the cloud inside the other part.
            lo, hi = self.profiles.library.bounds(fixed)
            points = points[((points > lo - 0.6) & (points < hi + 0.6)).all(axis=1)]
            if not len(points):
                return False
            distances, _ = self._tree(fixed).query(points, distance_upper_bound=self.contact)
            return np.isfinite(distances).any()
        # A sample sweeps a half-line. Project both clouds onto a plane normal
        # to that line. Only columns with material ahead of the mover block it.
        direction = np.array(pull)
        axis = np.argmin(abs(direction))
        across = np.cross(direction, np.eye(3)[axis])
        across /= np.linalg.norm(across)
        basis = np.column_stack([across, np.cross(direction, across), direction])
        a = points @ basis
        b = self.samples(fixed) @ basis
        if not len(a) or not len(b) or b[:, 2].max() <= a[:, 2].min():
            return False
        # For grid-aligned pairs compare exact column depths on the
        # shared lattice. This is the common case for large foundations.
        if (np.max(abs(direction)) == 1 and np.count_nonzero(rotation) == 3
                and np.allclose(a[0, :2] % self.pitch, b[0, :2] % self.pitch, atol=1e-4)):
            return _lattice_hit(a, b, self.pitch)
        return _skew_hit(a, b, self.contact)


class Bodies:
    """Sampled volumes with cached relative-pose tests for repeated details."""

    def __init__(self, parts, profiles, *, fine=False):
        self.parts = parts
        self.profiles = profiles
        shared = getattr(profiles, "pair_tests", None)
        if shared is None:
            tests = PairTests(profiles, fine)
        else:
            if fine not in shared:
                shared[fine] = PairTests(profiles, fine)
            tests = shared[fine]
        self.pitch = tests.pitch
        self._test = tests.test
        centers, radii = [], []
        for p in parts:
            lo, hi = profiles.library.bounds(p.name)
            centers.append(p.xyz + p.rotation @ ((lo + hi) / 2))
            radii.append(abs(p.rotation) @ ((hi - lo) / 2))
        self.center = np.array(centers)
        self.half = np.array(radii)

    def hit(self, i, j, pull=None):
        a, b = self.parts[i], self.parts[j]
        if wheels := getattr(self.profiles, "wheels", None):
            match = wheels.match(b, a)
            if match and pull is None and match.interference_fit:
                # A documented compliant tyre bead or keyed axle interface can
                # have a press fit. Never ignore overlap away from the exact seat.
                return False
            if match and pull is not None:
                projection = match.outward @ pull
                if projection > .99999 or (match.reversible and projection < -.99999):
                    return False
        return self._test(a.name, b.name, key(b.rotation.T @ (a.xyz - b.xyz)),
                          key(b.rotation.T @ a.rotation),
                          key(b.rotation.T @ pull) if pull is not None else None)

    def collisions(self):
        # Sweep the widest world axis; don't materialize a quadratic pair list.
        axis = np.ptp(self.center, axis=0).argmax()
        low, high = self.center - self.half, self.center + self.half
        order = np.argsort(low[:, axis])
        ends = np.searchsorted(low[order, axis], high[:, axis] - 0.4)
        tested = 0
        for k, i in enumerate(order):
            others = order[k+1:ends[i]]
            overlap = np.minimum(high[i], high[others]) - np.maximum(low[i], low[others])
            for j in others[(overlap > 0.4).all(axis=1)]:
                tested += 1
                if tested > 100000:
                    raise ValueError("Too many intersecting bounds. Check repeated sections.")
                if self.hit(i, j):
                    yield int(i), int(j)

    def seat(self, group, shift):
        """Move one rigid group only if its new pose clears all other pieces."""
        outside = np.ones(len(self.parts), dtype=bool)
        outside[group] = False
        for i in group:
            overlap = self.half + self.half[i] - abs(self.center - (self.center[i] + shift))
            nearby = np.flatnonzero(outside & (overlap > 0.4).all(axis=1))
            part = self.parts[i]
            original = part.xyz
            try:
                part.xyz = original + shift
                if any(self.hit(i, j) for j in nearby):
                    return False
            finally:
                part.xyz = original
        self.center[group] += shift
        for i in group:
            self.parts[i].xyz += shift
        return True

    def blocker(self, i, direction, obstacles):
        # Time interval where projected bounds overlap on all three axes.
        delta = self.center - self.center[i]
        span = self.half + self.half[i] - 0.4
        enter, exit = np.zeros(len(delta)), np.full(len(delta), np.inf)
        for k, speed in enumerate(direction):
            if abs(speed) < 1e-7:
                exit[abs(delta[:, k]) >= span[:, k]] = -1
            else:
                middle, width = delta[:, k] / speed, span[:, k] / abs(speed)
                enter = np.maximum(enter, middle - width)
                exit = np.minimum(exit, middle + width)
        for j in np.flatnonzero(exit > enter):
            if j in obstacles and self.hit(i, j, direction):
                return int(j)
        return None


class DualResolutionBodies(Bodies):
    """Require the same static fit and insertion path to clear both sample grids."""

    def __init__(self, parts, profiles):
        super().__init__(parts, profiles)
        self.fine = Bodies(parts, profiles, fine=True)

    def hit(self, i, j, pull=None):
        return super().hit(i, j, pull) or self.fine.hit(i, j, pull)


def _lattice_hit(a, b, pitch):
    lo = b[:, :2].min(0)
    size = np.rint((b[:, :2].max(0) - lo) / pitch).astype(int) + 1
    depths = np.full(size, -np.inf)
    ix, iy = np.rint((b[:, :2] - lo) / pitch).astype(int).T
    np.maximum.at(depths, (ix, iy), b[:, 2])
    xy = np.rint((a[:, :2] - lo) / pitch).astype(int)
    valid = ((xy >= 0) & (xy < size)).all(axis=1)
    return np.any(depths[tuple(xy[valid].T)] > a[valid, 2] + 0.01)


def _skew_hit(a, b, contact):
    # Query short batches to bound the number of candidate ray pairs.
    tree = cKDTree(b[:, :2])
    for start in range(0, len(a), 512):
        batch = a[start:start + 512]
        pairs = cKDTree(batch[:, :2]).sparse_distance_matrix(tree, contact, output_type="coo_matrix")
        if np.any(b[pairs.col, 2] > batch[pairs.row, 2] + 0.01):
            return True
    return False


def support_warning(bodies):
    """Estimate balance in the display pose. Handheld builds need no floor.

    Use the actual mesh for the footprint, including tilted parts. Weight
    the centre by sampled plastic volume, assuming uniform material.
    """
    from scipy.spatial import ConvexHull, QhullError

    floor = -np.inf
    candidates = []
    moments = {}
    mass = 0
    moment = np.zeros(3)
    for i, part in enumerate(bodies.parts):
        if part.name not in moments:
            points = bodies.profiles.get(part.name).samples
            moments[part.name] = (len(points), points.sum(axis=0))
        count, local = moments[part.name]
        mass += count
        moment += part.xyz * count + part.rotation @ local
        if bodies.center[i, 1] + bodies.half[i, 1] < floor - TOL:
            continue
        vertices = bodies.profiles.library.mesh(part.name)[0].reshape(-1, 3)
        y = vertices @ part.rotation[1] + part.xyz[1]
        bottom = y.max()
        floor = max(floor, bottom)
        if bottom >= floor - TOL:
            low = np.unique(vertices[y >= floor - TOL], axis=0)
            candidates.append((i, low @ part.rotation.T + part.xyz))

    if not mass:
        return
    feet = [(i, points[points[:, 1] >= floor - TOL]) for i, points in candidates]
    footprint = np.concatenate([points[:, [0, 2]] for _, points in feet])
    try:
        planes = ConvexHull(footprint).equations
        center = moment[[0, 2]] / mass
        if np.max(planes[:, :2] @ center + planes[:, 2]) <= TOL:
            return
    except QhullError:
        pass  # A line or point cannot support a free-standing display.
    i = next(i for i, points in feet if len(points))
    p = bodies.parts[i]
    return (f"Check standing pose. Lowest contact #{i} {p.section[:45]} {p.name} at y={floor:.2f}. "
            "The footprint is narrow or misses the estimated weight center. Raise hanging details or widen the base.")
