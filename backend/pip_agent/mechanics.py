"""Advisory Technic checks using measured seats and the current assembly graph."""

from __future__ import annotations

import re
from collections import Counter

import networkx as nx
import numpy as np
from scipy.spatial import cKDTree

from .checks import Issue
from .fits import OFF_LINE, PARALLEL, shaft_station
from .shape import STUD

FRAME = ("Technic Beam ", "Technic Brick ", "Technic Frame ", "Technic Liftarm ")
# Standard spur gears and double bevels can mesh on parallel shafts. Single
# bevel, worm, crown, clutch and planetary gears need different geometry.
GEAR = re.compile(r"Technic Gear (8|12|16|20|24|28|36|40) Tooth(?: Double Bevel| Reinforced| with Single Axle Hole)?$")
SHAFT = re.compile(r"Technic Axle \d+(?:\.\d+)?(?: Notched| with Stop)?$")


def _gear_warnings(rows, gears):
    if len(gears) < 2:
        return
    ids = list(gears)
    centers = np.array([rows[i].position for i in ids], dtype=float)
    axes = [np.reshape(rows[i].matrix, (3, 3))[:, 2] for i in ids]
    tree = cKDTree(centers)
    # One stud of pitch diameter per eight teeth. Only consider a likely
    # mesh within half a stud of nominal spacing and in the same tooth plane.
    for a, i in enumerate(ids):
        for b in sorted(tree.query_ball_point(centers[a], 5.5 * STUD)):
            if b <= a or abs(axes[a] @ axes[b]) < PARALLEL:
                continue
            delta = centers[b] - centers[a]
            offset = delta @ axes[a]
            if abs(offset) > STUD / 4:
                continue
            j = ids[b]
            actual = np.linalg.norm(delta - offset * axes[a]) / STUD
            ideal = (gears[i] + gears[j]) / 16
            if 0.05 < abs(actual - ideal) <= 0.5:
                yield Issue("gear_spacing", f"#{i} and #{j} are {actual:.2f} studs apart. "
                            f"If meshed, space their axes {ideal:g} studs apart.", (i, j))


def _hinge_warnings(names, fits, studded):
    # Removing a lone pin disconnects the frame. A brace or another pin
    # supplies a second path. Frictionless pivot pins are usually deliberate.
    pins = {i for i, name in enumerate(names) if name.startswith("Technic Pin ") and "with Friction" in name}
    if not pins:
        return
    graph = nx.Graph()
    graph.add_edges_from(fits)
    graph.add_edges_from(tuple(pair) for pair in studded)
    bridges = {frozenset(edge) for edge in nx.bridges(graph)}
    for pin in sorted(pins.intersection(graph)):
        beams = sorted(i for i in graph[pin] if names[i].startswith(FRAME))
        if len(beams) != 2 or frozenset((pin, beams[0])) not in bridges:
            continue
        a, b = beams
        yield Issue("single_pin", f"#{a} and #{b} can pivot on pin #{pin}. "
                    "For a rigid joint, add a second pin or brace.", (a, pin, b))


def _seat_kind(library, part, origin, axis):
    """Identify the bore on this shaft even when a beam has several kinds of hole."""
    frame = np.reshape(part.matrix, (3, 3))
    for hole in library.ports(part.part):
        if hole.kind not in {"pin_hole", "axle_hole"} or abs(axis @ (frame @ hole.axis)) < PARALLEL:
            continue
        delta = frame @ hole.position + part.position - origin
        if np.linalg.norm(delta - axis * (delta @ axis)) <= OFF_LINE:
            return hole.kind
    return None


def _shaft_warnings(library, rows, names, stacks):
    for i, seats in sorted(stacks.items()):
        if not SHAFT.fullmatch(names[i]):
            continue
        shaft = rows[i]
        port = next((p for p in library.ports(shaft.part) if p.kind == "axle"), None)
        if port is None:
            continue
        rotation = np.reshape(shaft.matrix, (3, 3))
        axis = rotation @ port.axis
        origin = rotation @ port.position + shaft.position
        bearings, stops, rotors = [], [], []
        if names[i].endswith(" with Stop"):
            # The stopped end of the working shaft is closer to the part origin.
            ends = (origin, origin + axis * port.length)
            stop = min(ends, key=lambda x: np.linalg.norm(x - shaft.position))
            stops.append(shaft_station(stop, axis))
        for station, j in seats:
            name = names[j]
            if name.startswith(("Technic Gear ", "Wheel ")):
                rotors.append((station, j))
            if name.startswith("Technic Bush "):
                stops.append(station)
                continue
            kind = _seat_kind(library, rows[j], origin, axis)
            if name.startswith(FRAME):
                if kind == "axle_hole":
                    # The frame keys the shaft in place. It is not a free rotating axle.
                    break
                if kind == "pin_hole":
                    bearings.append(station)
            elif kind == "axle_hole":
                stops.append(station)
        else:
            if bearings:
                # A collar between bearings prevents complete escape in either direction.
                if not stops or min(stops) >= max(bearings) or max(stops) <= min(bearings):
                    yield Issue("loose_axle", f"Axle #{i} may slide out. Add a bush on the unrestrained side.", (i,))
            for station, j in rotors:
                if not bearings or (len(bearings) == 1 and abs(station - bearings[0]) > 2 * STUD):
                    yield Issue("rotor_support", f"Check support for #{j} on axle #{i}. "
                                "Add a nearby frame bearing if it turns under load.", (i, j))


def mechanical_warnings(library, rows, fits, studded, stacks):
    """Return one representative warning per category, with repeat counts."""
    names = [library.description(p.part).lstrip("~_=") for p in rows]
    gears = {i: int(match[1]) for i, name in enumerate(names) if (match := GEAR.fullmatch(name))}
    counts, first = Counter(), {}
    for findings in (_gear_warnings(rows, gears), _hinge_warnings(names, fits, studded),
                     _shaft_warnings(library, rows, names, stacks)):
        for issue in findings:
            first.setdefault(issue.kind, issue)
            counts[issue.kind] += 1
    for kind, issue in first.items():
        extra = counts[kind] - 1
        yield Issue(kind, issue.message + (f" ({extra} more)" if extra else ""), issue.placements)
