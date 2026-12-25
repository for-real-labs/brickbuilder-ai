"""Independently install the public STEP sequence, including intact subassemblies."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from ..assembly import _instruction
from ..assembly.fit import DualResolutionBodies, contacts
from ..assembly.order import _compatible
from ..geometry import expand, poses, sections


@dataclass(frozen=True)
class Step:
    count: int
    direction: tuple | None
    caption: str | None
    base: bool


def _steps(guide, root):
    """Read the writer's world-coordinate subset of MPD without regenerating an order."""
    result = defaultdict(list)
    name = root
    entries = 0
    approach = None
    caption = None
    base = False
    for line in map(str.strip, guide.splitlines()):
        if line.startswith("0 FILE ") or line == "0 NOFILE":
            if entries or approach is not None or caption or base:
                raise ValueError("Missing STEP at a guide section boundary.")
            name = line[7:].strip().lower()
        elif line.startswith("1 "):
            entries += 1
        elif line.startswith("0 !BRICKBUILDER APPROACH "):
            axis = tuple(map(float, line.split()[3:]))
            # Contact keys round three unit-vector components to five
            # decimals. Their length error is bounded by sqrt(3)*0.5e-5.
            norm = np.linalg.norm(axis)
            if approach is not None or len(axis) != 3 or not np.isclose(norm, 1, rtol=0, atol=9e-6):
                raise ValueError("Expected one unit approach vector.")
            approach = tuple(v / norm for v in axis)
        elif line.startswith("0 !BRICKBUILDER DIRECTION "):
            if caption:
                raise ValueError("Conflicting placement instructions.")
            caption = line
        elif line == "0 !BRICKBUILDER BASE":
            base = True
        elif line == "0 STEP":
            if not entries:
                raise ValueError("Empty guide step.")
            result[name].append(Step(entries, approach, caption, base))
            entries = 0
            approach = caption = None
            base = False
    if entries or approach is not None or caption or base:
        raise ValueError("Incomplete final guide step.")
    return result


def verify(profiles, source, guide):
    groups = sections(guide)
    parts = expand(groups)
    if poses(parts) != poses(expand(sections(source))):
        raise ValueError("Instruction replay does not match the verified hierarchy.")
    root = next(iter(groups))
    program = _steps(guide, root)
    links = contacts(parts, profiles)
    bodies = DualResolutionBodies(parts, profiles)
    visited = set()
    cursor = 0

    def install(name):
        nonlocal cursor
        if name in visited:
            raise ValueError("Each illustrated copy needs its own world-coordinate steps.")
        visited.add(name)
        offset = 0
        fixed = set()
        for n, step in enumerate(program[name], 1):
            where = f"{name} step {n}"
            rows = groups[name][offset : offset + step.count]
            offset += step.count
            child = any(p.name in groups for p in rows)
            if child:
                ref = rows[0]
                if (
                    len(rows) != 1
                    or ref.color != 16
                    or ref.xyz.any()
                    or not np.array_equal(ref.rotation, np.eye(3))
                ):
                    raise ValueError(f"{where}: install one previously built unit in its illustrated pose.")
                batches = [install(ref.name)]
            else:
                batches = [{i} for i in range(cursor, cursor + len(rows))]
                cursor += len(rows)
            if step.base != (child and not fixed):
                raise ValueError(f"{where}: wrong base designation.")
            if (not fixed and (step.direction or len(batches) != 1)) or (
                fixed and child and not step.direction
            ):
                raise ValueError(f"{where}: missing or unexpected installation direction.")
            if step.caption != (_instruction(step.direction, child) if step.direction else None):
                raise ValueError(f"{where}: arrow and installation text disagree.")
            axis = step.direction or (0, -1, 0)
            added = set().union(*batches)
            for moving in batches:
                joints = [allowed for i in moving for j, allowed in links[i].items() if j in fixed]
                if fixed and (not joints or any(not _compatible(axis, allowed) for allowed in joints)):
                    raise ValueError(f"{where}: no compatible attachment to the preceding steps.")
                # A grouped loose placement must work in any order within the step.
                obstacles = fixed | (added - moving)
                if any(bodies.blocker(i, axis, obstacles) is not None for i in moving):
                    raise ValueError(f"{where}: blocked illustrated insertion.")
            fixed.update(added)
        if not fixed or offset != len(groups[name]):
            raise ValueError(f"{name}: missing placements or step boundaries.")
        return fixed

    if len(install(root)) != len(parts) or visited != set(groups):
        raise ValueError("Unreplayed guide section.")
    return sum(map(len, program.values()))
