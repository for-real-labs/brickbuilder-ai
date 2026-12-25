"""Dependency-free rectangle layouts for the isolated feature builder."""

from collections import Counter
from csv import DictReader
from functools import lru_cache


@lru_cache(maxsize=4096)
def _cuts(sizes, w, d):
    """Shortest internal seams across straight cuts, then fewest pieces."""
    if (w, d) in sizes:
        return 0, 1, 0, 0
    best = None
    for along_x, span, seam in ((True, w, d), (False, d, w)):
        for i in range(1, span // 2 + 1):
            a, b = ((i, d), (w - i, d)) if along_x else ((w, i), (w, d - i))
            left, right = _cuts(sizes, *a), _cuts(sizes, *b)
            if left and right:
                # Prefer a long first row on an otherwise equal layout.
                trial = (left[0] + right[0] + seam, left[1] + right[1], i if along_x else 0, 0 if along_x else i)
                if best is None or trial < best:
                    best = trial
    return best


def _rectangles(sizes, w, d, x=0, z=0):
    _, _, dx, dz = _cuts(sizes, w, d)
    if dx or dz:
        yield from _rectangles(sizes, w - dx, d - dz, x, z)
        yield from _rectangles(sizes, dx or w, dz or d, x + w - (dx or w), z + d - (dz or d))
    else:
        yield x, z, w, d


def _greedy(sizes, w, d, x=0, z=0):
    """Existing largest-first grid, used as a piece-count upper bound."""
    if not w or not d:
        return []
    size = max(((u * v, u, v) for u, v in sizes if u <= w and v <= d), default=None)
    if not size:
        return None
    _, u, v = size
    right = _greedy(sizes, w - u, v, x + u, z)
    lower = _greedy(sizes, w, d - v, x, z + v)
    if right is not None and lower is not None:
        return [(x, z, u, v), *right, *lower]
    return None


def _connected(lower, upper):
    """Two filled plate courses are a single object only if the overlap graph connects."""
    links = [set() for _ in range(len(lower) + len(upper))]
    owner = {}
    for i, (x, z, u, v) in enumerate(lower):
        for cx in range(x, x + u):
            for cz in range(z, z + v):
                owner[cx, cz] = i
    for j, (x, z, u, v) in enumerate(upper, len(lower)):
        links[j] = {owner[cx, cz] for cx in range(x, x + u) for cz in range(z, z + v)}
        for i in links[j]:
            links[i].add(j)
    seen = {0}
    queue = [0]
    for i in queue:
        queue.extend(links[i] - seen)
        seen.update(links[i])
    return len(seen) == len(links)


def _layers(sizes, w, d):
    """Alternative joint patterns for the other course, including narrow strips."""
    if not _cuts(sizes, w, d):
        return
    first = list(_rectangles(sizes, w, d))
    yield first
    if len(first) == 1:
        return
    yield [(w - x - u, d - z - v, u, v) for x, z, u, v in first]
    if _cuts(sizes, d, w):
        yield [(z, x, v, u) for x, z, u, v in _rectangles(sizes, d, w)]
    for k in (4, 2, 1, 3):
        if k < w and _cuts(sizes, k, d) and _cuts(sizes, w - k, d):
            yield [*_rectangles(sizes, k, d), *_rectangles(sizes, w - k, d, k)]
        if k < d and _cuts(sizes, w, k) and _cuts(sizes, w, d - k):
            yield [*_rectangles(sizes, w, k), *_rectangles(sizes, w, d - k, 0, k)]


def _enough_area(heights, d, options, balance, pools):
    """Prune only when even an optimistic use of the remaining stock leaves holes."""
    needed = len(heights) * d - sum(heights)
    counted = set()
    # Options are sorted by area. Count the largest shape that still fits for each shared lot.
    for area, u, v, _, part in reversed(options):
        pool = pools.get(str(part))
        if pool in counted or balance.get(pool, 1) <= 0:
            continue
        # A future piece can sit above a notch but cannot cross an occupied column.
        if not any(max(heights[i : i + u]) + v <= d for i in range(len(heights) - u + 1)):
            continue
        if pool is None:
            return True
        counted.add(pool)
        needed -= area * balance[pool]
        if needed <= 0:
            return True
    return False


def _constrained(w, d, options, left, pools):
    """Bounded backtracking on the first uncovered cell. Commit only a complete panel."""
    # Column heights compactly describe the remaining area, including L-shaped gaps.
    stack = [((0,) * w, (), left)]
    seen = set()
    for _ in range(1024):
        if not stack:
            break
        heights, layout, balance = stack.pop()
        z = min(heights)
        if z == d:
            return layout
        state = heights, tuple(balance.values())
        if state in seen:
            continue
        seen.add(state)
        if not _enough_area(heights, d, options, balance, pools):
            continue
        x = heights.index(z)
        for _, u, v, angle, part in options:
            pool = pools.get(str(part))
            if x + u > w or z + v > d or pool is not None and balance[pool] <= 0:
                continue
            if any(height != z for height in heights[x : x + u]):
                continue
            current = balance.copy()
            if pool is not None:
                current[pool] -= 1
            shape = heights[:x] + (z + v,) * u + heights[x + u :]
            stack.append((shape, (*layout, (x, z, u, v, angle, part)), current))
    return None


class Panels:
    """One builder's per-copy stock, including earlier m.add and grid placements."""

    def __init__(self, model):
        self.model = model
        self.pools = {}
        self.left = {}
        self.cursor = 0
        try:
            with open("refs/inventory.csv") as stream:
                for row in DictReader(stream):
                    key = (row["part_id"], int(row["color"]))
                    pool = row.get("pool", key)
                    self.pools[key] = pool
                    self.left[pool] = int(row["quantity"])
        except FileNotFoundError:
            pass

    def _consume(self):
        if self.left:
            rows = self.model.groups["main.ldr"]
            for row in rows[self.cursor :]:
                fields = row.split()
                pool = self.pools.get((fields[-1].removesuffix(".dat"), int(fields[1])))
                if pool is not None:
                    self.left[pool] -= 1
            self.cursor = len(rows)

    def base(self, parts, stock, w, d, bottom, top):
        """Try both courses together before falling back to the ordinary offset courses."""
        if min(w, d) < 1 or max(w, d) > 64 or w * d > 1024 or int(w) != w or int(d) != d:
            return None
        self._consume()
        courses = []
        for color in (bottom, top):
            available = {
                (u, v): (angle, part)
                for (a, b), part in parts.items()
                if color in stock.get(str(part), ())
                for u, v, angle in ((a, b, 0), (b, a, 90))
            }
            patterns = list(_layers(frozenset(available), int(w), int(d)))
            courses.append((available, patterns))
        (a, lower), (b, upper) = courses
        pairs = [(lo, hi) for lo in lower for hi in upper]
        for lo, hi in sorted(pairs, key=lambda pair: len(pair[0]) + len(pair[1])):
            if not _connected(lo, hi):
                continue
            layout = [
                (i, color, x, z, u, v, *table[u, v])
                for i, (table, layer, color) in enumerate(((a, lo, bottom), (b, hi, top)))
                for x, z, u, v in layer
            ]
            used = Counter(self.pools.get((str(row[-1]), row[1])) for row in layout)
            if all(used[pool] <= n for pool, n in self.left.items()):
                return layout
        return None

    def arrange(self, choices, w, d, color):
        # Leave oversized canvases to the streaming grid filler.
        if w * d > 1024 or max(w, d) > 64:
            return None
        self._consume()
        options = sorted(set(choices))
        pools = {str(p): self.pools[str(p), color] for *_, p in options if (str(p), color) in self.pools}
        left = {pool: self.left[pool] for pool in sorted(set(pools.values()), key=str)}
        pieces = {
            (u, v): (angle, part) for _, u, v, angle, part in options if left.get(pools.get(str(part)), 1) > 0
        }
        sizes = frozenset(pieces)
        if _cuts(sizes, w, d):
            cut = list(_rectangles(sizes, w, d))
            if len(cut) > 1:
                previous = _greedy(sizes, w, d)
                if previous and len(previous) < len(cut):
                    cut = previous
            layout = [(x, z, u, v, *pieces[u, v]) for x, z, u, v in cut]
            used = Counter(pools.get(str(p)) for *_, p in layout)
            if all(used[pool] <= n for pool, n in left.items()):
                return layout
        if left:
            proposal = _constrained(w, d, options, left, pools)
            if proposal:
                return proposal
            # Split the 2,048 states between both sweep directions. Swap the grid axes
            # for the search only, keeping each physical part in its original orientation.
            transposed = sorted((area, v, u, angle, part) for area, u, v, angle, part in options)
            proposal = _constrained(d, w, transposed, left, pools)
            if proposal:
                return [(z, x, v, u, angle, part) for x, z, u, v, angle, part in proposal]
        raise ValueError(f"No panel layout found for {w} x {d} in color {color} within remaining quantities.")
