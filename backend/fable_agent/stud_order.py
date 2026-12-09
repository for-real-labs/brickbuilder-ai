"""Order measured stud joints in their own mounting direction, including sideways covers."""

from collections import defaultdict
from itertools import permutations
from math import dist, hypot


_DOWN = (0, 1, 0)


class BlockedStudPlacement(ValueError):
    def __init__(self, message: str, remaining: tuple[int, ...] = ()):
        super().__init__(message)
        self.remaining = remaining


class StudMounts:
    def __init__(self, count, studs, underside_clear=None, *, above_clear=None, threaded_stops=None,
                 underside_receivers=None):
        self.underside_clear = underside_clear
        self.above_clear = above_clear
        self.threaded_stops = threaded_stops or {}
        self.threaded_neighbors = defaultdict(set)
        for member, stops in self.threaded_stops.items():
            for shaft, neighbor in stops:
                self.threaded_neighbors[shaft].add(member)
                self.threaded_neighbors[neighbor].add(member)
        self.overhead = defaultdict(set)
        self.motion = [defaultdict(set) for _ in range(count)]
        self.supports = [set() for _ in range(count)]
        faces = defaultdict(set)
        for stud, receiver, axis in studs:
            length = hypot(*axis)
            if not 0.99 < length < 1.01:
                raise BlockedStudPlacement("Invalid stud direction")
            direction = tuple(round(value / length, 5) for value in axis)
            self.motion[stud][receiver].add(direction)
            self.motion[receiver][stud].add(tuple(-v for v in direction))
            faces[receiver, direction].add(stud)
        for (receiver, axis), backing in faces.items():
            if len(backing) > 1:
                if (underside_clear is not None and axis == (0, -1, 0) and
                        (underside_receivers is None or receiver in underside_receivers)):
                    for part in backing:
                        self.overhead[part].add(receiver)
                else:
                    self.supports[receiver].update(backing)

    def can_seat(self, group, placed, incoming=()):
        """All engaged studs across the moving assembly's boundary must slide the same way."""
        if any((a in placed or a in incoming) and (b in placed or b in incoming)
               for part in group for a, b in self.threaded_stops.get(part, ())):
            return False
        if self.underside_clear is not None:
            fixed = placed.union(incoming)
            if any(fixed.intersection(self.overhead.get(part, ())) for part in group):
                if not all(self.underside_clear(part, fixed) for part in group):
                    return False
        directions = (axis for part in group for other, axes in self.motion[part].items()
                      if other in placed or other in incoming for axis in axes)
        first = next(directions, None)
        return all(dist(first, axis) < 1e-4 for axis in directions)

    def group_for(self, cap, placed, neighbors, foundation, limit):
        loose = self.supports[cap] - placed
        hanging = set()
        if self.above_clear is not None:
            # A trapped backing can travel with the cap on a verified downward insertion.
            fixed = placed | {cap}
            hanging = {
                part for part in self.motion[cap] if part not in placed
                and cap in self.overhead.get(part, ()) and not self.underside_clear(part, fixed)
            }
            loose |= hanging
        if len(loose) >= limit or loose & foundation:
            return None
        # Seat any independently attachable backing first. A loose backing can instead
        # go on the cover at the bench, if nothing else must go behind it first.
        if any(neighbors[part] & placed or self.supports[part] - placed for part in loose):
            return None
        # The individual backing pieces must also seat on the loose cover in order.
        if loose and (neighbors[cap] & placed) - self.motion[cap].keys():
            return None
        if hanging:
            directions = {axis for other in placed.intersection(self.motion[cap]) for axis in self.motion[cap][other]}
            if directions != {_DOWN} or any(not self.above_clear(part, placed) for part in hanging):
                return None
        for backing in permutations(sorted(loose)):
            bench = {cap}
            for part in backing:
                if (neighbors[part] & bench) - self.motion[part].keys() or not self.can_seat((part,), bench):
                    break
                bench.add(part)
            else:
                break
        else:
            return None
        if not self.can_seat(bench, placed):
            return None
        # A loose backing may also need a bracket that mounts in another direction.
        # Leave it loose until the bracket is seated if this move would trap the bracket.
        adjacent = {other for part in bench for other in self.motion[part] if other not in bench and other not in placed}
        adjacent.update(other for part in bench for other in self.threaded_neighbors.get(part, ())
                        if other not in bench and other not in placed)
        if any(not self.can_seat((other,), placed, bench) for other in adjacent):
            return None
        if self.underside_clear is not None:
            # An axle can block the upward path of a still-loose carrier even when
            # the axle has no studs of its own.
            fixed = placed | bench
            for part, covers in self.overhead.items():
                if part not in fixed and not covers.isdisjoint(fixed):
                    obstacles = fixed if covers & bench else bench
                    if not self.underside_clear(part, obstacles):
                        return None
        return backing

    def verify(self, order, groups, neighbors, foundation, cap_last=()):
        """Replay each printed assembly at the bench, then seat it on the preceding model."""
        if sorted(order) != list(range(len(neighbors))):
            raise BlockedStudPlacement("Incomplete stud insertion order")
        placed = set()
        ground_left = set(foundation)
        position = 0
        while position < len(order):
            size = groups.get(position, 1)
            members = order[position:position + size]
            group = set(members)
            if any(self.supports[part] - placed - group for part in members):
                raise BlockedStudPlacement("A cover closes over a missing backing piece")
            if (ground_left and not group <= foundation
                    or placed and not group <= foundation and not any(neighbors[i] & placed for i in members)):
                raise BlockedStudPlacement("The assembly has no available mounting point")
            if not self.can_seat(members, placed):
                raise BlockedStudPlacement("The engaged joints require incompatible insertion directions")
            if size > 1:
                # A bench cover is listed after the backing it spans. It holds the loose
                # pieces together while the builder connects this group off the model.
                bench_order = [members[-1], *members[:-1]] if position in cap_last else members
                seated = {bench_order[0]}
                for part in bench_order[1:]:
                    if not neighbors[part] & seated or not self.can_seat((part,), seated):
                        raise BlockedStudPlacement("The pieces cannot be connected at the bench")
                    seated.add(part)
            placed.update(group)
            ground_left.difference_update(group)
            position += size

    def arrange(self, baseline, neighbors, foundation, limit, blocked, underside_groups):
        """Preserve the connected planner's priorities. Revisit deferred covers as backing arrives."""
        ordinary = underside_groups(baseline)
        try:
            self.verify(baseline, ordinary, neighbors, foundation)
            return baseline, ordinary
        except BlockedStudPlacement:
            pass
        placed, order, groups = set(), [], {}
        ground_left = set(foundation)
        pending = list(baseline)
        while pending:
            start = len(order)
            for cap in pending:
                if cap in placed or (ground_left and cap not in foundation):
                    continue
                if placed and cap not in foundation and not neighbors[cap] & placed:
                    continue
                backing = self.group_for(cap, placed, neighbors, foundation, limit)
                if backing is None:
                    continue
                # Check the older upright-stack and axle rules in connected order, with
                # the cap holding its backing. Export the backing first in the bench step.
                group = {cap, *backing}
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
                    ground_left.difference_update(group)
            if len(order) == start:
                raise BlockedStudPlacement("No connected order seats the remaining studded faces", tuple(pending))
            pending = [part for part in pending if part not in placed]
        bench_starts = set(groups)
        occupied = {pos for start, size in groups.items() for pos in range(start, start + size)}
        for start, size in underside_groups(order).items():
            if occupied.isdisjoint(range(start, start + size)):
                groups[start] = size
        self.verify(order, groups, neighbors, foundation, bench_starts)
        return order, groups
