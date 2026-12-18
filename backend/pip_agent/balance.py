"""Static tipping estimate for a rigid assembly on a level surface (LDraw Y down)."""

from dataclasses import asdict, dataclass
from itertools import product

import numpy as np
from scipy.spatial import ConvexHull, QhullError

from .shape import STUD

CORNERS = np.array(list(product((0, 1), repeat=3)))
CONTACT_PLAY = 1.0  # LDU for rounded geometry and part drawing tolerances


@dataclass(frozen=True)
class Balance:
    center_ldu: tuple[float, float, float]
    margin_studs: float  # signed distance inside the nearest support edge
    mass_source: str

    def to_dict(self):
        return asdict(self)


def estimate_balance(rows, shapes, palette):
    """Use supplier masses where available, estimating missing ones from filled volume."""
    if not rows:
        return None
    # Reuse each mould's volume and centroid even in builds with thousands of copies.
    geometry = {}
    for part in {row.part for row in rows}:
        boxes = np.asarray(shapes.get(part).boxes, dtype=float)
        if not boxes.size:
            return None
        lo, hi = boxes[:, :3], boxes[:, 3:]
        volume = np.prod(hi - lo, axis=1)
        if volume.sum() <= 0:
            return None
        geometry[part] = (volume.sum(), np.average((lo + hi) / 2, axis=0, weights=volume), lo, hi)

    matrices = np.asarray([row.matrix for row in rows]).reshape(-1, 3, 3)
    positions = np.asarray([row.position for row in rows])
    centers = np.array([geometry[row.part][1] for row in rows])
    centers = np.einsum("nij,nj->ni", matrices, centers) + positions
    volumes = np.array([geometry[row.part][0] for row in rows])
    masses = np.array([float(palette.weight_kg(row.part, row.color) or 0) for row in rows])
    known = np.isfinite(masses) & (masses > 0)
    source = "catalog" if known.all() else "mixed" if known.any() else "volume"
    if not known.all():
        density = np.median(masses[known] / volumes[known]) if known.any() else 1.0
        masses[~known] = density * volumes[~known]
    center = np.average(centers, axis=0, weights=masses)

    # Bound the bottom of each rotated part first. Only transform the corners
    # of individual columns for parts that can reach the floor.
    lo = np.array([shapes.get(row.part).lo for row in rows])
    hi = np.array([shapes.get(row.part).hi for row in rows])
    vertical = matrices[:, 1, :]
    bottoms = positions[:, 1] + np.maximum(vertical * lo, vertical * hi).sum(axis=1)
    floor = -np.inf
    contacts = []
    for i in np.argsort(-bottoms):
        if bottoms[i] < floor - CONTACT_PLAY:
            break
        _, _, low, high = geometry[rows[i].part]
        corners = np.where(CORNERS, high[:, None, :], low[:, None, :]).reshape(-1, 3)
        world = corners @ matrices[i].T + positions[i]
        floor = max(floor, world[:, 1].max())
        contacts.append(world[world[:, 1] >= floor - CONTACT_PLAY])
    points = np.concatenate(contacts)
    footprint = points[points[:, 1] >= floor - CONTACT_PLAY][:, [0, 2]]
    try:
        edges = ConvexHull(footprint).equations
    except QhullError:
        return None  # A line or point has no support area to measure.
    margin = -np.max(edges[:, :2] @ center[[0, 2]] + edges[:, 2]) / STUD
    return Balance(tuple(map(float, center)), float(margin), source)
