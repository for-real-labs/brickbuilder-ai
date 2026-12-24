"""Plan backwards. Each removed component must have a clear way out and
leave one connected remainder. Reversing the moves gives insertion paths.
"""

from dataclasses import dataclass


def components(links, scope=None):
    remaining = set(range(len(links))) if scope is None else set(scope)
    groups = []
    while remaining:
        group = [remaining.pop()]
        for i in group:
            new = remaining.intersection(links[i])
            remaining.difference_update(new)
            group.extend(sorted(new))
        groups.append(group)
    return sorted(groups, key=len, reverse=True)


def _connected_after(links, removed, rest):
    # Every remaining component must contain a former neighbour of the cut.
    targets = {j for i in removed for j in links[i] if j in rest}
    if len(targets) <= 1:
        return bool(targets)
    queue = [targets.pop()]
    seen = set(queue)
    for i in queue:
        for j in links[i]:
            if j in rest and j not in seen:
                targets.discard(j)
                if not targets:
                    return True
                seen.add(j)
                queue.append(j)
    return False


@dataclass(frozen=True)
class Move:
    members: tuple[int, ...]
    outward: tuple[float, ...] | None
    children: tuple["Move", ...] = ()


def _compatible(direction, allowed):
    return direction in allowed or any(sum(a*b for a, b in zip(direction, v)) > 0.9999 for v in allowed)


def _pull(links, bodies, start, direction, active, capacity):
    """Carry along pieces locked to the mover by transverse or opposing joints."""
    batch = [start]
    for i in batch:
        for j, allowed in links[i].items():
            if j in active and j not in batch and not _compatible(direction, allowed):
                if len(batch) == capacity:
                    return None
                batch.append(j)
    if len(batch) == len(active):
        return None
    rest = active.difference(batch)
    if not _connected_after(links, batch, rest):
        if len(batch) == capacity:
            return None
        # A support may have captive trim underneath an overhang. Carry
        # those islands with the support and install the whole unit.
        islands = components(links, rest)
        if len(active) - len(islands[0]) > capacity:
            return None
        for island in islands[1:]:
            batch.extend(island)
        rest = set(islands[0])
    if any(bodies.blocker(i, direction, rest) is not None for i in batch):
        return None
    if len(batch) == 1:
        return Move((start,), direction)
    # Verify the internal assembly in isolation, then carry it as a unit.
    mini = _remove(links, bodies, set(batch), batch, bench=True)
    if len(mini) == len(batch):
        return Move(tuple(batch), direction, tuple(reversed(mini)))
    return None


