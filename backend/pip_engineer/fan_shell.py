"""Reuse neighboring tapered branches and bridge exposed fan roots."""

import json
from dataclasses import replace
from math import atan2, degrees

import networkx as nx
import numpy as np

from .fan_cover import cover, rank, supports
from .fanfit import hits, make_pose, neighbors
from .fit import verify
from .frames import frame
from .infill import bounds, sites
from .workshop import instances


def transplant(parts, groups, target, donor, angle):
    """Preserve the donor's internal joints, turning around the receiving stud."""
    pivot = parts[target]
    source = parts[donor]
    first = parts[groups[donor][0]]
    current = degrees(atan2(first.matrix[1, 0], first.matrix[0, 0]))
    rotation = np.array(frame(roll=angle - current)[1])
    section = parts[groups[target][0]].section
    return [
        replace(
            parts[i],
            section=section,
            xyz=pivot.xyz + rotation @ (parts[i].xyz - source.xyz),
            matrix=rotation @ parts[i].matrix,
        )
        for i in groups[donor]
    ]


def fans(parts, pairs):
    groups, edges = neighbors(parts, pairs)
    for cluster in nx.connected_components(nx.Graph(edges)):
        if len(cluster) < 5:
            continue
        ordered = sorted(cluster, key=lambda i: parts[i].xyz[1])
        rails = [parts[groups[i][0]] for i in ordered]
        sign = int(np.sign(rails[0].matrix[0, 0]))
        if not sign or any(
            sign * p.matrix[0, 0] < 0.45 or p.matrix[2, 1] < 0.999 for p in rails
        ):
            continue
        if parts[ordered[-1]].xyz[1] - parts[ordered[0]].xyz[1] < 140:
            continue
        yield sign, ordered, groups


def rails(parts, anchors, sign):
    """Find a flat run of three tiles immediately inboard of the pivots."""
    center = np.mean([parts[a].xyz for a in anchors], axis=0)
    strips = {
        tuple(p.xyz): i
        for i, p in enumerate(parts)
        if p.part == "2431" and p.matrix[2, 1] > 0.999 and abs(p.matrix[1, 0]) > 0.999
    }
    for pos, i in strips.items():
        x, y, z = pos
        if not (60 < sign * (center[0] - x) < 150 and abs(center[1] - y) < 170):
            continue
        sequence = [strips.get((x, y + d, z)) for d in [-80, 0, 80]]
        if None in sequence or len({parts[j].color for j in sequence}) != 1:
            continue
        slopes = [
            j
            for j, p in enumerate(parts)
            if p.part == "11477"
            and p.matrix[2, 1] > 0.999
            and sign * (p.xyz[0] - x) in (20, 40)
            and abs(p.xyz[1] - y) <= 110
            and p.xyz[2] == z + 8
        ]
        if len(slopes) >= 4:
            return parts[i], set(sequence + slopes)


def bridge(parts, tile, sign):
    low, high = bounds(parts)
    x, y, z = tile.xyz
    pool = {
        tuple(pt): i
        for i, pt, rear in sites(parts, low, high)
        if not rear
        and 0 <= sign * (pt[0] - x) <= 40
        and abs(pt[1] - y) <= 160
        and pt[2] == z + 8
    }
    center = tile.xyz + [10 * sign, 0, 0]
    for _, (idx, pt, tip, angle, side, start) in rank(pool, sign, center, 12)[:40]:
        if tip is None or not 15 <= abs(angle) <= 30:
            continue
        p = parts[idx]
        for lift in (3, 4, 5):
            posts = []
            for point in [pt, tip]:
                if lift == 3:
                    posts.append(
                        replace(
                            p,
                            part="3062b",
                            xyz=point - [0, 0, 24],
                            matrix=np.array(frame(pitch=90)[1]),
                        )
                    )
                else:
                    posts.extend(supports(p, point, lift))
            skin = posts + list(
                cover(p, pt, angle, lift, start, 12, side, sign, tile.color, 0)
            )
            if not hits(make_pose(skin), parts, low, high):
                return skin
    return []


def lowered(parts, pairs, panels):
    """Move only separate panels hung from a pair of side studs."""
    graph = nx.Graph(pairs)
    mounts = []
    for i, j in pairs:
        if parts[j].part == "87087":
            i, j = j, i
        if (
            parts[i].part == "87087"
            and parts[i].matrix[1, 1] > 0.999
            and parts[j].matrix[2, 1] > 0.999
        ):
            graph.remove_edge(i, j)
            mounts.append(j)
    trial = list(parts)
    omit = set()
    for sign, anchors, _ in panels:
        group = nx.node_connected_component(graph, anchors[0])
        if (
            len(group) > len(parts) // 3
            or not group.issuperset(anchors)
            or len(group.intersection(mounts)) != 2
        ):
            return parts, set()
        # Remove only a small rear infill panel hanging from one round post.
        for i in sorted(group):
            p = parts[i]
            if p.part != "4073" or p.matrix[2, 1] < 0.999:
                continue
            for j in list(graph[i]):
                if parts[j].part == "4073" or parts[j].matrix[2, 1] < 0.999:
                    continue
                graph.remove_edge(i, j)
                rear = nx.node_connected_component(graph, i)
                graph.add_edge(i, j)
                if (
                    parts[j].xyz[2] < p.xyz[2]
                    and j not in rear
                    and len(rear) <= 12
                    and all(
                        parts[h].part in {"4073", "3832", "3069b", "93273"}
                        for h in rear
                    )
                ):
                    omit.update(rear)
        pitch = parts[anchors[1]].xyz[1] - parts[anchors[0]].xyz[1]
        drop = 20 * min(3, max(1, round(pitch / 20)))
        for i in group:
            trial[i] = replace(parts[i], xyz=parts[i].xyz + [0, drop, 0])
    return trial, omit


