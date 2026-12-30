"""Part-specific fits that supplement the LDraw cylinder and axle measurements."""

from dataclasses import dataclass, field

import numpy as np

from .ldraw import LDrawLibrary, LDrawError
from .seats import DOOR_LEAVES, DOUBLE_DOOR, OPEN_LEAVES, FRAMES, seat


@dataclass
class ConnectorFindings:
    joints: set = field(default_factory=set)
    insertion_axes: dict = field(default_factory=dict)
    steering_misfits: dict = field(default_factory=dict)
    shafts: dict = field(default_factory=dict)
    rejected: dict = field(default_factory=dict)
    nearby: set = field(default_factory=set)

    @staticmethod
    def allows_stud_contact(receiver, axis):
        # A bar passing through a hollow stud is measured separately. Its shaft
        # has no underside socket (and may touch both ends of a ring).
        if receiver.part in {"78258", "85940"}:
            return False
        # The door opening and steering-wheel spokes have no side sockets.
        if receiver.part not in {"60596", "16091"}:
            return True
        return abs(np.asarray(axis) @ np.reshape(receiver.matrix, (3, 3))[:, 1]) > 0.999

    def misfit(self, first, second):
        pair = tuple(sorted((first, second)))
        return self.steering_misfits.get(pair) or self.rejected.get(pair)

    def unseated(self):
        joined = {i for pair in self.joints for i in pair}
        return [(a, b, self.rejected[a, b]) for a, b in sorted(self.nearby) if a not in joined and b not in joined]


class ConnectorLibrary:
    def __init__(self, library):
        self.parts = library

    def seat_description(self, part, *, placement=None):
        try:
            ports = self.parts.ports(part)
        except (LDrawError, OSError):
            return ""
        if placement is not None and ports:
            rotation = np.reshape(placement.matrix, (3, 3))

            def coordinates(vector):
                return tuple(round(float(x), 4) for x in vector)

            details = [
                f"{p.kind} at {coordinates(rotation @ p.position + placement.position)}, "
                f"axis {coordinates(rotation @ p.axis)}" for p in ports[:8]
            ]
            return f"{part} connector locations (model LDU): " + "; ".join(details)
        details = [f"{p.kind} at {p.position}, axis {p.axis}" for p in ports[:8]]
        return f"{part} connector locations (part-local LDU): " + "; ".join(details) if details else ""


