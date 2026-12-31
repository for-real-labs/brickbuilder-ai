"""Try a named molded detail in place of a small built-up side attachment."""

import json
import re
from dataclasses import replace

import networkx as nx
import numpy as np

from .fanfit import hits, make_pose
from .fit import verify
from .frames import frame
from .infill import bounds
from .surfaces import crossings
from .workshop import instances

# Parts with an end stud pointing along local -Z, paired with a display color.
MOLDS = {"fish": ("64648", 179)}


def allowed(data):
    stock = data.get("inventory")
    return not stock or any(pid == MOLDS["fish"][0] for pid, _, _ in stock)


def bracket(root, mold, n, spin):
    """The rear socket of a headlight brick accepts the round brick's hollow stud.
    Insert the detail's stud into the open bottom of the round brick.
    """

    def add(pid, x, y, matrix, color):
        return replace(
            root,
            part=pid,
            xyz=root.xyz + root.matrix @ [x, y, 0],
            matrix=root.matrix @ matrix,
            color=color,
        )

    for i in range(n):
        yield add("4073", 0, -8 * i, np.eye(3), root.color)
    h = -8 * (n - 1)
    yield add("4070", 0, h - 24, np.array(frame(yaw=90)[1]), root.color)
    yield add("98138", 0, h - 32, np.eye(3), root.color)
    yield add("3062b", 10, h - 14, np.array(frame(roll=-90)[1]), root.color)
    yield add(
        mold[0],
        34,
        h - 14,
        np.array(frame(yaw=90)[1]) @ np.array(frame(roll=spin)[1]),
        mold[1],
    )


def attachments(parts, pairs):
    graph = nx.Graph(pairs)
    for name in sorted({p.section for p in parts}):
        words = re.split("[^a-z]+", name.lower())
        mold = next((MOLDS[s] for s in words if s in MOLDS), None)
        if not mold:
            continue
        group = {i for i, p in enumerate(parts) if p.section == name}
        if not 4 <= len(group) <= 20 or any(parts[i].part == mold[0] for i in group):
            continue
        links = list(nx.edge_boundary(graph, group))
        if len(links) != 1:
            continue
        root = parts[links[0][0]]
        if root.part == "4073" and root.matrix[2, 1] > 0.999:
            yield group, root, mold


def extended(root, mold, n, backing):
    """Offset a tile over the exposed bracket to hide the long support."""
    items = list(bracket(root, mold, n, -90))
    for p in items[:n]:
        yield replace(p, color=backing)
    brick, cap, round_brick, detail = items[n:]
    yield replace(brick, color=25)
    yield replace(
        cap,
        part="3023",
        color=backing,
        xyz=cap.xyz + root.matrix[:, 2] * 10,
        matrix=root.matrix @ frame(yaw=-90)[1],
    )
    yield replace(round_brick, color=25)
    yield detail
    yield replace(cap, color=0, xyz=cap.xyz + root.matrix @ [0, -8, 20])


def candidate(workshop, source, dest):
    script = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not script.is_file() or not (source / "parts.json").is_file():
        return
    stock = json.loads((source / "parts.json").read_text())
    if not any(
        set(re.split("[^a-z]+", s.lower())) & MOLDS.keys()
        for s in stock.get("sections", {})
    ):
        return
    result = workshop.runner.run(script.read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    for group, root, mold in attachments(parts, stock["joints"]):
        rest = [p for i, p in enumerate(parts) if i not in group]
        low, high = bounds(rest)
        if sum(parts[i].part == "4073" for i in group) >= 6:
            backing = next(
                (
                    p.color
                    for p in rest
                    if p.part == "3937" and "head" in p.section.lower()
                ),
                root.color,
            )
            for n in range(3, 8):
                extra = list(extended(root, mold, n, backing))
                if next(crossings(extra + rest, set(range(len(extra)))), None) is None:
                    if verify(
                        workshop,
                        dest,
                        rest + extra,
                        {"replaced": root.section, "part": mold[0], "lift": n},
                    ):
                        return dest
                    return
        for n in range(1, 6):
            for spin in (-90, 90, 0, 180):
                extra = list(bracket(root, mold, n, spin))
                if hits(make_pose(extra), rest, low, high) or next(
                    crossings(extra), None
                ):
                    continue
                if verify(
                    workshop,
                    dest,
                    rest + extra,
                    {
                        "replaced": root.section,
                        "part": mold[0],
                        "lift": n,
                        "spin": spin,
                    },
                ):
                    return dest
                return
