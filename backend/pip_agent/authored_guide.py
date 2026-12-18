"""Check the motions of a supplied LDraw guide at each bench and at each mount."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .sequence import (
    MAX_PARTS_PER_STEP,
    NoSequence,
    Plan,
    _shaft_stacks,
    _trapped_on_shaft,
)
from .stud_order import StudMounts

FINAL = "0 // Final insertion vector in LDraw axes:"
APPROACH = "0 // Initial outward approach vector "


def has_routes(text):
    return FINAL in text and any(line.strip().upper() == "0 STEP" for line in text.splitlines())


def _vector(value):
    try:
        xyz = tuple(map(float, value.split()))
    except ValueError:
        xyz = ()
    if len(xyz) != 3 or not np.isclose(np.linalg.norm(xyz), 1, atol=1e-4):
        raise ValueError("Invalid guide insertion direction")
    return xyz


@dataclass(frozen=True)
class Motion:
    step: int
    direction: tuple | None = None
    approach: tuple | None = None
    distance: float = 0.0
    held: bool = False
    release: bool = False
    tyre: bool = False
    description: str = ""


def motion_rows(text):
    """A motion belongs to the following type-1 line in the same FILE and STEP."""
    sections = defaultdict(list)
    section, step, values = "__main__", 1, {}
    for row in text.splitlines():
        line = row.strip()
        fields = line.split(maxsplit=2)
        if fields[:1] == ["0"] and len(fields) == 3 and fields[1].upper() == "FILE":
            section, step, values = fields[2].lower(), 1, {}
        elif line.upper() in ("0 STEP", "0 NOFILE"):
            step += 1
            values = {}
        elif line.startswith(FINAL):
            values["direction"] = _vector(line[len(FINAL) :])
        elif line.startswith(APPROACH):
            match = re.fullmatch(
                r"(.+) to a staging point ([\d.eE+-]+) LDU from the seated position\.", line[len(APPROACH) :]
            )
            if not match or not 0 < float(match[2]) <= 10000:
                raise ValueError("Invalid guide staging point")
            values.update(approach=_vector(match[1]), distance=float(match[2]))
        elif line.startswith("0 // Guide page "):
            values["description"] = line.split(" | ", 2)[-1] if " | " in line else ""
            values["held"] = " Keep it supported through motion " in line
            values["release"] = " Release them once this connection holds the pieces together." in line
            values["tyre"] = "Stretch the tire over the rim" in line
        elif fields[:1] == ["1"]:
            sections[section].append(Motion(step, **values))
            values = {}
    return sections


@dataclass(frozen=True)
class Operation:
    scope: int
    name: str
    motion: Motion
    members: tuple[int, ...]
    bench: int | None

    def fail(self, reason):
        raise NoSequence(f"{self.name}, step {self.motion.step}: {reason}", self.members[:4])


@dataclass
class AuthoredGuide:
    text: str
    operations: list[Operation]
    placements: tuple

    def matches(self, placements):
        # The isolated script runner records positions to 4 and matrices to 6 decimals.
        return len(placements) == len(self.placements) and all(
            (a.part, a.color) == (b.part, b.color)
            and np.allclose(a.position, b.position, atol=0.000051, rtol=0)
            and np.allclose(a.matrix, b.matrix, atol=0.00000051, rtol=0)
            for a, b in zip(placements, self.placements)
        )

    def replay(self, build, contacts, measured, paths):
        count = len(build.placements)
        mounts = StudMounts(count, [(c.stud, c.receiver, c.axis) for c in contacts])
        neighbors = [set(row) for row in mounts.motion]
        for a, b in measured.fits:
            neighbors[a].add(b)
            neighbors[b].add(a)
        stacks = _shaft_stacks(measured.connectors.shafts)
        installed, held = defaultdict(set), defaultdict(set)
        steps, order, numbers, previous_hold = {}, [], [], {}
        for op in self.operations:
            fixed = installed[op.scope]
            members = set(op.members)
            m = op.motion

            if op.bench is not None and (members != installed.pop(op.bench, None) or held.pop(op.bench, None)):
                op.fail("the bench assembly is incomplete or still needs a fastener")
            if members & fixed:
                op.fail("a piece is installed twice")
            key = (op.scope, m.step)
            page, additions = steps.setdefault(key, (len(steps) + 1, 0))
            steps[key] = (page, additions + 1)
            if additions >= MAX_PARTS_PER_STEP:
                op.fail("too many placements in one instruction step")
            if held[op.scope] and previous_hold.get(op.scope) != m.step:
                op.fail("a held part must be secured in the same step")
            if fixed:
                mates = {n for i in members for n in neighbors[i] & fixed}
                if not mates and not m.held:
                    op.fail("no measured attachment to the preceding assembly")
                if m.tyre:
                    if (
                        len(fixed) != 1
                        or len(members) != 1
                        or not mates
                        or not paths.tyre_on_rim(next(iter(members)), next(iter(fixed)), m)
                    ):
                        op.fail("stretch the tyre onto its free matching rim at the bench")
                else:
                    if m.direction is None:
                        op.fail("missing insertion direction")
                    for i in members:
                        for n in fixed & mounts.motion[i].keys():
                            if any(np.dot(m.direction, v) < 0.9999 for v in mounts.motion[i][n]):
                                op.fail("the indicated direction cannot seat the engaged studs")
                        for n in fixed & neighbors[i]:
                            axis = measured.connectors.insertion_axes.get((min(i, n), max(i, n)))
                            if axis is not None and abs(np.dot(m.direction, axis)) < 0.999:
                                op.fail("the indicated direction crosses the measured shaft")
                        if _trapped_on_shaft(i, fixed | members, stacks) - members:
                            op.fail("this placement closes an uninstalled part inside an axle stack")
                    block = paths.obstacle(members, fixed, m, neighbors)
                    if block is not None:
                        op.fail(f"the indicated approach is obstructed by placement {block + 1}")
            fixed.update(members)
            if m.held:
                held[op.scope].update(members)
                previous_hold[op.scope] = m.step
            if m.release:
                if not held[op.scope] or not _connected(fixed, neighbors):
                    op.fail("the retaining piece does not secure the held assembly")
                held[op.scope].clear()
            if op.bench is None:
                order.extend(op.members)
                numbers.extend([page] * len(op.members))
        if sorted(order) != list(range(count)) or len(installed) != 1 or any(held.values()):
            raise NoSequence("The supplied instructions leave pieces missing or unsecured")
        return Plan(tuple(order), tuple(numbers), frozenset(), self.text, len(steps), len(self.operations))


def _connected(group, neighbors):
    pending = [next(iter(group))]
    seen = set(pending)
    while pending:
        unseen = (neighbors[pending.pop()] & group) - seen
        seen.update(unseen)
        pending.extend(unseen)
    return seen == group
