"""Rebuild the support of a paired hinge as a shorter, wider plate stack."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np

from .drop_fit import HEIGHTS
from .fanfit import hits, make_pose
from .fit import verify
from .infill import bounds
from .surfaces import crossings
from .workshop import instances


def split(parts, graph):
    feet = [
        i
        for i, p in enumerate(parts)
        if p.part == "3937" and "head" in p.section.lower() and p.matrix[1, 1] > 0.999
    ]
    if len(feet) != 2 or not np.allclose(
        abs(parts[feet[0]].xyz - parts[feet[1]].xyz), [0, 0, 40]
    ):
        return
    center = np.mean([parts[i].xyz for i in feet], axis=0) + [0, 24, 0]
    posts = {
        i
        for i, p in enumerate(parts)
        if p.section.lower() == "neck" and p.part in HEIGHTS and p.xyz[0] > center[0]
    }
    rails = {
        i
        for i, p in enumerate(parts)
        if p.section == parts[feet[0]].section and p.part in HEIGHTS
    }
    if rails:
        if any(parts[i].part != "3710" for i in rails):
            return
        # Remove only free-standing capped columns on the side of the move.
        omit = rails.copy()
        for i in posts:
            caps = {
                j for j in graph[i] if parts[j].part == "15068" and graph.degree(j) == 1
            }
            if caps and graph.degree(i) == 2:
                omit.update({i, *caps})
    else:
        omit = {i for i, p in enumerate(parts) if p.section.lower() == "neck"}
        if any(parts[i].part not in HEIGHTS for i in omit):
            return
    if not 1 <= len(omit) <= 32 or any(parts[i].matrix[1, 1] < 0.999 for i in omit):
        return
    mobile = nx.node_connected_component(nx.restricted_view(graph, omit, []), feet[0])
    if (
        feet[1] not in mobile
        or not 20 <= len(mobile) <= 200
        or len(omit | mobile) >= len(graph)
        or not nx.is_connected(nx.restricted_view(graph, omit | mobile, []))
    ):
        return
    surface = max(
        parts[i].xyz[1] + HEIGHTS[parts[i].part]
        for i in omit
        if parts[i].part in HEIGHTS
    )
    if not 8 <= surface - center[1] <= 48:
        return
    return center, surface, omit, mobile, min(rails or omit)


def restore_caps(parts, omit, fixed):
    """Where space allows, mirror a neighboring curve over the vacated supports."""
    templates = [
        p
        for p in fixed
        if p.part == "15068" and p.section.lower() == "neck" and p.matrix[1, 1] > 0.999
    ]
    if not templates:
        return fixed
    for i in sorted(omit):
        post = parts[i]
        if post.part != "3003":
            continue
        template = min(templates, key=lambda p: np.linalg.norm(post.xyz - p.xyz))
        if abs(template.xyz[1] - post.xyz[1] - 24) > 0.01:
            continue
        cap = replace(template, xyz=post.xyz)
        if not hits(make_pose([post, cap]), fixed, *bounds(fixed)):
            fixed = fixed + [replace(post, color=cap.color), cap]
    return fixed


def proposal(parts, graph):
    mount = split(parts, graph)
    if not mount:
        return
    center, surface, omit, mobile, base = mount
    fixed = [p for i, p in enumerate(parts) if i not in omit | mobile]
    low, high = bounds(fixed)
    for dx in (40, 20):
        for levels in (1, 2, 3):
            for dz in (0, 20, -20, 40):
                delta = np.array([dx, surface - center[1] - levels * 8, dz])
                moved = [
                    replace(parts[i], xyz=parts[i].xyz + delta) for i in sorted(mobile)
                ]
                if hits(make_pose(moved), fixed, low, high):
                    continue
                for offset in (-10, 10):
                    deck = [
                        replace(
                            parts[base],
                            part="3031",
                            xyz=center + delta + [offset, 8 * h, 0],
                        )
                        for h in reversed(range(levels))
                    ]
                    if hits(make_pose(deck), fixed, low, high) or next(
                        crossings(deck + moved, set(range(levels))), None
                    ):
                        continue
                    return restore_caps(parts, omit, fixed + deck + moved), {
                        "shift": delta.tolist(),
                        "levels": levels,
                        "removed": sorted(omit),
                    }


def candidate(workshop, source, dest):
    script = source / "build.py"
    if not script.exists() or not (source / "parts.json").exists():
        return
    stock = json.loads((source / "parts.json").read_text())
    if stock["counts"].get("3937", 0) < 2:
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    trial = proposal(instances(result.build), nx.Graph(stock["joints"]))
    if trial and verify(workshop, dest, *trial):
        return dest
