"""Derive grid placement from an actual mating plane, including overhangs."""

import json
import re
from collections import Counter
from math import ceil

import numpy as np

from .. import grid
from ..assembly import inspect, modules
from ..geometry import Piece
from .shapes import SHAPES

# Only names which the grid already knows how to seat. Older LDraw
# numbers can refer to genuinely different molds, even within this set.
_GRID_NAMES = {
    pid[:-1]: pid
    for pid in (*grid.P.values(), *grid.T.values(), *grid.S)
    if isinstance(pid, str) and re.fullmatch(r"[0-9]+[a-z]", pid)
}


def grid_redirects(studio, code):
    """Resolve official identity redirects only. Never infer a mold from the suffix."""
    requested = _GRID_NAMES.keys() & set(re.findall(r"\b\d{3,7}\b", code))
    if not requested or "refs/inventory.csv" in studio.ws.references:
        return {}
    stock = json.loads(studio.ws.read("refs/stock.json"))
    names = {}
    for old in sorted(requested):
        new = _GRID_NAMES[old]
        path = studio.lib.files.get(old + ".dat")
        if old in stock or not stock.get(new) or path is None:
            continue
        lines = path.read_text().splitlines()
        if not lines or lines[0].strip() != "0 ~Moved to " + new:
            continue
        physical = [line.split() for line in lines if line.strip() and line.split()[0] != "0"]
        identity = f"1 16 0 0 0 1 0 0 0 1 0 0 0 1 {new}.dat".split()
        if physical == [identity]:
            names[old] = new
    return names


def suggestions(studio, query, limit):
    """Avoid proposing incomplete assembly components without a supported joint."""
    available = {}
    for name, title in studio.search_parts_semantic(query, limit=limit * 2).items():
        try:
            if not studio.profiles.get(name).ports and name not in studio.profiles.wheels.names:
                continue
            studio.lib.bounds(name)
        except (KeyError, ValueError):
            continue
        available[name] = title
        if len(available) == limit:
            break
    return available


def scale_suggestions(studio, query, topics, limit=8):
    """Prefer a gridded example of each fitting. Keep explicit part requests first."""
    if limit < 1:
        return {}
    names = {}
    requested = re.findall(r"\b\d{3,7}[a-z]?\.dat\b", query.lower())
    if requested:
        explicit = suggestions(studio, " ".join(requested), limit)
        names.update((name, explicit[name]) for name in requested if name in explicit)
    for topic in list(dict.fromkeys(topics))[:limit]:
        if len(names) == limit:
            break
        matches = suggestions(studio, topic, limit=5)
        if matches:
            name = min(matches, key=lambda k: k[:-4] not in SHAPES and k[:-4] not in grid.S)
            names[name] = matches[name]
    return names or suggestions(studio, query, limit)


def _seat_probe(studio, name, sockets):
    """Test a central socket on one real 1x1 plate, without consuming job inventory.

    This qualifies a shortcut, never a build. Actual colors, quantities,
    occupied sockets, loading and the complete installation are checked later.
    """
    if "3024.dat" not in studio.lib.titles:
        return False
    point = min(sockets, key=lambda v: np.linalg.norm(v[[0, 2]]))
    base = Piece("3024.dat", 0, np.zeros(3), np.eye(3))
    candidate = Piece(name, 0, -point, np.eye(3))
    parts = [base, candidate]
    try:
        return bool(
            inspect(studio.profiles, parts, dual=True).instructions
            and modules._mount(studio.profiles, parts, 1) == (0, -1, 0)
        )
    except ValueError:
        return False


def footprint(studio, name):
    """Return grid.q metadata only for level underside sockets on a common stud lattice.

    Socket centres land on stud centres and plastic remains inside the reserved
    bounding box. Hand-measured rules take precedence. Non-level mounts and
    parts which protrude below their seating plane still require snap or add.
    """
    if name[:-4] in grid.S or name[:-4] in SHAPES:
        return None
    sockets = np.array(
        [
            port.point
            for port in studio.profiles.get(name).ports
            if port.kind == "socket" and np.allclose(port.axis, [0, 1, 0])
        ]
    )
    if not len(sockets):
        return None
    lo, hi = studio.lib.bounds(name)
    seat = float(sockets[0, 1])
    if abs(hi[1] - seat) > 0.025 or np.any(abs(sockets[:, 1] - seat) > 0.025):
        return None
    offsets, sizes = [], []
    for axis in (0, 2):
        base = 10 - float(sockets[0, axis])
        offset = base + 20 * ceil((-float(lo[axis]) - base - 0.025) / 20)
        grid_coords = (sockets[:, axis] + offset - 10) / 20
        if np.any(abs(grid_coords - grid_coords.round()) > 0.001):
            return None
        offsets.append(offset / 20)
        sizes.append(ceil((float(hi[axis]) + offset - 0.025) / 20))
    if min(sizes) > 0 and _seat_probe(studio, name, sockets):
        return (*sizes, seat / 8, *offsets)
    return None


def requested_shapes(studio, code):
    """Measure only part IDs in this script or its task context, without evaluating any code."""
    inventory = json.loads(studio.ws.read("refs/stock.json"))
    requested = dict.fromkeys(re.findall(r"\b[0-9]{3,7}[a-z0-9]{0,5}\b", code))
    names = [pid + ".dat" for pid in requested if pid in inventory and pid + ".dat" not in studio.fittings]
    if names:
        studio.measure_joints(" ".join(names[:32]))
    return {
        name[:-4]: dims
        for name in studio.fittings
        if name[:-4] in inventory and name[:-4] in requested and (dims := footprint(studio, name))
    }


def body_heights(studio, measured):
    """Reserve plastic above the seating plane independently of LDraw's origin.

    A molded element may use an origin partway up its body. Stud tips on an
    actual top connection can extend four LDU into the next plate. Any other
    protrusion needs its own course, including on offset and rotated parts.
    """
    heights = {}
    for pid, (_, _, seat, *_) in measured.items():
        name = pid + ".dat"
        top = float(studio.lib.bounds(name)[0, 1])
        for port in studio.profiles.get(name).ports:
            if (
                port.kind == "stud"
                and np.allclose(port.axis, [0, -1, 0])
                and abs(port.point[1] - top - 4) <= 0.025
            ):
                top = float(port.point[1])
                break
        heights[pid] = max(1, ceil(seat - (top + 0.025) / 8))
    return heights


def capacity(studio, parts, maximum):
    """Preserve the size gate and reveal material errors hidden by that first failure."""
    colors = json.loads(studio.ws.read("refs/stock.json"))
    lots = Counter((p.name.removesuffix(".dat"), p.color) for p in parts)
    short = [(pid, c, n) for (pid, c), n in lots.most_common() if c not in colors.get(pid, ())]
    report = (
        f"Packed {len(parts)} pieces before extra braces. Maximum {maximum}. "
        f"Remove at least {max(0, len(parts) - maximum)}. Frequent lots (part,color): {lots.most_common(4)}. "
        "Use smaller spans, fewer thin color layers and broad bonded courses. Keep the focal features."
    )
    if short:
        report += (
            " Also unavailable (ID/color x count), choose only permitted finishes or rebuild the mount: "
        )
        report += ", ".join(f"{pid}/{color} x{n}" for pid, color, n in short[:4])
    return report
