"""Measure end views, plan view, and actual transverse cuts through a passenger cabin."""

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .ldraw import bounds, geometry
from .parts import NAMED, TIRES
from .silhouette import body_mask

# Station positions as percentages of body length or half-width.
LONG = (2, 10, 20, 30, 40, 50, 60, 70, 80, 90, 98)
ACROSS = (0, 15, 30, 40, 50, 55, 60, 65, 70, 80, 95)
STATIONS = {"top": LONG, "side": LONG, "front": ACROSS, "rear": ACROSS}
ANGLES = {"front": (0, 0), "rear": (180, 0), "top": (0, 90)}


def targets(vehicle, view):
    """All estimates made from one photograph. Hidden faces get much less influence."""
    raw = vehicle.get("profiles")
    out = {}
    if not isinstance(raw, dict):
        return out
    angle = abs(view["yaw"])
    visible = {
        "top": view["elevation"] >= 45,
        "side": 30 <= angle <= 150,
        "front": angle <= 65,
        "rear": angle >= 115,
    }
    for name, stations in STATIONS.items():
        points = raw.get(name)
        if not (isinstance(points, list) and len(points) == len(stations)):
            continue
        if any(type(x) not in (int, float) or not 0 <= x <= 100 for x in points):
            continue
        origin = "photo estimate" if visible[name] else "inferred"
        out[name] = {"percent": points, "source": origin}
    return out


def projections(parts, size=320, folder=None):
    """Separate the two ends at the axle midpoint so the far end cannot mask a shape."""
    axles = [p.xyz[2] for p in parts if p.part in TIRES]
    if not axles:
        return {}
    mid = (min(axles) + max(axles)) / 2
    result = {}
    for name, angle in ANGLES.items():
        subset = parts
        if name != "top":
            subset = [p for p in parts if (p.xyz[2] >= mid) == (name == "front")]
        if not subset:
            continue
        mask = body_mask(subset, angle, size)
        if folder:
            Image.fromarray(mask).save(folder / (name + "-mask.png"))
        result[name] = mask
    return result


def profile(mask, name):
    """Front/back heights run from center to edge. Longitudinal views start at the nose."""
    if name == "top":
        mask = mask[::-1].T
    ys, xs = np.nonzero(mask)
    block = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    height, width = block.shape
    points = []
    for value in STATIONS[name]:
        t = value / 100
        cols = ((1 - t) / 2, (1 + t) / 2) if name in ("front", "rear") else (t,)
        sample = []
        for x in cols:
            occupied = np.flatnonzero(block[:, round(x * (width - 1))])
            span = 0
            if len(occupied):
                span = occupied[-1] - occupied[0] + 1 if name == "top" else height - occupied[0]
            sample.append(100 * span / height)
        points.append(round(float(np.mean(sample)), 1))
    return points


def fit(profiles, masks):
    """Small secondary penalty. An inferred view can contribute at most 0.3 points."""
    errors = {}
    penalty = 0
    for name, goal in profiles.items():
        if name not in masks:
            continue
        points = profile(masks[name], name)
        error = float(np.abs(np.subtract(goal["percent"], points)).mean())
        weight = 0.12 if goal["source"] == "photo estimate" else 0.015
        penalty += weight * min(20, error) / 100
        errors[name] = {**goal, "model": points, "mean_error": round(error, 2)}
    return round(penalty, 6), errors


def _roof_samples(parts, at, xs, cutoff):
    """Intersect each triangle with a transverse plane, then sample its upper envelope."""
    heights = np.full(len(xs), np.inf)
    for p, lo, hi in parts:
        if lo[1] > cutoff or not lo[2] <= at <= hi[2]:
            continue
        tris = geometry(p.part).faces @ p.matrix.T + p.xyz
        z = tris[:, :, 2]
        # Half-open intervals avoid counting the same vertex twice.
        tri = tris[(z.min(1) <= at) & (z.max(1) > at)]
        if not len(tri):
            continue
        nxt = np.roll(tri, -1, axis=1)
        crosses = (tri[:, :, 2] <= at) != (nxt[:, :, 2] <= at)
        start = tri[crosses]
        delta = nxt[crosses] - start
        segments = (
            start[:, :2] + delta[:, :2] * ((at - start[:, 2]) / delta[:, 2])[:, None]
        ).reshape(-1, 2, 2)
        a, b = segments[:, 0], segments[:, 1]
        for i, x in enumerate(xs):
            hit = (a[:, 0] <= x) != (b[:, 0] <= x)
            if hit.any():
                u, v = a[hit], b[hit]
                y = u[:, 1] + (v[:, 1] - u[:, 1]) * (x - u[:, 0]) / (v[:, 0] - u[:, 0])
                heights[i] = min(heights[i], y.min())
    return heights