def _remove(links, bodies, active, order, bench=False):
    moves = []
    # A nearly locked core can shed just one piece per scan. Limit the
    # work for each search order, then let the planner try splitting it.
    remaining = max(1000, 120_000_000 // len(links))
    while len(active) > 1:
        before = len(active)
        for capacity in ((1,) if bench else (1, 5)):
            for i in order:
                if i not in active or len(active) == 1:
                    continue
                exits = {v for j, options in links[i].items() if j in active for v in options}
                for direction in sorted(exits, key=lambda v: (v[1], v)):
                    if not remaining:
                        return moves
                    remaining -= 1
                    move = _pull(links, bodies, i, direction, active, capacity)
                    if move:
                        active.difference_update(move.members)
                        moves.append(move)
                        break
            if len(active) < before:
                break
        if len(active) == before:
            break
    if len(active) == 1:
        moves.append(Move((active.pop(),), None))
    return moves


def _splits(links, bodies, active):
    """Split a locked core along an assembly plane. Test the actual sweep,
    including protrusions on both sides, before committing to a split.
    """
    for axis, sign in ((1, -1), (0, 1), (2, 1)):
        direction = tuple(sign if i == axis else 0 for i in range(3))
        ordered = sorted(active, key=lambda i: sign * bodies.center[i, axis])
        boundaries = [k for k in range(1, len(ordered))
                      if bodies.center[ordered[k], axis] != bodies.center[ordered[k-1], axis]]
        tested = set()
        # Sample across the extent, with a preference for balanced halves.
        for k in sorted(boundaries[::max(1, len(boundaries)//24)], key=lambda k: abs(2*k - len(active))):
            top = components(links, ordered[k:])[0]
            if len(top) < 2 or len(top) in tested:
                continue
            tested.add(len(top))
            base = active.difference(top)
            if any(j in base and not _compatible(direction, allowed)
                   for i in top for j, allowed in links[i].items()):
                continue
            if len(components(links, base)) != 1:
                continue
            if not any(bodies.blocker(i, direction, base) is not None for i in top):
                yield base, set(top), direction


def _modules(links, bodies):
    """Find separate sections and small branches mounted by a single pair.

    A section name is only a hint. Copies may have different obstructions,
    and a decorative section can contain several disconnected placements.
    """
    named = {}
    for i, part in enumerate(bodies.parts):
        named.setdefault(part.section, []).append(i)
    for indices in named.values():
        for group in components(links, indices):
            if 3 <= len(group) <= min(120, len(links) // 2):
                yield group

    # Also recover movable details from a flat file. Stop walking once the
    # far side of the joint connects back or grows beyond a small module.
    branches = []
    for i, neighbours in enumerate(links):
        for j in neighbours:
            seen = {i}
            branch = [i]
            for k in branch:
                if len(branch) > 32 or j in seen:
                    break
                for n in links[k]:
                    if n not in seen and (k, n) != (i, j):
                        seen.add(n)
                        branch.append(n)
            if j not in seen and 5 <= len(branch) <= min(32, len(links) // 3):
                branches.append(branch)
    yield from sorted(branches, key=len, reverse=True)


def _prefabricate(links, bodies, active):
    """Remove accessible modules intact, checking both build and mounting."""
    for index, group in enumerate(_modules(links, bodies)):
        if index >= 256:
            break
        if len(active) < 2 * len(group) or not active.issuperset(group):
            continue
        rest = active.difference(group)
        joints = [axes for i in group for j, axes in links[i].items() if j in rest]
        if not joints or not _connected_after(links, group, rest):
            continue
        for direction in sorted(set.intersection(*joints), key=lambda d: (d[1], d)):
            if any(bodies.blocker(i, direction, rest) is not None for i in group):
                continue
            order = sorted(group, key=lambda i: (bodies.center[i, 1], -i))
            remaining = set(group)
            moves = _remove(links, bodies, remaining, order)
            if not remaining:
                active.difference_update(group)
                yield Move(tuple(group), direction, tuple(reversed(moves)))
            break


def dismantle(links, bodies):
    # Bound alternative decompositions. Failure gives the agent the locked
    # core to redesign, never an unchecked fallback order.
    attempts = 24

    def plan(scope, depth):
        nonlocal attempts
        attempts -= 1
        high = sorted(scope, key=lambda i: (bodies.center[i, 1], -i))
        best = scope
        tail = []
        for order in (high, sorted(scope, reverse=True)):
            active = set(scope)
            moves = _remove(links, bodies, active, order)
            if not active:
                return list(reversed(moves)), []
            if len(active) < len(best):
                best = active
                tail = list(reversed(moves))
        if depth < 5 and attempts >= 2:
            for base, top, direction in _splits(links, bodies, best):
                if attempts < 2:
                    break
                upper, _ = plan(top, depth + 1)
                if not upper or not attempts:
                    continue
                lower, _ = plan(base, depth + 1)
                if lower:
                    mount = Move(tuple(sorted(top)), direction, tuple(upper))
                    return [*lower, mount, *tail], []
        return [], sorted(best)

    whole = set(range(len(links)))
    if len(links) >= 24:
        core = whole.copy()
        modules = list(_prefabricate(links, bodies, core))
        if modules:
            base, _ = plan(core, 0)
            if base:
                return [*base, *reversed(modules)], []
            attempts = 24
    return plan(whole, 0)


def blocked_pairs(links, bodies, stuck):
    """Prioritize parts blocking one another over incidental obstructions."""
    active = set(stuck)
    pairs = []
    seen = set()
    for i in stuck[:512]:
        joints = [axes for j, axes in links[i].items() if j in active]
        if not joints:
            continue
        for direction in sorted(set.intersection(*joints)):
            j = bodies.blocker(i, direction, active - {i})
            if j is None:
                continue
            if (j, i) in seen:
                return [(j, i), (i, j)]
            seen.add((i, j))
            pairs.append((i, j))
    return pairs[:8]
