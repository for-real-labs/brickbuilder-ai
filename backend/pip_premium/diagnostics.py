"""Conservative overlap test on simple rectangular brick, plate and tile bodies."""

import re

import numpy as np
from scipy.spatial import cKDTree


def rectangular(lib, part):
    title = lib.titles[part.name].strip()
    if title.startswith("~Moved to "):
        title = lib.titles.get(title.split()[-1].lower() + ".dat", "")
    return bool(re.fullmatch(r"(?:Brick|Plate|Tile)\s+\d+ x\s+\d+(?: with Groove)?", title))


def penetrates(a, b, delta):
    """Separating-axis test for two oriented boxes represented by half-edge row vectors."""
    axes = np.vstack((a, b, np.cross(a[:, None], b[None, :]).reshape(-1, 3)))
    lengths = np.linalg.norm(axes, axis=1)
    axes = axes[lengths > 1e-7]
    return np.all(np.abs(axes @ delta) < np.sum(np.abs(axes @ np.vstack((a, b)).T), axis=1))


def overlaps(lib, parts):
    selected = [p for p in parts if rectangular(lib, p)]
    if not selected:
        return {"rectangular_parts": 0, "overlap_pairs": 0, "overlap_examples": []}
    centers, half_edges = [], []
    for part in selected:
        lo, hi = lib.bounds(part.name).copy()
        lo[1] = 0  # Studs interlock with the part above.
        centers.append(part.xyz + part.rotation @ ((lo + hi) / 2))
        # Allow a full LDU of tolerance on each side for small rounding errors.
        half_edges.append(((hi - lo) / 2 - 1)[:, None] * part.rotation.T)
    centers = np.array(centers)
    radii = np.abs(half_edges).sum(axis=1)
    radius = radii.max()
    tree = cKDTree(centers)
    count, examples = 0, []
    comparisons = 0
    for i, xyz in enumerate(centers):
        near = tree.query_ball_point(xyz, radii[i].max() + radius, p=np.inf)
        mask = np.all(np.abs(centers[near] - xyz) < radii[near] + radii[i], axis=1)
        for j in np.asarray(near)[mask]:
            if j >= i:
                continue
            comparisons += 1
            if comparisons > 50000:
                raise ValueError("Too many coincident parts to diagnose")
            if penetrates(half_edges[i], half_edges[j], centers[j] - xyz):
                count += 1
                if len(examples) < 6:
                    examples.append(
                        [
                            f"{p.section} {p.name} at {p.xyz.round(1).tolist()}"
                            for p in (selected[i], selected[j])
                        ]
                    )
    return {"rectangular_parts": len(selected), "overlap_pairs": count, "overlap_examples": examples}
