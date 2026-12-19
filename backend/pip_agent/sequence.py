"""The order a model is built in, and the steps its instructions show.

Instructions add at most five connected pieces per step. They start with the pieces that rest on
the ground and go upward. No step asks for a piece before something that holds it, and no piece
is closed in between two others before it is placed. A piece that hangs under its support is
shown as built together with that support.

The planner uses stud contacts, measured joints and pieces resting on a declared support. It checks stud mounting directions, including side-mounted covers, and parts threaded onto an
axle. Balance and clearance around the moving parts are outside it.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass, field, replace

import numpy as np

from .clearance import SurfaceClearance
from .checks import MAX_SURFACE_PAIRS
from .kit import Build
from .ldraw import LDrawError
from .stud_order import BlockedStudPlacement, StudMounts
from .shape import STUD, ShapeLibrary

MAX_PARTS_PER_STEP = 5
GROUND_TOLERANCE = 0.5  # LDU
FLAT_SHARE = 0.5  # of its footprint a part must rest on to count as standing on the ground


@dataclass(frozen=True)
class Plan:
    order: tuple[int, ...]  # placement ids, in the order they are built
    steps: tuple[int, ...]  # the step each entry of ``order`` belongs to, counting from 1
    together: frozenset[int]  # positions in ``order`` where a small sub-assembly starts

    source: str = ""  # a verified hierarchy that must be exported with its instructions
    source_steps: int = 0
    motions: int = 0
    panels: tuple[Plan, ...] = ()

    @property
    def step_count(self) -> int:
        return self.source_steps or (self.steps[-1] if self.steps else 0) + len(self.panels)


class NoSequence(ValueError):
    """No order adds every piece to something already built."""

    def __init__(self, message: str, remaining: tuple[int, ...] = ()):
        super().__init__(message)
        self.remaining = remaining


@dataclass(frozen=True)
class _Joints:
    """Who touches whom, and for upright stud joints, who sits on whom."""

    neighbours: list[set[int]]
    above: list[set[int]]  # the parts studded onto each part
    below: list[set[int]]  # the parts each part is studded onto
    # For an axle and for each part on it: the axle, where this part sits along it (None for the
    # axle itself) and everything on that axle as (place along the axle, part).
    stacks: dict[int, list[tuple[int, float | None, list[tuple[float, int]]]]] = field(default_factory=dict)


def _upright(matrix) -> bool:
    return abs(matrix[1]) < 1e-6 and abs(matrix[4] - 1) < 1e-6 and abs(matrix[7]) < 1e-6


def _trapped(index: int, placed: set[int], above: list[set[int]], below: list[set[int]]) -> set[int]:
    """Unplaced pieces that placing ``index`` now would close in against a piece already built."""
    def enclosed(direction: list[set[int]]) -> set[int]:
        parents: dict[int, set[int]] = {}
        found: set[int] = set()
        frontier = [index]
        while frontier:
            current = frontier.pop()
            for neighbour in direction[current]:
                if neighbour in placed:
                    if current != index:
                        found.add(current)
                else:
                    if neighbour not in parents:
                        parents[neighbour] = set()
                        frontier.append(neighbour)
                    if current != index:
                        parents[neighbour].add(current)
        frontier = list(found)
        while frontier:
            for parent in parents[frontier.pop()]:
                if parent not in found:
                    found.add(parent)
                    frontier.append(parent)
        return found
    return enclosed(above) | enclosed(below)


def _shaft_stacks(shafts: dict[int, list[tuple[float, int]]]) -> dict:
    """Index, for every axle and every part on one, what else is on that axle and where."""
    found: dict[int, list] = {}
    for shaft, stack in shafts.items():
        found.setdefault(shaft, []).append((shaft, None, stack))
        for at, receiver in stack:
            found.setdefault(receiver, []).append((shaft, at, stack))
    return found


def _inside_axle_ends(shafts) -> dict[int, set[int]]:
    """For each end piece, the shaft and inner pieces that can be installed before capping it."""
    inside: dict[int, set[int]] = {}
    for shaft, stack in shafts.items():
        if len(stack) < 3:
            continue
        stations = [station for station, _ in stack]
        low, high = min(stations), max(stations)
        inner = {part for station, part in stack if low + 1e-6 < station < high - 1e-6}
        if inner:
            for _, part in stack:
                if part not in inner:
                    inside.setdefault(part, set()).update(inner | {shaft})
    return inside


def _trapped_on_shaft(index: int, placed: set[int], stacks: dict) -> set[int]:
    """Unplaced pieces on an axle that placing ``index`` now would leave between two seated pieces.

    A piece slides onto an axle from an end, so it cannot be added once pieces sit on both sides
    of its place.
    """
    blocked: set[int] = set()
    for shaft, at, stack in stacks.get(index, ()):
        if shaft != index and shaft not in placed:
            continue
        seated = [other for other, receiver in stack if receiver in placed]
        if at is not None:
            seated.append(at)
        if len(seated) > 1:
            low, high = min(seated), max(seated)
            blocked.update(receiver for other, receiver in stack
                           if low + 1e-6 < other < high - 1e-6 and receiver not in placed and receiver != index)
    return blocked


class SequencePlanner:
    def __init__(self, shapes: ShapeLibrary, *, retry_order: bool = False, clearance: SurfaceClearance | None = None):
        self._clearance = clearance
        self._shapes = shapes
        self._retry_order = retry_order

    def plan(self, build: Build, contacts, boxes: dict[int, list], fits=frozenset(), shafts=None, *,
             single_root=False, threaded_stops=None) -> Plan:
        """``contacts`` are the checker's stud contacts, ``boxes`` its model-space boxes per placement,
        ``fits`` the pairs joined by a measured peg in a hole, and ``shafts`` what sits where along
        each measured axle (see ``connectors``)."""
        if not build.placements:
            raise NoSequence("There are no pieces to place")
        # A script can declare that pieces touch. Only a fit or an actual supporting
        # surface (for example, tyres resting on a road) can hold the next piece.
        supports = {(a, b) for a, b, _ in build.links
                    if self._rests_on(boxes.get(a, ()), boxes.get(b, ()))
                    or self._rests_on(boxes.get(b, ()), boxes.get(a, ()))}
        joints = self._joints(build, contacts, fits | supports)
        if shafts:
            joints = replace(joints, stacks=_shaft_stacks(shafts))
        foundation = self._foundation(build, boxes)
        if single_root and len(foundation) > 1:
            foundation = self._single_root(foundation, joints)
        inside = _inside_axle_ends(shafts or {})
        failures = []
        for preference in (("height", "source", "reverse") if self._retry_order else ("height",)):
            try:
                order = self._order(build, joints, foundation, inside, preference=preference)
            except NoSequence as exc:
                failures.append((0, exc))
                continue
            try:
                return self._finish_order(build, order, joints, foundation, inside, contacts, boxes, threaded_stops)
            except NoSequence as exc:
                # A full connected order reached the insertion replay. Its failure
                # identifies the next check to fix more precisely than an early dead end.
                failures.append((1, exc))
        _, failure = max(failures, key=lambda item: (item[0], -len(item[1].remaining)))
        raise failure

    @staticmethod
    def _single_root(foundation, joints):
        return {min(foundation, key=lambda i: (-len(joints.neighbours[i]), i))}

    def _finish_order(self, build, order, joints, foundation, inside, contacts, boxes, threaded_stops):
        """Each candidate must pass the same independent stack and insertion replay."""
        self._verify(order, joints, foundation)
        studs = [(c.stud, c.receiver, c.axis) for c in contacts]

        def blocked(index, placed):
            return _trapped(index, placed, joints.above, joints.below) | _trapped_on_shaft(index, placed, joints.stacks)

        # Prefer all backing first. A long chassis may need its cross plates attached to
        # the underside of an existing beam. Replay that alternative with swept clearance.
        sweep_boxes = None
        reviewed_paths = {}

        def vertical_clearance(part, placed, *, from_below):
            nonlocal sweep_boxes
            if sweep_boxes is None:
                sweep_boxes = dict(boxes)
                for i, placement in enumerate(build.placements):
                    if i in sweep_boxes:
                        continue
                    # A tilted seat on the far side of the car cannot block an underside plate.
                    # Bound the entire rotated surface, including studs, before ruling it out.
                    try:
                        points = self._shapes.library.surface(placement.part).reshape(-1, 3)
                    except LDrawError:
                        continue
                    if not len(points):
                        continue
                    world = points @ np.reshape(placement.matrix, (3, 3)).T + placement.position
                    sweep_boxes[i] = [(*world.min(axis=0), *world.max(axis=0))]

            def relation(other):
                # Moving down past a fixed part has the same relative path as that part moving up.
                return (part, other) if from_below else (other, part)

            def coarse_pair(other):
                moving, fixed = relation(other)
                return self._clear_below(moving, (fixed,), sweep_boxes)

            coarse_clear = (self._clear_below(part, placed, sweep_boxes) if from_below
                            else part in sweep_boxes and all(coarse_pair(other) for other in placed))
            if coarse_clear or self._clearance is None:
                return coarse_clear
            # An obstacle inside the coarse column may actually stand beside a hole or a notch.
            if part not in sweep_boxes or any(i not in sweep_boxes for i in placed):
                return False
            for other in placed:
                if coarse_pair(other):
                    continue
                key = relation(other)
                if key not in reviewed_paths:
                    if len(reviewed_paths) >= MAX_SURFACE_PAIRS:
                        return False
                    reviewed_paths[key] = self._clearance.clear_from_below(
                        build.placements[key[0]], build.placements[key[1]])
                if not reviewed_paths[key]:
                    return False
            return True

        def clearance_below(part, placed):
            return vertical_clearance(part, placed, from_below=True)

        def clearance_above(part, placed):
            return vertical_clearance(part, placed, from_below=False)

        def arrange(clearance, receivers=None, above=None):
            mounts = StudMounts(len(order), studs, clearance, above_clear=above, threaded_stops=threaded_stops,
                                underside_receivers=receivers)
            arranged, groups = mounts.arrange(order, joints.neighbours, foundation, MAX_PARTS_PER_STEP, blocked,
                                             lambda plan: self._together(plan, joints))
            return mounts, arranged, groups

        try:
            mounts, order, groups = arrange(None)
        except BlockedStudPlacement as first:
            # A few unreachable backing plates may hang under an otherwise buildable model.
            # Keep ordinary support-first seating everywhere the first pass already reached.
            attempts = [(None, None)]
            if self._retry_order:
                if 0 < len(first.remaining) < len(order):
                    attempts.insert(0, (frozenset(first.remaining), None))
                attempts.append((None, clearance_above))
            best = first
            for receivers, above in attempts:
                try:
                    mounts, order, groups = arrange(clearance_below, receivers, above)
                    break
                except BlockedStudPlacement as exc:
                    if (not self._retry_order or
                            (exc.remaining and (not best.remaining or len(exc.remaining) < len(best.remaining)))):
                        best = exc
            else:
                raise NoSequence(str(best), best.remaining) from best
            if receivers is not None and len(foundation) > 1:
                # Prefer starting the recovered guide with one connected assembly.
                # A single root bounds this extra attempt to one pass through the planner.
                root = self._single_root(foundation, joints)
                try:
                    connected = self._order(build, joints, root, inside)
                    return self._finish_order(build, connected, joints, root, inside, contacts, boxes, threaded_stops)
                except NoSequence:
                    pass  # the checked multi-piece foundation is still buildable
        inside = {i: inside.get(i, set()) | set(mounts.motion[i]) for i in range(len(order))}
        return Plan(tuple(order), self._steps(build, order, groups, inside), frozenset(groups))

    @staticmethod
    def _joints(build: Build, contacts, fits=frozenset()) -> _Joints:
        placements = build.placements
        count = len(placements)
        neighbours, above, below = ([set() for _ in range(count)] for _ in range(3))
        for contact in contacts:
            lower, upper = contact.stud, contact.receiver
            neighbours[lower].add(upper)
            neighbours[upper].add(lower)
            x, y, z = contact.axis
            vertical = abs(x) < 1e-6 and abs(abs(y) - 1) < 1e-6 and abs(z) < 1e-6
            # LDraw's y points down, so the lower part has the larger y.
            if (vertical and _upright(placements[lower].matrix) and _upright(placements[upper].matrix)
                    and placements[lower].position[1] > placements[upper].position[1] + 1e-6):
                above[lower].add(upper)
                below[upper].add(lower)
        for first, second in fits:
            neighbours[first].add(second)
            neighbours[second].add(first)
        return _Joints(neighbours, above, below)

    @staticmethod
    def _clear_below(part, placed, boxes) -> bool:
        """Can the whole piece slide up to its stud seat from below the built model?"""
        if part not in boxes or any(other not in boxes for other in placed):
            return False
        return not any(block[4] > foot[1] + 1e-6
                       and min(foot[3], block[3]) > max(foot[0], block[0]) + 1e-6
                       and min(foot[5], block[5]) > max(foot[2], block[2]) + 1e-6
                       for other in placed for block in boxes[other] for foot in boxes[part])

    @staticmethod
    def _rests_on(upper, lower) -> bool:
        """The bottom of a piece meets an upward face with positive footprint overlap."""
        bottom = max((box[4] for box in upper), default=None)
        return any(abs(foot[4] - base[1]) <= GROUND_TOLERANCE
                   and min(foot[3], base[3]) > max(foot[0], base[0])
                   and min(foot[5], base[5]) > max(foot[2], base[2])
                   for foot in upper if foot[4] == bottom for base in lower)

    def _foundation(self, build: Build, boxes: dict[int, list]) -> set[int]:
        """Upright pieces that rest flat on the ground, on one stud grid: what a baseplate would hold."""
        if not boxes:
            return set()
        ground = max(box[4] for own in boxes.values() for box in own)
        foundation, origin = set(), None
        for index, own in boxes.items():
            placement = build.placements[index]
            resting = [box for box in own if box[4] >= ground - GROUND_TOLERANCE]
            if not resting or not _upright(placement.matrix):
                continue
            try:
                shape = self._shapes.get(placement.part)
            except LDrawError:
                continue
            footprint = (shape.hi[0] - shape.lo[0]) * (shape.hi[2] - shape.lo[2])
            if sum((box[3] - box[0]) * (box[5] - box[2]) for box in resting) < FLAT_SHARE * footprint:
                continue  # a tyre or a round foot touches the ground at a line, not on studs
            corner = (min(box[0] for box in resting), min(box[2] for box in resting))
            origin = origin or corner
            if all(abs((value - start) / STUD - round((value - start) / STUD)) < 1e-6
                   for value, start in zip(corner, origin)):
                foundation.add(index)
        return foundation

    @staticmethod
    def _order(build: Build, joints: _Joints, foundation: set[int], ends=None, *, preference="height") -> list[int]:
        """Grow one attached assembly, lowest pieces first, without closing in an unplaced piece.

        The pieces on the ground are seated first. With none, the lowest piece starts. Among the
        pieces that can be attached next, prefer axle interiors, then lower pieces, then script order.
        A piece may still hang under a bridge while what stands below it is missing.
        """
        heights = [placement.position[1] for placement in build.placements]
        count = len(heights)
        if foundation:  # the ground must not be what holds a model together
            reached, frontier = {0}, [0]
            while frontier:
                for neighbour in joints.neighbours[frontier.pop()] - reached:
                    reached.add(neighbour)
                    frontier.append(neighbour)
            if len(reached) != count:
                raise NoSequence("The model is not one connected piece",
                                 tuple(sorted(set(range(count)) - reached)))

        ends = ends or {}
        caps = defaultdict(set)
        for end, interior in ends.items():
            for part in interior:
                caps[part].add(end)
        placed: set[int] = set()

        def priority(index: int) -> tuple:
            # If a wheel is reachable from the body before its axle, leave it until the inner
            # pieces are fitted. An open end is still usable if it is the only way to proceed.
            premature_end = index in ends and not ends[index] <= placed
            if preference != "height":
                return (index not in foundation, index if preference == "source" else -index, index)
            return (index not in foundation, premature_end, index not in caps, -heights[index], index)

        seeds = foundation or {min(range(count), key=priority)}
        frontier = [priority(index) for index in seeds]
        heapq.heapify(frontier)
        discovered, scheduled = set(seeds), set(seeds)
        waiting: list[set[int]] = [set() for _ in range(count)]
        order: list[int] = []
        while frontier:
            index = heapq.heappop(frontier)[-1]
            if index not in scheduled:
                continue  # an old heap entry for an end piece that was reprioritized
            scheduled.remove(index)
            blockers = (_trapped(index, placed, joints.above, joints.below)
                        | _trapped_on_shaft(index, placed, joints.stacks))
            if blockers:
                for middle in blockers:
                    waiting[middle].add(index)
                continue
            order.append(index)
            placed.add(index)
            for end in caps.get(index, ()):
                if end in scheduled and ends[end] <= placed:
                    heapq.heappush(frontier, priority(end))
            for candidate in waiting[index]:
                if candidate not in placed and candidate not in scheduled:
                    heapq.heappush(frontier, priority(candidate))
                    scheduled.add(candidate)
            for neighbour in joints.neighbours[index]:
                if neighbour not in discovered:
                    discovered.add(neighbour)
                    heapq.heappush(frontier, priority(neighbour))
                    scheduled.add(neighbour)
        if len(order) != count:
            raise NoSequence("Remaining pieces are disconnected or require a blocked placement",
                             tuple(sorted(set(range(count)) - placed)))
        return order

    @staticmethod
    def _verify(order: list[int], joints: _Joints, foundation: set[int]) -> None:
        """Check every step of the order on its own, without trusting how it was found."""
        if sorted(order) != list(range(len(joints.neighbours))):
            raise NoSequence("The building order must hold every piece exactly once")
        placed: set[int] = set()
        for index in order:
            if index not in foundation and foundation - placed:
                raise NoSequence("Pieces on the ground must be placed before building above them")
            if placed and index not in foundation and not joints.neighbours[index] & placed:
                raise NoSequence("A piece is placed before anything that holds it", (index,))
            if _trapped(index, placed, joints.above, joints.below) or _trapped_on_shaft(index, placed, joints.stacks):
                raise NoSequence("A piece is closed in before it is placed", (index,))
            placed.add(index)

    @staticmethod
    def _together(order: list[int], joints: _Joints) -> dict[int, int]:
        """Positions in ``order`` where a support starts a small group that hangs under it, and its size.

        The group is the pieces right after the support that touch nothing built earlier and are
        held only by studs of the group above them. The support itself must sit on studs below it.
        """
        placed: set[int] = set()
        groups: dict[int, int] = {}
        cursor = 0
        while cursor < len(order):
            anchor = order[cursor]
            mounts = joints.neighbours[anchor] & placed
            group = {anchor}
            end = cursor + 1
            if mounts and mounts <= joints.below[anchor]:
                while end < len(order):
                    candidate = order[end]
                    holds = joints.neighbours[candidate] & group
                    if joints.neighbours[candidate] & placed or not holds or not holds <= joints.above[candidate]:
                        break
                    group.add(candidate)
                    end += 1
                    if len(group) > MAX_PARTS_PER_STEP:  # too large to show as one step: leave it apart
                        break
            if 1 < len(group) <= MAX_PARTS_PER_STEP:
                groups[cursor] = len(group)
                placed.update(group)
                cursor = end
            else:
                placed.add(anchor)
                cursor += 1
        return groups

    @staticmethod
    def _steps(build: Build, order: list[int], groups: dict[int, int], inside: dict[int, set[int]]) -> tuple[int, ...]:
        """Keep groups whole; otherwise break at the script's own steps and modules, at a change of
        height and after ``MAX_PARTS_PER_STEP`` pieces."""
        previous = height_before = None
        number = 0
        current: set[int] = set()
        group_end = -1
        steps = []
        for position, index in enumerate(order):
            placement = build.placements[index]
            key, height = (placement.step, placement.module), placement.position[1]
            moved = height_before is not None and abs(height - height_before) > 1e-6
            cap = index in inside and not current.isdisjoint(inside[index])
            if position in groups or position == group_end or (
                    position >= group_end and (key != previous or len(current) == MAX_PARTS_PER_STEP or moved or cap)):
                number += 1
                current.clear()
            if position in groups:
                group_end = position + groups[position]
            steps.append(number)
            current.add(index)
            previous, height_before = key, height
        return tuple(steps)
