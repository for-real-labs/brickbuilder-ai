"""Guest-side stock packing for an ordered solid and its visible finishes."""

import json

if __package__:
    from ..grid import B, P, T
    from ..kit import ry


class Courses:
    """Pack bricks across the seams of the preceding course.

    A union of vertical columns is an inexpensive way to choose bonds. It is
    never used to certify connectivity. The host measures every physical part.
    """

    def __init__(self, cells, covered, stock, limits, smooth):
        self.cells, self.covered = cells, covered
        self.stock, self.limits, self.smooth = stock, limits, smooth
        self.parent = {}
        self.available = {}
        self.tops = {}
        self.floor = min((p[2] for p in cells), default=0)
        self.output = []
        self.owners = {}

    def root(self, key):
        while key in self.parent:
            other = self.parent[key]
            if other in self.parent:
                self.parent[key] = self.parent[other]
            key = other
        return key

    def choices(self, color, tile):
        key = color, tile
        if key not in self.available:
            options = []
            for table, height, smooth in ((P, 1, False), (B, 3, False), (T, 1, True)):
                if smooth and not tile:
                    continue
                for (w, d), pid in table.items():
                    pid = str(pid)
                    if color not in self.stock.get(pid, ()):
                        continue
                    options.append((pid, w, d, height, 0, smooth))
                    if w != d:
                        options.append((pid, d, w, height, 90, smooth))
            self.available[key] = options
        return self.available[key]

    def pack(self, phase, bonds, *, grid_out=None):
        filled = set()
        exposed = {
            p for p in self.cells if (p[0], p[1], p[2] + 1) not in self.cells and p not in self.covered
        }

        def rank(p):
            x, z, h = p
            # Reverse alternate courses to stagger end joints.
            flip = -1 if (h + (phase in (1, 5))) % 2 else 1
            # Cross a weak seam from the other axis. Keep the tiled finish
            # in the load repair, even when compact packing would prefer studs.
            if phase in (4, 6):
                return h, flip * x, flip * z
            return h, flip * z, flip * x

        for start in sorted(self.cells, key=rank):
            if start in filled:
                continue
            x, z, h = start
            color = self.cells[start]
            flip = -1 if (h + (phase in (1, 5))) % 2 else 1
            tile = self.smooth and start in exposed
            best, winner = None, None
            for pid, w, d, height, yaw, smooth in self.choices(color, tile):
                if phase == 4 and height > 1 and h < self.floor + 2:
                    # Cross-bond the first two courses when a wide plinth
                    # would otherwise split at a single-stud joint.
                    continue
                if self.limits is not None and not self.limits.get((pid, color), 0):
                    continue
                end = x + flip * (w - 1), z + flip * (d - 1), h + height - 1
                if self.cells.get(end) != color or end in filled:
                    continue
                left, front = min(x, end[0]), min(z, end[1])
                points = [
                    (a, b, c)
                    for a in range(left, left + w)
                    for b in range(front, front + d)
                    for c in range(h, h + height)
                ]
                if any(
                    self.cells.get(pt) != color or pt in filled or (smooth and pt not in exposed)
                    for pt in points
                ):
                    continue
                if bonds and any(pt in bonds and bonds[pt] not in points for pt in points):
                    continue
                feet = {(a, b) for a, b, c in points if c == h}
                roots = {self.root(self.tops[a, b, h]) for a, b in feet if (a, b, h) in self.tops}
                area = w * d
                joins = max(0, len(roots) - 1)
                # An economical long plate which ties several supports outranks
                # an equally sized stack directly above a single seam.
                # Smooth cladding at a free edge is useful only if it can be
                # retained. Prefer spanning all the way to a real mating layer
                # over smaller, unattached tiles or plates of the same color.
                attached = bool(roots) or (
                    not smooth and any((a, b, h + height - 1) not in exposed for a, b in feet)
                )
                # Leave a tile course where an otherwise cheap brick
                # would put a broad field of studs on the finished shell.
                can_finish = True
                if phase in (3, 5) and not smooth and self.smooth:
                    visible = sum((i, j, h + height - 1) in exposed for i, j in feet)
                    can_finish = visible == 0
                score = (
                    attached,
                    # Under a hard piece limit, tie longer courses before
                    # choosing the tile finish. Keep the same occupied cells.
                    smooth and phase != 6,
                    can_finish,
                    area * (height + 1) + joins * 6,
                    smooth,
                    min(w, d),
                    (w - d) * flip,
                )
                if best is None or score > best:
                    best = score
                    winner = (pid, left, front, w, d, height, yaw, points, feet, roots)
            if winner is None:
                raise ValueError(
                    f"No stocked fill at {start} for color {color}. Change that region's color or dimensions."
                )
            pid, left, front, w, d, height, yaw, points, feet, roots = winner
            if self.limits is not None:
                self.limits[pid, color] -= 1
            filled.update(points)
            node = len(self.output)
            for pt in points:
                self.owners[pt] = node
            for root in roots:
                self.parent[root] = node
            for a, b in feet:
                self.tops[a, b, h + height] = node
            if grid_out is not None:
                grid_out.append((pid, left, front, color, yaw, h))
            self.output.append(
                (pid, color, 20 * left + 10 * w, -8 * (h + height), 20 * front + 10 * d, ry(yaw))
            )

    def braces(self, protected):
        """Bridge thin decorative overhangs with a stocked cap or underside strap.

        Both studs must cross the seam. Never fill an explicit opening, move
        a requested part or span more than one cell of unsupported material.
        """
        cells = dict(self.cells)
        locked = {}
        for x, z, h in self.owners:
            start = x, z, h
            if start in self.covered or start in locked:
                continue
            for end in ((x + 1, z, h), (x, z + 1, h)):
                if end not in self.owners or end in self.covered or end in locked:
                    continue
                a, b = self.root(self.owners[start]), self.root(self.owners[end])
                if a == b:
                    continue
                color = next(
                    (c for c in (self.cells[start], self.cells[end]) if c in self.stock.get("3023b", ())),
                    None,
                )
                if color is None:
                    continue
                for dh in (-1, 1):
                    p, q = (x, z, h + dh), (end[0], end[1], h + dh)
                    if any(point in cells or point in protected or point in self.covered for point in (p, q)):
                        continue
                    if dh < 0 and h == self.floor:
                        continue
                    cells[p] = cells[q] = color
                    locked[p] = q
                    locked[q] = p
                    self.parent[b] = a
                    break
                if a in self.parent or b in self.parent:
                    break
            if len(locked) >= 32:
                break
        return cells, locked

    def reinforce(self, bonds):
        """Force one stocked plate across each exposed break on the next packing pass."""
        seen = dict(bonds)
        for point in self.owners:
            if point in seen:
                continue
            x, z, h = point
            for neighbor in ((x + 1, z, h), (x, z + 1, h)):
                if neighbor in seen or self.cells.get(neighbor) != self.cells[point]:
                    continue
                a, b = self.root(self.owners[point]), self.root(self.owners[neighbor])
                if a == b or self.cells[point] not in self.stock.get("3023b", ()):
                    continue
                seen[point] = neighbor
                seen[neighbor] = point
                self.parent[b] = a
                break
        return seen


