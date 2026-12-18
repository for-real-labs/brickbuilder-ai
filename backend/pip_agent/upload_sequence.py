"""Connections and approximate ordering for imported models only."""
import numpy as np

from .sequence import MAX_PARTS_PER_STEP, Plan

# 48989 has two pins on each face, spaced two studs apart. Beam holes
# run along local Z and open along local Y. Dimensions are in LDraw units.
BEAM_LENGTHS = {"32523": 3, "32316": 5, "32524": 7, "40490": 9, "32525": 11, "41239": 13, "32278": 15}
PIN_PLAY = 1.3


def chain_link_joints(parts):
    """Match a 3711 link's transverse pin to the next link's socket in LDraw units."""
    links = [(i, np.asarray(p.position), np.reshape(p.matrix, (3, 3)))
             for i, p in enumerate(parts) if p.part == "3711"]
    if len(links) < 2:
        return
    sockets = np.array([position for _, position, _ in links])
    pins = sockets + 16 * np.array([frame[:, 2] for _, _, frame in links])
    for index, origin, frame in links:
        # The pin is 16 LDU along local Z. Both hinge axes run along local X.
        pin = origin + 16 * frame[:, 2]
        candidates = np.flatnonzero(np.linalg.norm(sockets - pin, axis=1) <= 0.5)
        if len(candidates) != 1:
            continue
        if np.count_nonzero(np.linalg.norm(pins - sockets[candidates[0]], axis=1) <= 0.5) != 1:
            continue
        other, _, axes = links[candidates[0]]
        if abs(frame[:, 0] @ axes[:, 0]) < 0.9999 or frame[:, 2] @ axes[:, 2] < 0.7:
            continue
        yield min(index, other), max(index, other)


def cross_block_joints(parts):
    beams = [(i, np.asarray(p.position), np.reshape(p.matrix, (3, 3)), BEAM_LENGTHS[p.part])
             for i, p in enumerate(parts) if p.part in BEAM_LENGTHS]
    if not beams:
        return
    centers = np.array([center for _, center, _, _ in beams])
    for index, block in enumerate(parts):
        if block.part != "48989":
            continue
        frame = np.reshape(block.matrix, (3, 3))
        for k in np.flatnonzero(np.linalg.norm(centers - block.position, axis=1) < 170):
            other, center, axes, length = beams[k]
            if abs(frame[:, 2] @ axes[:, 1]) < 0.9999 or abs(frame[:, 1] @ axes[:, 2]) < 0.9999:
                continue
            # Require both pins on the same face to seat fully in distinct holes.
            for face in (-20, 20):
                pins = np.array([[0, -20, face], [0, 20, face]]) @ frame.T + block.position
                local = (pins - center) @ axes
                holes = np.rint(local[:, 2] / 20)
                if (abs(holes[0] - holes[1]) == 2 and max(abs(holes)) <= length // 2
                        and np.all(abs(local[:, 1]) <= 0.5)
                        and np.all(np.hypot(local[:, 0], local[:, 2] - holes * 20) <= PIN_PLAY)):
                    yield min(index, other), max(index, other)
                    break


def suggested_order(parts, pairs):
    """Grow from a low, well-connected piece. Bridge gaps by proximity only when necessary."""
    neighbors = [set() for _ in parts]
    for a, b in pairs:
        neighbors[a].add(b)
        neighbors[b].add(a)
    points = np.array([p.position for p in parts])
    remaining = set(range(len(parts)))
    # Fit the drive before wrapping the chain. This is an ordering hint only,
    # never evidence that the teeth mesh or that the chain is tensioned.
    chain = {i for i, part in enumerate(parts) if part.part == "3711"} if any(
        part.part == "3649" for part in parts) else set()
    current = max(remaining - chain, key=lambda i: (points[i, 1], len(neighbors[i]), -i))
    distance = np.full(len(parts), np.inf)
    frontier = set()
    order, steps = [], []
    step = 1
    group = set()
    nearby = distance
    while remaining:
        # Keep nearby placements together even where connector data is missing.
        start_chain = current in chain and group.isdisjoint(chain)
        distant = nearby[current] > 45 and not neighbors[current].intersection(group)
        if group and (len(group) >= MAX_PARTS_PER_STEP or start_chain or distant):
            step += 1
            group.clear()
        group.add(current)
        order.append(current)
        steps.append(step)
        remaining.remove(current)
        frontier.discard(current)
        frontier.update(neighbors[current] & remaining)
        if not remaining:
            break
        nearby = np.linalg.norm(points - points[current], axis=1)
        distance = np.minimum(distance, nearby)
        eligible = remaining - chain or remaining
        current = min(frontier & eligible or eligible, key=lambda i: (
            -len(neighbors[i] - remaining), nearby[i] if i in frontier else distance[i], -points[i, 1], i))
    return Plan(tuple(order), tuple(steps), frozenset())
