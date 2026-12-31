"""Try a photo-matched mold on the existing studs of a built-up surface."""

import json
from collections import Counter, defaultdict
from dataclasses import replace

import networkx as nx
import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .fit import verify
from .frames import frame
from .infill import bounds
from .surfaces import crossings
from .workshop import instances


def planes(parts, ids, graph):
    """Split a section at broad coplanar banks of studs, preserving every external joint."""
    banks = defaultdict(list)
    for i in ids:
        p = parts[i]
        for stud in geometry(p.part).studs:
            if stud[4] > -0.999:
                continue
            up = -p.matrix[:, 1]
            pt = p.xyz + p.matrix @ stud[:3]
            banks[(*up.round(4), round(float(pt @ up), 2))].append((i, pt))
    for bank in sorted(banks.values(), key=len, reverse=True):
        if len(bank) < 12:
            break
        support = {i for i, _ in bank}
        root = parts[bank[0][0]]
        # A plate may face sideways or be banked. Resolve bounds in its local frame.
        basis = root.matrix
        origin = bank[0][1]
        local = [
            replace(
                parts[i],
                xyz=basis.T @ (parts[i].xyz - origin),
                matrix=basis.T @ parts[i].matrix,
            )
            for i in ids
        ]
        lo, hi = bounds(local)
        skin = {i for i, h in zip(ids, hi, strict=True) if h[1] <= 0.01}
        if len(skin) < 6 or not nx.node_boundary(graph, skin) <= support:
            continue
        if not nx.is_connected(nx.restricted_view(graph, skin, [])):
            continue
        if any(
            not np.allclose(parts[i].matrix[:, 1], basis[:, 1], atol=0.001)
            for i in skin
        ):
            continue
        colors = Counter(parts[i].color for i in skin)
        shade, count = colors.most_common(1)[0]
        if count < len(skin) * 0.75:
            continue
        selected = [j for j, i in enumerate(ids) if i in skin]
        low, high = lo[selected].min(0), hi[selected].max(0)
        studs = {tuple((basis.T @ (pt - origin)).round(3)) for i, pt in bank}
        yield skin, shade, basis, origin, studs, low, high


def panels(parts, graph):
    """Also try decorative modules carried entirely by a single supporting section."""
    sections = defaultdict(list)
    for i, p in enumerate(parts):
        sections[p.section].append(i)
    yield from sections.items()
    for name, ids in sections.items():
        if not 6 <= len(ids) <= 120 or not all(i in graph for i in ids):
            continue
        neighbors = {parts[i].section for i in nx.node_boundary(graph, ids)}
        if len(neighbors) != 1:
            continue
        carrier = sections[next(iter(neighbors))]
        if len(carrier) + len(ids) > 150:
            continue
        yield name, carrier + ids


def options(parts, pairs, fixture):
    graph = nx.Graph(pairs)
    support, shell = fixture[-2:]
    # The probe's last two placements share a two-plate deck.
    shell_mesh = geometry(shell.part)
    box_center = shell.xyz + shell.matrix @ ((shell_mesh.low + shell_mesh.high) / 2)
    box_center[1] = -16
    extent = abs(shell.matrix) @ (shell_mesh.high - shell_mesh.low)
    contact = geometry(support.part).studs
    feet = support.xyz + contact[:, :3] @ support.matrix.T
    feet[:, 1] = -16
    for name, ids in panels(parts, graph):
        if not 8 <= len(ids) <= 150 or any(parts[i].part == shell.part for i in ids):
            continue
        for skin, color, basis, origin, studs, low, high in planes(parts, ids, graph):
            if any(parts[i].section != name for i in skin):
                continue
            for yaw in (0, 90, 180, -90):
                rot = np.array(frame(yaw=yaw)[1])
                diff = high - low - abs(rot) @ extent
                if abs(diff[0]) > 40.1 or abs(diff[2]) > 40.1:
                    continue
                center = (high + low) / 2
                center[1] = 0
                first = center + rot @ (feet[0] - box_center)
                # Align to the nearest real seat; try offset end positions too.
                for seat in sorted(studs, key=lambda s: (np.linalg.norm(s - first), s)):
                    if np.linalg.norm(seat - first) > 31:
                        break
                    delta = seat - rot @ feet[0]
                    if not all(
                        tuple((delta + rot @ foot).round(3)) in studs for foot in feet
                    ):
                        continue
                    add = [
                        replace(
                            q,
                            section=name,
                            color=color,
                            xyz=origin + basis @ (delta + rot @ q.xyz),
                            matrix=basis @ rot @ q.matrix,
                        )
                        for q in (support, shell)
                    ]
                    rest = [p for i, p in enumerate(parts) if i not in skin]
                    if next(crossings(add + rest, {0, 1}), None) is None:
                        yield (
                            rest + add,
                            {
                                "part": shell.part,
                                "section": name,
                                "removed": len(skin),
                                "turn": yaw,
                            },
                        )
                        break


def candidate(workshop, source, dest, notes):
    if not notes:
        return
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    for code in notes.values():
        sample = workshop.runner.run(code)
        if sample.error or not sample.build:
            continue
        chosen = next(options(parts, pairs, instances(sample.build)), None)
        if chosen:
            if verify(workshop, dest, *chosen):
                return dest
            break
