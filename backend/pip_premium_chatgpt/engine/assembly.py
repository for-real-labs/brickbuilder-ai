"""Plan assembly by taking a connected model apart, then replay the moves.

For a removable unit every live mating face must release in the same direction.
The rest must stay connected. Reversing a legal withdrawal makes a placement
with a known approach and a real attachment, including from underneath.
"""

import heapq
from collections import defaultdict

import numpy as np

from .contact import TOL, contact, envelopes


def flip(d):
    return tuple(-k for k in d)


def direction(d):
    return tuple(float(v) for v in np.round(d, 8))


def reaches(graph, live, start, skip=(), targets=None):
    seen = {start}
    todo = [start]
    for i in todo:
        for j in graph[i]:
            if j in live and j not in seen and j not in skip:
                seen.add(j)
                todo.append(j)
        if targets is not None and targets <= seen:
            break
    return seen


class NoSequence(ValueError):
    pass


class Planner:
    def __init__(
        self, parts, adj, precedence, drivers, panels, wheels, preferred, frames=None, *, pulls=None
    ):
        self.parts = parts
        self.adj = adj
        self.lo, self.hi = envelopes(parts)
        self.groups = {i: (i,) for i in range(len(parts))}
        self.owner = list(range(len(parts)))
        self.kinds = {}
        for host, unit, kind in [
            *((b, panes, "window") for b, panes in (frames or {}).items()),
            *((base, (leaf,), "bearing") for leaf, base in drivers.items()),
            *((b, others, "wheel") for b, others in wheels.items()),
        ]:
            self.groups[host] = (host, *unit)
            for i in unit:
                del self.groups[i]
                self.owner[i] = host
            self.kinds[host] = kind
        self.graph = {i: {} for i in self.groups}
        self.pins = panels
        self.priority = {self.owner[i]: k for k, i in enumerate(preferred)}
        self.candidates = {}
        for a, b in sorted(precedence):
            i, j = self.owner[a], self.owner[b]
            if i == j:
                continue
            if pulls and (a, b) in pulls:
                d = direction(pulls[a, b])
            else:
                d = direction(parts[b].matrix[:, 1] if b in panels else -parts[b].matrix[:, 1])
            if i in self.graph[j] and self.graph[j][i] != d:
                raise NoSequence(a, b)
            self.graph[j][i] = d
            self.graph[i][j] = flip(d)
        for i, neighbours in enumerate(adj):
            for j in neighbours:
                if (
                    self.owner[i] != self.owner[j]
                    and self.owner[j] not in self.graph[self.owner[i]]
                ):
                    raise NoSequence(i, j)

    def possible(self, i, d):
        key = (i, d)
        if key not in self.candidates:
            lo, hi = self.lo[i].copy(), self.hi[i].copy()
            # Infinite withdrawal ray. Only pairs that overlap this entire
            # swept box need the more expensive mesh interval test.
            for k, x in enumerate(d):
                if x > 1e-7:
                    hi[k] = np.inf
                if x < -1e-7:
                    lo[k] = -np.inf
            ids = np.flatnonzero(((self.lo < hi - TOL) & (self.hi > lo + TOL)).all(1))
            self.candidates[key] = [
                int(j) for j in ids if self.owner[i] != self.owner[j] and j not in self.adj[i]
            ]
        return self.candidates[key]

    def blocker(self, unit, live, d):
        for i in self.groups[unit]:
            for j in self.possible(i, d):
                if self.owner[j] in live and contact(self.parts[i], self.parts[j], d) == 2:
                    return self.owner[j]
        return None

    def plan(self):
        live = set(self.groups)
        panels = []
        # Socket studs face into the body. Each complete feather must travel
        # from outside onto its ball. Do not try attaching the socket first.
        for socket, ball in self.pins.items():
            chunk = reaches(self.graph, live, socket, {self.owner[ball]})
            if chunk.intersection(self.pins.keys()) != {socket} or chunk.intersection(
                self.pins.values()
            ):
                raise NoSequence(socket, ball)
            live.difference_update(chunk)
            panels.append((socket, ball, chunk))
        ops = self.order(live.copy())
        for socket, ball, chunk in panels:
            d = self.graph[socket][ball]
            for unit in chunk:
                other = self.blocker(unit, live, d)
                if other is not None:
                    raise NoSequence(unit, other)
            module = self.order(chunk.copy())
            module[-1].setdefault("joins", []).append(
                {"length": len(module), "pull": d, "links": [ball]}
            )
            ops += module
            live.update(chunk)
        return ops

    def op(self, i, d, links):
        return {
            "ids": self.groups[i],
            "pull": d,
            "links": sorted(links),
            "kind": self.kinds.get(i, "part"),
        }

    def order(self, live):
        if not live:
            raise NoSequence()
        heap = []
        waiting = defaultdict(list)
        dormant = set()
        queued = set()

        def offer(i):
            if i in queued:
                return
            queued.add(i)
            heapq.heappush(heap, (-self.priority[i], i))

        for i in live:
            offer(i)
        removed = []
        while len(live) > 1:
            if not heap:
                if dormant and len(dormant) < len(live):
                    for i in dormant:
                        offer(i)
                    dormant.clear()
                else:
                    break
            begin = len(live)
            while heap and len(live) > 1:
                _, i = heapq.heappop(heap)
                queued.remove(i)
                dormant.discard(i)
                links = self.graph[i].keys() & live
                if not links:
                    raise NoSequence(i)
                lead = min(links)
                d = self.graph[i][lead]
                mismatch = next((j for j in links if self.graph[i][j] != d), None)
                if mismatch is not None:
                    # Either mate leaving may unlock a two-sided grip.
                    waiting[lead].append(i)
                    waiting[mismatch].append(i)
                    continue
                if len(links) > 1 and not links <= reaches(self.graph, live, lead, {i}, links):
                    dormant.add(i)
                    continue
                obstacle = self.blocker(i, live, d)
                if obstacle is not None:
                    waiting[obstacle].append(i)
                    continue
                live.remove(i)
                removed.append(self.op(i, d, links))
                for k in waiting.pop(i, ()):
                    if k in live:
                        offer(k)
            if len(live) == begin:
                break
        if len(live) > 1:
            split = self.split(live)
            if split:
                chunk, d, links = split
                base = self.order(live - chunk)
                module = self.order(chunk.copy())
                module[-1].setdefault("joins", []).append(
                    {"length": len(module), "pull": d, "links": sorted(links)}
                )
                return base + module + list(reversed(removed))
            raise NoSequence(*sorted(live)[:12])
        return [self.op(live.pop(), (), []), *reversed(removed)]

    def split(self, live):
        # A cap can tie several otherwise separate lower pieces together.
        # Keep the cap and those pieces as one module while removing it.
        g = self.graph
        tried = set()

        def expand(seed, d, cap):
            cut = {seed}
            queue = [seed]
            for i in queue:
                for j, normal in g[i].items():
                    if j in live and j not in cut and d != normal:
                        cut.add(j)
                        queue.append(j)
                if len(cut) > cap:
                    return
            if (frozenset(cut), d) in tried:
                return
            tried.add((frozenset(cut), d))
            while len(cut) <= cap:
                links = {j for k in cut for j in g[k] if j in live and j not in cut}
                if not links:
                    return
                first = min(links)
                if len(links) > 1 and not links <= reaches(g, live, first, cut, links):
                    # Keep the largest component as the main build. Other
                    # branches are assembled on the loose module first.
                    seen = set()
                    groups = []
                    for j in sorted(links):
                        if j in seen:
                            continue
                        branch = reaches(g, live, j, cut)
                        groups.append(branch)
                        seen.update(branch)
                    base = max(groups, key=len)
                    cut = live - base
                    if len(cut) > cap:
                        return
                    continue
                base = live - cut
                if any(self.blocker(i, base, d) is not None for i in cut):
                    return
                return cut, d, links

        seeds = sorted(live, key=self.priority.get, reverse=True)
        for limit in (8, 48, len(live) // 2):
            cap = min(limit, len(live) // 2)
            for i in seeds:
                for d in dict.fromkeys(v for k, v in g[i].items() if k in live):
                    result = expand(i, d, cap)
                    if result:
                        return result
            tried.clear()

    def verify(self, ops):
        """Independently reconstruct the active builds from the written order.
        A join must name precisely the section just completed and every
        anchor on its parent. No implicit holding or later supports.
        """
        stack = []
        used = set()
        joins = 0

        def attach(fixed, moving, move):
            links = {}
            for i in moving:
                for j, d in self.graph[i].items():
                    if j in fixed:
                        links[i, j] = d
            if not links or {j for _, j in links} != set(move["links"]):
                raise NoSequence(min(moving))
            d = tuple(move["pull"])
            if any(x != d for x in links.values()):
                raise NoSequence(min(moving))
            for i in moving:
                other = self.blocker(i, fixed, d)
                if other is not None:
                    raise NoSequence(i, other)
            fixed.update(moving)

        for k, op in enumerate(ops):
            i = op["ids"][0]
            if (
                i in used
                or self.groups.get(i) != tuple(op["ids"])
                or op["kind"] != self.kinds.get(i, "part")
            ):
                raise NoSequence(i)
            used.add(i)
            if not op["pull"]:
                if op["links"]:
                    raise NoSequence(i)
                stack.append((k, {i}))
            elif stack:
                attach(stack[-1][1], {i}, op)
            else:
                raise NoSequence(i)
            for move in op.get("joins", ()):
                start, unit = stack.pop()
                if start != k + 1 - move["length"] or not stack:
                    raise NoSequence(i)
                attach(stack[-1][1], unit, move)
                joins += 1
        if len(stack) != 1 or stack[0][1] != self.groups.keys():
            raise NoSequence()
        return {
            "units": len(ops),
            "subassemblies": joins,
            "preassembled_wheels": sum(v == "wheel" for v in self.kinds.values()),
            "preassembled_joints": sum(v == "bearing" for v in self.kinds.values()),
            "verified_connections": len(ops) - 1,
            "replay_verified": True,
        }


class Sequence(list):
    def __init__(self, ops):
        super().__init__(i for op in ops for i in op["ids"])
        self.operations = ops


def remap(ops, number):
    """Translate both units and their supporting pieces to exported IDs."""

    def alter(move):
        return dict(move, links=sorted(number[i] for i in move["links"]))

    result = []
    for op in ops:
        value = alter(op)
        value["ids"] = [number[i] for i in op["ids"]]
        if "joins" in op:
            value["joins"] = [alter(m) for m in op["joins"]]
        result.append(value)
    return result