def brace_edges(cells, protected, seams, ledges):
    """Cross each step with one physical part. Leave all painted cells intact."""
    ties = dict(seams or {})
    floor = min((p[2] for p in cells), default=0)
    for required, choices in ledges:
        sites = set()
        for source, edge in choices:
            if edge[:2] in sites:
                continue
            if source not in cells or source in ties or edge in ties:
                continue
            if edge in protected or edge in cells or edge[2] < floor:
                continue
            cells[edge] = cells[source]
            ties[source], ties[edge] = edge, source
            sites.add(edge[:2])
            if len(sites) == required:
                break
        else:
            raise ValueError("No clear ledge to brace the detached part.")
    return ties


def inventory(model=None):
    try:
        with open("refs/inventory.csv") as stream:
            lines = stream.read().splitlines()[1:]
    except FileNotFoundError:
        return None
    lots = {}
    for line in lines:
        pid, color, n = line.split(",")
        lots[pid, int(color)] = int(n)
    if model is not None:
        # A referenced unit uses one set of physical pieces per instance.
        # Count only reachable definitions, including children of children.
        pending = [model.name]
        instances = 0
        while pending:
            group = pending.pop()
            instances += 1
            if instances > 128:
                raise ValueError("Too many mounted units or cyclic child definitions.")
            for line in model.groups[group]:
                fields = line.split(maxsplit=14)
                if fields[-1] in model.groups:
                    pending.append(fields[-1])
                    continue
                key = fields[-1].removesuffix(".dat"), int(fields[1])
                if key in lots:
                    lots[key] -= 1
                    if lots[key] < 0:
                        raise ValueError(f"Inventory exceeded for {key}")
    return lots


def laminate(m, cells, covered, smooth, phase, protected, seams=None):
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    limits = inventory(m)
    bonds = dict(seams or {})
    if any(pt not in cells or cells[pt] != cells.get(mate) for pt, mate in bonds.items()):
        raise ValueError("A proposed bond would change the specified shape or color.")
    winner = None
    best = None
    for iteration in range(5):
        packed = Courses(cells, covered, stock, None if limits is None else limits.copy(), smooth)
        try:
            packed.pack(phase, bonds)
        except ValueError:
            if winner is not None:
                break
            raise
        groups = len({packed.root(i) for i in range(len(packed.output))})
        if best is None or (groups, len(packed.output)) < best:
            winner = packed.output
            best = groups, len(winner)
        if groups <= 1:
            break
        if iteration < 3 and phase == 2:
            cells, extra = packed.braces(protected)
            if extra:
                bonds.update(extra)
                continue
        better = packed.reinforce(bonds)
        if len(better) == len(bonds):
            break
        bonds = better
    for item in winner:
        m.add(*item)