@dataclass
class Glass:
    xyz: np.ndarray
    matrix: np.ndarray
    panels: list


def glass(parts, *, rear=False):
    """Find a full row of adjacent, equally inclined panes in assembly coordinates.

    Measure from the center of the top crossbar. A single matching part or a
    row of upright side windows cannot mark the rake of a windshield.
    """
    direction = -1 if rear else 1
    bank = [p for p in parts if p.part == "60581" and p.matrix[2, 1] * direction > 0]
    count = 2 if rear else 3
    for first in bank:
        panels = []
        for i in range(count):
            target = first.xyz + first.matrix @ [80 * i, 0, 0]
            pane = next(
                (
                    p
                    for p in bank
                    if np.allclose(p.xyz, target, atol=0.01) and np.allclose(p.matrix, first.matrix)
                ),
                None,
            )
            if pane is None:
                break
            panels.append(pane)
        if len(panels) == count:
            top = first.xyz + first.matrix @ [40 * (count - 1), -24, 0 if rear else 10]
            return Glass(top, first.matrix, panels)
    return None


def windshield_extension(parts, screen):
    """Identify a complete bank of flush 1x2x2 panes continuing the main glass."""
    bank = {}
    for p in parts:
        if p.part != NAMED["sideGlass"] or not np.allclose(p.matrix, screen.matrix):
            continue
        # Express the socket displacement in the inclined windshield frame.
        offset = (p.xyz - screen.xyz) @ screen.matrix
        x = round(offset[0])
        if x in (-100, -60, -20, 20, 60, 100) and np.allclose(offset, (x, -48, 10), atol=0.01):
            bank[x] = p
    return list(bank.values()) if len(bank) == 6 else []


def cuts(parts):
    """Roof drop in plates across both sides, independent of the exterior silhouette."""
    front = glass(parts)
    rear = glass(parts, rear=True)
    if front is None or rear is None:
        return []
    start = bounds(rear.panels)[1, 2]
    end = bounds([*front.panels, *windshield_extension(parts, front)])[0, 2]
    if not end > start:
        return []
    # Deliberately sample off the LEGO grid to avoid sectioning a panel seam.
    xs = front.xyz[0] + 20 * np.array([-5.78, -4.64, -3.36, -0.23, 0.23, 3.36, 4.64, 5.78])
    high = [p for p in parts if p.xyz[1] < front.xyz[1] + 64]
    meshes = [(p, *bounds([p])) for p in high]
    out = []
    for t in (0.23, 0.53, 0.83):
        line = _roof_samples(meshes, start + (end - start) * t, xs, front.xyz[1] + 24)
        if not np.isfinite(line).all():
            return []
        out.append(((line - line[3:5].mean()) / 8).round(2).tolist())
    return out


def edge_drop(rows):
    """Average of the two outermost measurements, robust to local trim at one station."""
    if len(rows) != 3:
        return None
    drops = [float(np.median([r[i] for r in rows])) for i in (0, -1)]
    return round(min(drops), 2) if all(map(math.isfinite, drops)) else None


