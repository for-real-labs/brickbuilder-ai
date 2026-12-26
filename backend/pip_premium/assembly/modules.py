"""Check immutable, independently built sections and retain their assembly order in the guide."""

from dataclasses import dataclass, replace

import numpy as np

from ..geometry import boxes, expand, poses, sections
from . import Move, _directions, inspect, row
from .fit import DualResolutionBodies, contacts, key


@dataclass(frozen=True)
class Section:
    parts: list
    moves: tuple[Move, ...]
    bounds: list
    outward: tuple | None


@dataclass(frozen=True)
class MountedSections:
    """One design instance realized as independently verified, separately installed units."""

    sections: tuple[Section, ...]

    @property
    def parts(self):
        return [piece for section in self.sections for piece in section.parts]

    @property
    def bounds(self):
        bounds = np.array([section.bounds for section in self.sections])
        return [float((min if i in (0, 1, 4) else max)(values)) for i, values in enumerate(bounds.T)]


def physical(instances):
    """Only connected sections may appear as individual builds in a model or guide."""
    return [unit for item in instances for unit in (item.sections if isinstance(item, MountedSections) else [item])]


def _mount(profiles, parts, split, outward=None):
    links = contacts(parts, profiles)
    fixed = set(range(split))
    moving = range(split, len(parts))
    joints = [axes for i in moving for j, axes in links[i].items() if j in fixed]
    if not joints:
        raise ValueError("Add a real connector across the section boundary.")
    bodies = DualResolutionBodies(parts, profiles)
    for axis in sorted(set.intersection(*joints)):
        if outward is not None and np.dot(axis, outward) < 0.9999:
            continue
        if all(bodies.blocker(i, axis, fixed) is None for i in moving):
            return axis
    raise ValueError(
        "The section cannot slide into place intact. Align all mounts and clear the insertion path."
    )


def _offset(moves, start):
    return tuple(
        Move(tuple(i + start for i in move.members), move.outward, _offset(move.children, start))
        for move in moves
    )


def _verify(result, parts, label):
    if not result.instructions:
        raise ValueError(f"{label}: {result.report['error']}")
    if poses(expand(sections(result.instructions))) != poses(parts):
        raise ValueError(f"{label}: instruction geometry mismatch.")


class LooseSection(ValueError):
    """An isolated design has detached groups with measured connector offsets."""

    def __init__(self, result):
        super().__init__(f"Section alone: {result.report['error']}")
        self.repairs = result.repairs


def check(studio, previous, parts, *, outward=None, explain=False):
    """Only the caller can commit this proposal. A failed repeat leaves the prefix unchanged."""
    solo = inspect(studio.profiles, parts, studio.validate_parts, dual=True)
    if explain and solo.repairs and len(solo.repairs["groups"]) > 1:
        raise LooseSection(solo)
    _verify(solo, parts, "Section alone")
    fixed = [piece for unit in previous for piece in unit.parts]
    direction = None
    if fixed:
        combined = fixed + parts
        whole = inspect(studio.profiles, combined, studio.validate_parts, dual=True)
        _verify(whole, combined, "Combined model")
        direction = _mount(studio.profiles, combined, len(fixed), outward)
    lo, hi = boxes(studio.lib, parts).transpose(1, 0, 2)
    x, y, z = lo.min(axis=0)
    right, bottom, back = hi.max(axis=0)
    bounds = np.round([x / 20, z / 20, right / 20, back / 20, -bottom / 8, -y / 8], 2).tolist()
    return Section(parts, _offset(solo.moves, len(fixed)), bounds, direction)


def mounting_studs(profiles, parts, box):
    """List nearby upward studs without a mated socket. Insertion still requires full validation."""
    left, front, width, depth, floor, _ = box
    engaged = {}
    contacts(parts, profiles, engaged)
    used = set().union(*engaged.values())
    sites = set()
    for part in parts:
        for port in profiles.get(part.name).ports:
            if port.kind != "stud" or (part.rotation @ port.axis)[1] > -0.9999:
                continue
            point = part.xyz + part.rotation @ port.point
            if key(point) in used:
                continue
            x, y, z = point
            x, z, h = float(x / 20 - 0.5), float(z / 20 - 0.5), float(-y / 8)
            if left - 1 <= x <= left + width and front - 1 <= z <= front + depth:
                sites.add((round(x, 2), round(z, 2), round(h, 2)))
    return sorted(sites, key=lambda site: (abs(site[2] - floor), site))[:48]


def translate(parts, dx):
    return [replace(piece, xyz=piece.xyz + [20 * dx, 0, 0]) for piece in parts]


def model(units, lift=False):
    def ref(name):
        return f"1 16 0 0 0 1 0 0 0 1 0 0 0 1 {name}.ldr"

    units = physical(units)
    names = [f"unit{i}" for i in range(len(units))]
    lines = ["0 FILE premium.ldr"]
    if lift:
        lines.extend([ref("stand"), ref("object"), "0 FILE stand.ldr", ref(names[0]), "0 FILE object.ldr"])
        lines.extend(map(ref, names[1:]))
    else:
        lines.extend(map(ref, names))
    for name, unit in zip(names, units):
        lines.append(f"0 FILE {name}.ldr")
        lines.extend(map(row, unit.parts))
    return "\n".join([*lines, "0 NOFILE", ""])


def guide(studio, units):
    """Each child uses its verified solo steps. Mount it on its verified outward axis."""
    parts = []
    moves = []
    for unit in physical(units):
        first = len(parts)
        parts.extend(unit.parts)
        if first:
            moves.append(Move(tuple(range(first, len(parts))), unit.outward, unit.moves))
        else:
            moves.extend(unit.moves)
    links = contacts(parts, studio.profiles)
    _, text = _directions(parts, moves, links, DualResolutionBodies(parts, studio.profiles))
    if poses(expand(sections(text))) != poses(expand(sections(studio.ws.read("model.mpd")))):
        raise ValueError("Final section guide does not reproduce the model.")
    return text
