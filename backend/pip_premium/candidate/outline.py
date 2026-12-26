"""Measure the designer's requested cross sections on the actual fitted elements."""

from typing import Literal

import numpy as np
from pydantic import Field, model_validator

from ..focus_plan import Data

# Builder axes in the original LDraw basis. H is measured upward in plates.
UNITS = np.array([20.0, -8.0, 20.0])
PLANES = {"x": (0, 2, 1), "h": (1, 0, 2), "z": (2, 0, 1)}


class Outline(Data):
    axis: Literal["x", "h", "z"]
    stations: list[tuple[float, float, float, float, float]] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def ordered(self):
        prior = -np.inf
        for row in self.stations:
            if row[0] <= prior or max(map(abs, row)) > 2048 or min(row[3:]) <= 0:
                raise ValueError("Expected increasing stations with positive spans.")
            prior = row[0]
        return self

    def legend(self):
        return "".join("XHZ"[i] for i in PLANES[self.axis])

    def describe(self):
        axis, a, b = self.legend()
        rows = " ".join(",".join(f"{v:g}" for v in row) for row in self.stations)
        return f"Shape targets [{axis},min{a},min{b},span{a},span{b}] {rows}"

    def measured(self, lib, parts):
        """Intersect each requested plane with actual transformed triangles.

        Cache the part frame for repeated placements. No global tessellation or
        full-volume raster is needed. The extrema include transparent plastic,
        attached details and suspended material across any openings.
        """
        order = list(PLANES[self.axis])
        points = np.asarray(self.stations)[:, 0]
        low = np.full((len(points), 2), np.inf)
        high = -low
        cache = {}
        for part in parts:
            key = part.name, part.rotation.tobytes()
            if key not in cache:
                faces = (lib.mesh(part.name)[0].reshape(-1, 3, 3) @ part.rotation.T / UNITS)[:, :, order]
                cache[key] = faces, faces[:, :, 0].min(), faces[:, :, 0].max()
            faces, left, right = cache[key]
            at = (part.xyz / UNITS)[order]
            planes = points - at[0]
            for index in np.flatnonzero((left <= planes) & (planes <= right)):
                section = _cross(faces, planes[index])
                if section.size:
                    low[index] = np.minimum(low[index], section.min(axis=0) + at[1:])
                    high[index] = np.maximum(high[index], section.max(axis=0) + at[1:])
        return [(*a, *(b - a)) if np.isfinite(a).all() else None for a, b in zip(low, high)]

    def advice(self, lib, parts):
        axis, a, b = self.legend()
        rows = []
        # Compare edges, so a translated feature is distinguishable from
        # excess width. A small stud or molding seam alone is rarely relevant.
        for target, measured in zip(self.stations, self.measured(lib, parts)):
            pos, *goal = target
            if measured is None:
                rows.append((float("inf"), f"{axis}{pos:g} empty"))
                continue
            changes = []
            for name, actual, planned in zip(
                (f"min{a}", f"min{b}", f"max{a}", f"max{b}"), _edges(measured), _edges(goal)
            ):
                delta = abs(actual - planned) / (2.5 if name.endswith("H") else 1)
                if delta >= 0.6:
                    changes.append((delta, f"{name} {actual:.1f} vs {planned:g}"))
            if changes:
                rows.append((max(changes)[0], f"{axis}{pos:g} " + ", ".join(s for _, s in changes)))
        if not rows:
            return ""
        return (
            "Actual vs planned outline at slices (X,Z studs, H plates, including projections) "
            + " | ".join(s for _, s in sorted(rows, reverse=True)[:4])
            + ". Guide only. Keep intentional projections and openings. Correct unintended bulk first."
        )


def _edges(values):
    u, v, w, d = values
    return u, v, u + w, v + d


def _cross(faces, position):
    """Vertices on the plane plus all interior triangle edge intersections."""
    distance = faces[:, :, 0] - position
    vertices = faces[:, :, 1:]
    on_plane = vertices[distance == 0]
    sign = np.sign(distance)
    rows, i = np.nonzero(sign * np.roll(sign, -1, axis=1) < 0)
    j = (i + 1) % 3
    a, b = distance[rows, i], distance[rows, j]
    start, end = vertices[rows, i], vertices[rows, j]
    points = start + (end - start) * (a / (a - b))[:, None]
    return np.concatenate((on_plane, points))