class ConnectorReview:
    def __init__(self, *, articulated_steering=False):
        self._articulated_steering = articulated_steering

    def review(self, placements):
        found = ConnectorFindings()
        from .helpers.cars import ON_SIDE_STUD, SIDE_STUD, WHEEL
        from .helpers.doors import HUNG
        wheels = [(i, p) for i, p in enumerate(placements) if p.part == WHEEL]
        panes = {part for options in FRAMES.values() for part in options}
        inserts = [(i, p) for i, p in enumerate(placements) if p.part in panes]
        for i, host in enumerate(placements):
            if host.part == SIDE_STUD:
                rotation = np.reshape(host.matrix, (3, 3))
                offset, turn = ON_SIDE_STUD
                for j, wheel in wheels:
                    if (np.linalg.norm(rotation @ offset + host.position - np.array(wheel.position)) < 0.01
                            and np.allclose(rotation @ np.reshape(turn, (3, 3)), np.reshape(wheel.matrix, (3, 3)))):
                        found.joints.add(tuple(sorted((i, j))))
            if host.part not in FRAMES:
                continue
            rotation = np.reshape(host.matrix, (3, 3))
            for j, pane in inserts:
                pair = tuple(sorted((i, j)))
                offset = seat(host.part, pane.part)
                delta = rotation.T @ np.subtract(pane.position, host.position)
                if (host.part, pane.part) == DOUBLE_DOOR:
                    if any(np.linalg.norm(delta - shift) < 0.25 and
                           np.allclose(rotation @ np.reshape(turn, (3, 3)), np.reshape(pane.matrix, (3, 3)))
                           for shift, turn in DOOR_LEAVES + OPEN_LEAVES):
                        found.joints.add(pair)
                    else:
                        found.rejected[pair] = "the door pivot must match a free hinge on the frame"
                    continue
                if host.part == "60596" and offset == HUNG["left"][0]:
                    if any(np.linalg.norm(delta - shift) <= 0.25 and
                           np.allclose(rotation @ np.reshape(turn, (3, 3)), np.reshape(pane.matrix, (3, 3)))
                           for shift, turn in HUNG.values()):
                        found.joints.add(pair)
                    continue
                if offset and np.linalg.norm(delta - offset) <= 2 and np.allclose(host.matrix, pane.matrix):
                    found.joints.add(pair)
                else:
                    found.rejected[pair] = "pane or door does not match the frame and its mounting position"
                    if np.linalg.norm(delta) <= 10:
                        found.nearby.add(pair)
        if self._articulated_steering:
            from .examples.vehicle_joints import retained_mounts
            found.joints.update(retained_mounts(placements))
            self._steering(placements, found)
        return found

    @staticmethod
    def _steering(placements, findings):
        from .steering_fit import spindle_seated
        paired = {"32494": [], "92906": []}
        for i, p in enumerate(placements):
            if p.part in paired:
                paired[p.part].append(i)
        for driver in paired["32494"]:
            for cup in paired["92906"]:
                result = spindle_seated(placements[driver], placements[cup])
                pair = (min(driver, cup), max(driver, cup))
                if result is True:
                    findings.joints.add(pair)
                elif result is False:
                    findings.joints.discard(pair)
                    findings.steering_misfits[pair] = "the ball, drive lugs or shaft miss the articulated cup seat"


def stud_sockets(library: LDrawLibrary, part):
    """Locate underside seats on the stud grid of a regular brick or plate."""
    geometry = library.geometry(part)
    if not geometry.triangles.size:
        return []
    bottom = geometry.triangles[:, :, 1].max()
    seats = [(np.array((x, bottom, z)), np.array((0, -1, 0)))
             for x, y, z, dx, dy, dz in geometry.studs if dy == -1 and y == 0]
    if part in {"85984", "15573", "3794b"}:
        grid = [(x, bottom, 0) for x in (-10, 10)]
    elif part == "54200":
        grid = [(0, 0, 0)]
    elif part == "11215":
        # The two ends of this stepped bracket have different underside planes.
        grid = [(x, y, z) for x in (-10, 10)
                for y, z in ((8, 20), (8, 40), (32, -40), (32, -20), (32, 0))]
    elif part == "6091":
        grid = [(0, 16, 0), (0, 32, -20)]
    elif part == "6005":
        grid = [(0, 16, 0), (0, 16, -20), (0, 48, -40)]
    elif part == "60470a":
        grid = [(x, 8, 0) for x in (-10, 10)]
    elif part == "3956":
        return [(np.array((x, y, -20)), np.array((0, 0, -1))) for x in (-10, 10) for y in (-10, -30)]
    elif part == "4081b":
        grid = [(0, 8, 0)]
    elif part == "87580":
        # The jumper shares the 3068b underside. Its single top stud hides
        # four regular underside positions and the tube accepts a centered stud.
        grid = [(0, 8, 0)] + [(x, 8, z) for x in (-10, 10) for z in (-10, 10)]
    elif part == "18674":
        grid = [(x, 8, z) for x in (-10, 10) for z in (-10, 10)]
    elif not seats and geometry.triangles.any() and library.description(part).startswith("Tile "):
        low, high = geometry.triangles.min((0, 1)), geometry.triangles.max((0, 1))
        grid = [(x, bottom, z) for x in np.arange(round(low[0]) + 10, round(high[0]), 20)
                for z in np.arange(round(low[2]) + 10, round(high[2]), 20)]
    else:
        return seats
    seats = [(np.asarray(point), np.array((0, -1, 0))) for point in grid]
    return seats