def fitted_arch_count(parts, style):
    """Find two projecting curved quarters at each axle end, even after repair."""
    arch, offset = {"offset": ("76795", 10), "slender": ("27507", 20)}[style]
    wheels = [p.xyz for p in parts if p.part in TIRES]
    if len(wheels) != 4:
        return 0
    axis = np.mean(wheels, axis=0)[0]
    mounted = 0
    for x, y, z in wheels:
        # Both radii use vertical side mounts. Their origins straddle
        # the axle by half a stud or a stud, outside the tire center.
        side = np.sign(x - axis)
        ends = {
            round(p.xyz[2] - z, 4)
            for p in parts
            if p.part == arch and 0 < side * (p.xyz[0] - x) < 60 and 0 < y - p.xyz[1] < 60
        }
        mounted += int({-offset, offset} <= ends)
    return mounted


def hood_joints(parts):
    """Sample both sides of the lid, fender and longitudinal joins in plates.

    Road cars point to +Z. Register against the axle centers so the same
    stations compare different wheelbases, tire sizes and scene origins.
    Do not infer continuity from part IDs or from the outside silhouette.
    """
    wheels = np.array([p.xyz for p in parts if p.part in TIRES])
    if wheels.shape != (4, 3):
        return None
    stations, counts = np.unique(wheels[:, 2], return_counts=True)
    if list(counts) != [2, 2]:
        return None
    x, y, z = wheels[wheels[:, 2] == stations[-1]].mean(axis=0)
    # +/- 0.05 stud straddles the center-to-rail and rail-to-wing seams.
    offsets = np.array([0.35, 4.95, 5.05, 6.95, 7.05, 8.45])
    xs = x + 20 * np.r_[-offsets, offsets]
    cap = y - 76
    panels = [(p, *bounds([p])) for p in parts if p.xyz[1] < cap and p.xyz[2] > z - 140]

    def section(at):
        heights = _roof_samples(panels, z + 20 * at, xs, cap)
        return (heights / -8).reshape(2, len(offsets))

    # Stop short of the grille, badge and windshield reveal. Include the
    # crest above the front axle, where transverse and fore-aft curves meet.
    cross = np.array([section(k + 0.5) for k in range(-2, 5)])
    along = np.array([section(k + off) for k in range(-1, 6) for off in (-0.05, 0.05)])
    if not np.isfinite(cross).all() or not np.isfinite(along).all():
        return None
    steps = {
        "inner": abs(cross[:, :, 1] - cross[:, :, 2]),
        "outer": abs(cross[:, :, 3] - cross[:, :, 4]),
        "lengthwise": abs(along[::2] - along[1::2]),
    }
    return {name: round(float(gaps.max()), 3) for name, gaps in steps.items()}


def panel_sections(parts):
    """Door projection and rear shoulder height on each side of a fitted body."""
    from dataclasses import replace

    wheels = [p for p in parts if p.part in TIRES]
    if len(wheels) != 4:
        return None
    x = np.mean([p.xyz[0] for p in wheels])
    floor = bounds(wheels)[1, 1]
    rear, front = np.min([p.xyz[2] for p in wheels]), np.max([p.xyz[2] for p in wheels])
    # Section the middle of the doors off the stud grid. A quarter turn
    # allows the same envelope sampler to measure the outward surface.
    middle = (rear + front) / 2 + 0.21
    doors = [p for p in parts if abs(p.xyz[2] - middle) < 180 and abs(p.xyz[0] - x) > 100]
    widths = []
    for side in (-1, 1):
        turn = np.array([[0, side, 0], [-side, 0, 0], [0, 0, 1]])
        turned = [
            replace(p, xyz=turn @ (p.xyz - [x, floor, 0]), matrix=turn @ p.matrix)
            for p in doors
            if (p.xyz[0] - x) * side > 0
        ]
        height = -side * np.array([51, 65]) * 2.5
        line = _roof_samples([(p, *bounds([p])) for p in turned], middle, height, -100)
        widths.extend(-line / 20)
    high = [(p, *bounds([p])) for p in parts if p.xyz[1] < floor - 130]
    top = _roof_samples(high, rear + 0.21, x + np.array([-149, 149]), floor - 130)
    if not np.isfinite([*widths, *top]).all():
        return None
    return {
        "door_half_width_studs": np.round(widths, 3).tolist(),
        "rear_shoulder_plates": np.round((floor - top) / 8, 3).tolist(),
    }