def sculpt(parts, pairs, drop=False):
    panels = list(fans(parts, pairs))
    if len(panels) != 2 or {p[0] for p in panels} != {1, -1}:
        return
    trial, omit = lowered(parts, pairs, panels) if drop else (parts, set())
    if drop and trial is parts:
        return
    strips = []
    tips = []
    for sign, anchors, groups in panels:
        found = rails(trial, anchors, sign)
        if not found:
            return
        tile, remove = found
        strips.append((tile, sign))
        omit.update(remove)
        donor = next((a for a in anchors if trial[groups[a][0]].part == "3832"), None)
        if donor is None:
            return
        for index, a in enumerate(anchors[:2]):
            base = trial[groups[a][0]]
            if base.part not in ("3020", "3795", "3832"):
                return
            use = donor if base.part == "3020" else a
            slope = (18, 7)[index]
            angle = -slope if sign > 0 else slope - 180
            tips.extend(transplant(trial, groups, a, use, angle))
            omit.update(groups[a])
    from .side_trim import finish

    graph = nx.Graph(pairs)
    graph.add_nodes_from(range(len(parts)))
    edits, remove, extra = finish(parts, graph)
    if any(trial[i] is not parts[i] for i in remove | edits.keys()):
        return
    omit.update(remove)
    result = [p for i, p in enumerate(trial) if i not in omit and i not in edits] + tips
    for tile, sign in strips:
        skin = bridge(result, tile, sign)
        if not skin:
            return
        result.extend(skin)
    return result + list(edits.values()) + extra


def candidates(workshop, source, dest):
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not path.is_file() or not (source / "parts.json").is_file():
        return []
    result = workshop.runner.run(path.read_text())
    if result.error or not result.build:
        return []
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    options = []
    for drop in (False, True):
        trial = sculpt(parts, pairs, drop)
        if not trial:
            continue
        folder = dest / ("lower" if drop else "swept")
        if verify(workshop, folder, trial, {"lowered": drop, "two_post_covers": 2}):
            options.append(folder)
            if drop:
                from .display_height import highlights, raised, ripples

                for name, step in [
                    ("raised", raised),
                    ("crests", ripples),
                    ("graduated", graduated),
                    ("highlights", highlights),
                ]:
                    child = step(workshop, folder, dest / name)
                    if not child:
                        break
                    options.append(child)
                    folder = child
                else:
                    from .shells import forked

                    fork = forked(workshop, folder, dest / "forked")
                    if fork:
                        options.append(fork)
                    vertical = restore_trim(
                        workshop, folder, dest / "vertical", parts, pairs
                    )
                    if vertical:
                        options.append(vertical)
    # Limit image count in the final comparison.
    return options[-3:]


def graduated(workshop, source, dest):
    """Reuse long, medium and short branches at seven existing pivots."""
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    pairs = json.loads((source / "parts.json").read_text())["joints"]
    omit = set()
    extras = []
    for sign, anchors, groups in fans(parts, pairs):
        if len(anchors) != 7:
            continue
        rails = [parts[groups[i][0]].part for i in anchors]
        if rails[0] != "3832" or rails[3] != "3795" or rails[-2:] != ["3020", "3020"]:
            continue
        for target, (donor, slope) in enumerate(
            ((0, 3), (3, -6), (3, -13), (3, -19), (5, -28), (6, -44)), 1
        ):
            angle = -slope if sign > 0 else slope - 180
            extras.extend(
                transplant(parts, groups, anchors[target], anchors[donor], angle)
            )
            omit.update(groups[anchors[target]])
    if not extras:
        return
    trial = [p for i, p in enumerate(parts) if i not in omit] + extras
    if verify(workshop, dest, trial, {"graduated": True, "parent": source.name}):
        return dest


def restore_trim(workshop, source, dest, original, pairs):
    """Restore original vertical tiles relative to the shifted pivot row."""
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts = instances(result.build)
    joints = json.loads((source / "parts.json").read_text())["joints"]
    graph = nx.Graph(joints)
    panels = {sign: a for sign, a, _ in fans(parts, joints)}
    remove = set()
    for i, p in enumerate(parts):
        if (
            p.part != "2445"
            or p.matrix[2, 1] < 0.999
            or abs(p.matrix[1, 0]) < 0.8
            or i not in graph
        ):
            continue
        group = set(nx.single_source_shortest_path_length(graph, i, cutoff=2))
        remove.update(
            j
            for j in group
            if parts[j].part in ("2445", "3062b", "15068", "11477", "3021")
        )
    if len(remove) != 34:
        return
    extras = []
    for sign, a, _ in fans(original, pairs):
        found = rails(original, a, sign)
        if not found or sign not in panels:
            return
        delta = parts[panels[sign][0]].xyz - original[a[0]].xyz
        extras.extend(
            replace(original[j], xyz=original[j].xyz + delta) for j in sorted(found[1])
        )
    trial = [p for i, p in enumerate(parts) if i not in remove] + extras
    if extras and verify(
        workshop, dest, trial, {"parent": source.name, "trim": "vertical"}
    ):
        return dest
