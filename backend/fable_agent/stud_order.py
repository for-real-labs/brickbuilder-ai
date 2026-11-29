"""Order measured stud joints in their own mounting direction, including sideways covers."""

from collections import defaultdict
from math import dist, hypot


class BlockedStudPlacement(ValueError):
    pass


class StudMounts:
    def __init__(self, count, studs):
        self.motion = [defaultdict(set) for _ in range(count)]
        self.supports = [set() for _ in range(count)]
        self.sideways = False
        faces = defaultdict(set)
        for stud, receiver, axis in studs:
            length = hypot(*axis)
            if not 0.99 < length < 1.01:
                raise BlockedStudPlacement("Invalid stud direction")
            direction = tuple(round(value / length, 5) for value in axis)
            self.motion[stud][receiver].add(direction)
            self.motion[receiver][stud].add(tuple(-v for v in direction))
            if dist(direction, (0, -1, 0)) > 1e-4:
                self.sideways = True
                faces[receiver, direction].add(stud)
        for (receiver, _), backing in faces.items():
            if len(backing) > 1:
                self.supports[receiver].update(backing)

    def can_seat(self, group, placed):
        """All engaged studs across the moving assembly's boundary must slide the same way."""
        directions = (axis for part in group for other, axes in self.motion[part].items()
                      if other in placed for axis in axes)
        first = next(directions, None)
        return all(dist(first, axis) < 1e-4 for axis in directions)

    def group_for(self, cap, placed, neighbors, foundation, limit):
        loose = self.supports[cap] - placed
        if len(loose) >= limit or loose & foundation:
            return None
        # Seat any independently attachable backing first. A loose backing can instead
        # go on the cover at the bench, if nothing else must go behind it first.
        if any(neighbors[part] & placed or self.supports[part] - placed for part in loose):
            return None
        # The individual backing pieces must also seat on the loose cover in order.
        if loose and (neighbors[cap] & placed) - self.motion[cap].keys():
            return None
        bench = {cap}
        for part in sorted(loose):
            if (neighbors[part] & bench) - self.motion[part].keys() or not self.can_seat((part,), bench):
                return None
            bench.add(part)
        return bench if self.can_seat(bench, placed) else None

    def verify(self, order, groups, neighbors, foundation):
        placed = set()
        position = 0
        while position < len(order):
            size = groups.get(position, 1)
            members = order[position:position + size]
            cap = members[-1]
            expected = self.group_for(cap, placed, neighbors, foundation, size)
            if (expected != set(members) or len(expected) != size or placed.intersection(members)
                    or (placed and cap not in foundation and not neighbors[cap] & placed)):
                raise BlockedStudPlacement("A cover or previously placed stud blocks insertion")
            placed.update(members)
            position += size
        if placed != set(range(len(neighbors))):
            raise BlockedStudPlacement("Incomplete stud insertion order")

    def arrange(self, baseline, neighbors, foundation, limit, blocked):
        """Preserve the connected planner's priorities. Revisit deferred covers as backing arrives."""
        if not self.sideways:
            return baseline, {}
        try:
            self.verify(baseline, {}, neighbors, foundation)
            return baseline, {}
        except BlockedStudPlacement:
            pass
        placed, order, groups = set(), [], {}
        pending = list(baseline)
        while pending:
            start = len(order)
            for cap in pending:
                if cap in placed or (foundation - placed and cap not in foundation):
                    continue
                if placed and cap not in foundation and not neighbors[cap] & placed:
                    continue
                group = self.group_for(cap, placed, neighbors, foundation, limit)
                if group is None:
                    continue
                # Check the older upright-stack and axle rules in connected order, with
                # the cap holding its backing. Export the backing first in the bench step.
                backing = sorted(group - {cap})
                seated = placed.copy() if backing else placed
                for part in [cap, *backing]:
                    if blocked(part, seated):
                        break
                    if backing:
                        seated.add(part)
                else:
                    if backing:
                        groups[len(order)] = len(group)
                    order.extend([*backing, cap])
                    placed.update(group)
            if len(order) == start:
                raise BlockedStudPlacement("No connected order seats the remaining studded faces")
            pending = [part for part in pending if part not in placed]
        self.verify(order, groups, neighbors, foundation)
        return order, groups


def merge_bench_steps(ordinary, bench, order, supports):
    """Keep an existing underside group only when it can still be shown as one operation."""
    occupied = {pos for start, size in bench.items() for pos in range(start, start + size)}
    groups = dict(bench)
    for start, size in ordinary.items():
        positions = range(start, start + size)
        members = set(order[start:start + size])
        if occupied.isdisjoint(positions) and not any(supports[part] & members for part in members):
            groups[start] = size
    return groups
