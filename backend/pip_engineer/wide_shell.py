"""Fit a photo-retrieved single shell in place of a wide parametric cover."""

from dataclasses import replace

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .footprint import grid
from .frames import frame
from .sculpture import cover_layout


def skin(parts, anchor):
    """Match the complete cover in its local frame, including its underside."""
    p = parts[anchor]
    origin = p.xyz + p.matrix @ [30, 32, 0]
    found = set()
    for pid, x, h, z, yaw in cover_layout(True):
        xyz = origin + p.matrix @ [20 * x, -8 * h, 20 * z]
        rot = p.matrix @ frame(yaw=yaw)[1]
        index = next(
            (
                i
                for i, q in enumerate(parts)
                if q.part == pid
                and q.color == p.color
                and np.allclose(q.xyz, xyz, atol=0.01)
                and np.allclose(q.matrix, rot, atol=0.0001)
            ),
            None,
        )
        if index is None or index in found:
            return
        found.add(index)
    return origin, found


def substitute(parts, graph, suggestions):
    if not suggestions:
        return [], {}
    for i, p in enumerate(parts):
        if p.part != "50956":
            continue
        match = skin(parts, i)
        if not match:
            continue
        origin, removed = match
        # Do not remove pieces carrying additional decoration.
        if any(
            not set(graph[j]) <= removed
            for j in removed
            if parts[j].part not in {"3020", "3710"}
        ):
            continue
        for pid in suggestions:
            mesh = geometry(pid)
            if (
                grid(mesh) != (4, 2)
                or not np.allclose(mesh.high, [60, 48, 20])
                or not np.allclose(mesh.low, [-60, -4, -180])
            ):
                continue
            top = origin + p.matrix[:, 2] * 30
            changed = [
                replace(p, part=pid, xyz=top - p.matrix[:, 1] * 48),
                replace(p, part="3001", xyz=top - p.matrix[:, 1] * 24),
            ]
            for side in [-1, 1]:
                for z, angle in [(-20, 0), (-100, 180)]:
                    changed.append(
                        replace(
                            p,
                            part="61678",
                            xyz=top + p.matrix @ [side * 70, -24, z],
                            matrix=p.matrix @ frame(yaw=angle)[1],
                        )
                    )
            return changed, {
                "part": pid,
                "replaced": sorted(removed),
                "source": "photo footprint",
            }
    return [], {}
