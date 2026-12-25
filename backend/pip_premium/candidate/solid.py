"""Constructive geometry in the isolated builder, before real joint validation."""

import json

if __package__:
    from ..grid import S, grid, wheel
    from ..kit import apply, mul, rx, ry
    from .laminate import laminate
    from .shapes import on_axle


class Solid:
    """Coordinates are front-left stud edges X/Z and bottom plate height H."""

    def __init__(self, model, phase=0):
        self.m = model
        self.phase = phase
        self.cells = {}
        self.covered = set()
        self.protected = set()
        self.features = []
        self.bevel = False
        self.flat = set()
        self.place = None
        self.joints = None

    def box(self, x, z, h, w, d, n, color):
        if any(type(v) is not int for v in (x, z, h, w, d, n)) or min(w, d, n) < 1 or w * d * n > 120000:
            raise ValueError(f"Use a positive integer volume at {(x, z, h)} with size {(w, d, n)}")
        if color is not None and type(color) is not int:
            raise ValueError("Use a color number or None to remove material.")
        for i in range(x, x + w):
            for j in range(z, z + d):
                for k in range(h, h + n):
                    key = (i, j, k)
                    if color is None:
                        self.cells.pop(key, None)
                        self.protected.add(key)
                    else:
                        self.cells[key] = color
                        self.protected.discard(key)
        if len(self.cells) + len(self.protected) > 240000 or len(self.cells) > 120000:
            raise ValueError("Use a smaller or hollow volume.")

    def oval(self, x, z, h, w, d, n, color, axis="h"):
        """A cylinder within a bounding box. The longest axis need not be vertical."""
        if axis not in ("x", "z", "h", "ball") or min(w, d, n) < 1 or w * d * n > 120000:
            raise ValueError("Use x, z, h or ball with positive dimensions.")
        for i in range(w):
            for j in range(d):
                a = 0 if axis == "x" else ((2 * i + 1) / w - 1) ** 2
                b = 0 if axis == "z" else ((2 * j + 1) / d - 1) ** 2
                if a + b > 1:
                    continue
                inset = 0 if axis == "h" else int((n * (1 - max(0, 1 - a - b) ** 0.5) + 1) / 2)
                if n > 2 * inset:
                    self.box(x + i, z + j, h + inset, 1, 1, n - 2 * inset, color)

    def runs(self, x, z, h, runs, color):
        """Each run can change width, side offset, elevation and thickness."""
        for depth, dx, width, dy, thickness in runs:
            self.box(x + dx, z, h + dy, width, depth, thickness, color)
            z += depth

    def part(self, pid, x, z, h, color, a=0):
        self.features.append(("part", (pid, x, z, h, color, a)))

    def arch(self, x, z, h, color, width=2):
        """Raised six-stud opening with a curved crown. Ends need support."""
        if width not in (1, 2):
            raise ValueError("Arch width must be 1 or 2.")
        for i in range(width):
            self.part(92950, x + i, z, h, color, 90)
        for dz in (0, 3):
            self.part(24309 if width == 2 else 50950, x, z + dz, h + 3, color, 180 if dz else 0)

    def canopy(self, x, z, h, width, depth, color, glass=40):
        """Two inclined glazed ends. Tie both corner studs into a curved roof."""
        if width not in (4, 6) or not width + 2 <= depth <= width + 14:
            raise ValueError("Canopy needs width 4 or 6 and depth width+2 to width+14.")
        run = width // 2
        gap = depth - width
        pid = 92583 if width == 6 else 3823
        self.part(pid, x, z, h, glass)
        self.part(pid, x, z + depth - run, h, glass, 180)
        for i in (x, x + width - 1):
            self.box(i, z + run, h, 1, gap, 6, glass)
            if gap >= 4:
                self.box(i, z + run + gap - 1, h, 1, 1, 6, color)
        self.box(x, z + run - 1, h + 6, width, gap + 2, 1, color)
        for i in range(x, x + width, 2):
            self.part(15068, i, z + run - 1, h + 7, color)
            self.part(15068, i, z + run + gap - 1, h + 7, color, 180)
        if gap > 2:
            self.box(x, z + run + 1, h + 7, width, gap - 2, 2, color)
            self.flat.update(
                (i, j) for i in range(x, x + width) for j in range(z + run + 1, z + run + gap - 1)
            )

    def axle(self, x, z, width, floor=0, rim=71, large=False):
        if width < 6:
            raise ValueError("A measured wheel pair needs at least six studs of total width.")
        self.features.append(("axle", (x, z, width, floor, rim, large)))

    def face(self, x, z, h, a, color, base=0, pid=98138):
        self.features.append(("face", (x, z, h, a, color, base, pid)))

    def gear(self, x, z, h, a, color=297, base=72):
        self.features.append(("gear", (x, z, h, a, color, base)))

    def trim(self, x, z, h, a, style, color, accent, base=0):
        self.features.append(("trim", (x, z, h, a, style, color, accent, base)))

    def drum(self, x, z, h, layers, a=None, base=0):
        """Coaxial round plates and bricks. Horizontal stacks seat on two real side studs."""
        self.features.append(("drum", (x, z, h, layers, a, base)))

    def horn(self, x, z, h, a, color=15, base=72):
        self.features.append(("horn", (x, z, h, a, color, base)))

    def _vacate(self, x, z, h, w, d, n):
        self.box(x, z, h, w, d, n, None)
        for i in range(x, x + w):
            for j in range(z, z + d):
                self.covered.add((i, j, h - 1))

    def _axle(self, x, z, width, floor, rim, large):
        # Clear the entire tyre envelope. Connect both pin bricks to one bearing course.
        bottom = floor + (3 if large else 2)
        self.box(x + 2, z - 1, bottom - 1, width - 4, 2, 1, 0)
        for side, col in ((-1, x + 2), (1, x + width - 3)):
            self._vacate(col, z - 1, bottom, 1, 2, 3)
            self._vacate(col - 2 if side < 0 else col + 1, z - 2, floor, 2, 4, 10 if large else 8)
            if not large:
                wheel(self.m, col, z, bottom, side, rim, 0)
                continue
            # 2458 mates with the back of 55981 at Z=-30. The tyre and
            # rim share a centre, 38 LDU above the floor.
            center = 20 * col + 10
            top = -8 * (bottom + 3)
            rotation = ry(-90 * side)
            self.m.add(2458, 0, center, top, 20 * z, rotation)
            for pid, c in ((55981, rim), (92402, 0)):
                self.m.add(pid, c, center + 30 * side, top + 10, 20 * z, mul(rotation, ry(180)))

    def _bearing(self, x, z, h, a, base):
        w, d = (1, 2) if a % 180 else (2, 1)
        dx, _, dz = (round(v) for v in apply(ry(a), (0, 0, -1)))
        self._vacate(x, z, h, w, d, 3)
        for i in range(x, x + w):
            for j in range(z, z + d):
                if (i, j, h - 1) not in self.cells and (i, j, h + 3) not in self.cells:
                    # Extend the existing wall by one stud to support an inset bearing.
                    support = self.cells.get((i - dx, j - dz, h - 1))
                    if support is not None:
                        self.box(i, j, h - 1, 1, 1, 1, support)
        _, (cx, cy, cz), _, _ = self.place(3700, x, z, h, base, a)
        return cx, cy + 10, cz, dx, dz

    def _drum(self, x, z, h, layers, a, base):
        if not layers or len(layers) > 96:
            raise ValueError("Give a short sequence of cylindrical layers")
        width = max(w for w, _, _ in layers)
        if a is not None:
            ux, _, uz = (round(v) for v in apply(ry(a), (1, 0, 0)))
            px, pz = x - min(ux, 0), z - min(uz, 0)
            first, stud = self._anchor(px, pz, h, a, base)
            self._anchor(px + ux, pz + uz, h, a, base)
            support = self.m.snap("4032a", base, first, stud=stud)
        advance = 0
        for w, n, color in layers:
            if w not in (2, 4) or type(n) is not int or not 1 <= n <= 120 or (w == 4 and n % 3):
                raise ValueError("Use diameter 2 or 4. 4-wide sections must be a multiple of 3 plates.")
            while n:
                step = 3 if n >= 3 else 1
                pid = 87081 if w == 4 else 3941 if step == 3 else "4032a"
                if a is None:
                    shift = (width - w) // 2
                    self._part(pid, x + shift, z + shift, h + advance, color, 0)
                else:
                    self._layer(support, pid, color, 0, -8 * (advance + step), 0)
                advance += step
                n -= step

    def _horn(self, x, z, h, a, color, base):
        cx, cy, cz, dx, dz = self._bearing(x, z, h, a, base)
        frame = ry(a + 180)
        start = (cx + dx * 10, cy, cz + dz * 10)
        self.m.add(40378, color, *start, frame)
        end = [v + t for v, t in zip(start, apply(frame, (0, -36, 120)))]
        self.m.add(40379, color, *end, mul(frame, rx(45)))

    def _gear(self, x, z, h, a, color, base):
        """24-tooth keyed wheel, through axle, Technic support and rear collar."""
        w, d = (1, 2) if a % 180 else (2, 1)
        cx, cy, cz, dx, dz = self._bearing(x, z, h, a, base)
        self._vacate(x - dx, z - dz, h, w, d, 3)
        self._vacate(x + dx - (w - 1), z + dz - (d - 1), h - 3, w * 2 - abs(dx), d * 2 - abs(dz), 9)
        shaft = self.m.add(4519, 71, cx, cy, cz, ry(a - 90))
        on_axle(self.m, shaft, 3648, color, -20)
        self.m.add(3713, 72, cx - dx * 20, cy, cz - dz * 20, ry(a))

    def _part(self, pid, x, z, h, color, a):
        w, d, r, *_ = S[str(pid)]
        if a % 180:
            w, d = d, w
        rise = {"11477": 2, "15068": 2, "93273": 2, "54200": 2, "85984": 2, "98138": 1}
        height = rise.get(str(pid), max(1, round(r)))
        # Raised rear sockets on molded slopes leave a one-plate step.
        # Match an exposed painted course immediately underneath when the
        # entire footprint would otherwise float in open space.
        if str(pid) in ("11477", "15068", "24309", "50950", "61678", "54200", "85984", "98138", "2412b"):
            cells = [(i, j) for i in range(x, x + w) for j in range(z, z + d)]
            if not any((i, j, h - 1) in self.cells for i, j in cells) and all(
                (i, j, h - 2) in self.cells and (i, j, h - 2) not in self.covered for i, j in cells
            ):
                h -= 1
        self._vacate(x, z, h, w, d, height)
        if self.phase != 1 and str(pid) in ("15068", "24309", "11477", "50950"):
            # The sockets under the high edge sit one plate above the
            # leading row. Support that lip and close the exposed slot.
            for i in range(x, x + w):
                for j in range(z, z + d):
                    if (j == z + d - 1, i == x + w - 1, j == z, i == x)[a % 360 // 90]:
                        self.box(i, j, h, 1, 1, 1, color)
                        self.covered.add((i, j, h))
        self.place(pid, x, z, h, color, a)

    def _surface(self, x, z, h, a, base):
        # A curved wall may recede by one stud. Only move the ornament
        # onto the exposed edge if its intended column has no vertical seat.
        def supported(i, j):
            return (i, j, h - 1) in self.cells or (i, j, h + 3) in self.cells

        dx, _, dz = (round(v) for v in apply(ry(a), (0, 0, -1)))
        for offset in (0, 1, -1, 2, -2):
            i, j = x + offset * dx, z + offset * dz
            if not supported(i, j):
                continue
            if all((i + dx, j + dz, k) not in self.cells for k in range(h, h + 3)):
                x, z = i, j
                break
        return self._anchor(x, z, h, a, base)

    def _anchor(self, x, z, h, a, base):
        self._vacate(x, z, h, 1, 1, 3)
        anchor = self.place(87087, x, z, h, base, a)
        if self.joints is None:
            with open("refs/joints.json") as stream:
                self.joints = json.load(stream)
        studs = self.joints[anchor[0]]["stud"]
        index = next(i for i, site in enumerate(studs) if site[-3:] == [0, 0, -1])
        return anchor, index

    def _face(self, x, z, h, a, color, base, pid):
        anchor, index = self._surface(x, z, h, a, base)
        self.m.snap(pid, color, anchor, stud=index)

    def _trim(self, x, z, h, a, style, color, accent, base):
        if style in ("lens", "dial", "pipe", "rivet"):
            anchor, index = self._surface(x, z, h, a, base)
            stacks = {
                "lens": [(4740, color), (4073, accent), (98138, base)],
                "dial": [(3960, color), (4740, accent), (98138, base)],
                "pipe": [("3062b", color), (4073, accent), (98138, base)],
                "rivet": [(4073, color), (98138, accent)],
            }
            for pid, tone in stacks[style]:
                anchor = self.m.snap(pid, tone, anchor, stud=index)
                index = 0
            return
        if style not in ("vent", "shell", "fin"):
            raise ValueError("Unknown trim style")
        # Across the local horizontal axis. Top of the trim is local +Z.
        ux, _, uz = (round(v) for v in apply(ry(a), (1, 0, 0)))
        px, pz = x - min(ux, 0), z - min(uz, 0)
        left, stud = self._anchor(px, pz, h, a, base)
        self._anchor(px + ux, pz + uz, h, a, base)
        center = self.m.snap(3022, base, left, stud=stud)
        if style == "vent":
            for row in (-10, 10):
                self._layer(center, "2412b", color if row == 10 else accent, 0, -8, row)
        elif style == "shell":
            self._layer(center, "15068", color, 0, 0, 0)
        else:
            for col in (-10, 10):
                self._layer(center, "50950", color if col < 0 else accent, col, -24, 10)

    def _layer(self, center, pid, color, x, y, z):
        _, origin, frame, _ = center
        pos = [v + t for v, t in zip(origin, apply(frame, (x, y, z)))]
        self.m.add(pid, color, *pos, frame)

    def finish(self, smooth=True):
        self.place = grid(self.m)[3]
        for kind, params in self.features:
            if kind == "axle":
                self._axle(*params)
            elif kind == "drum":
                self._drum(*params)
            elif kind == "horn":
                self._horn(*params)
            elif kind == "trim":
                self._trim(*params)
            elif kind == "gear":
                self._gear(*params)
            elif kind == "face":
                self._face(*params)
            else:
                self._part(*params)
        if self.bevel:
            rounded_edges(self)
        laminate(self.m, self.cells, self.covered, smooth, self.phase, self.protected)


def rounded_edges(body):
    """Replace exposed same-color stair steps with stocked curves.

    Only the weather side of the highest layer in a column can change.
    The shoulder retains the original height. Keep every support below
    the curve and exclude any surface needed by an explicit decoration.
    """
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    tops = {}
    for x, z, h in body.cells:
        if (x, z) not in tops or tops[x, z] < h:
            tops[x, z] = h
    options = []
    for (x, z), top in sorted(tops.items()):
        if (x, z) in body.flat:
            continue
        color = body.cells[x, z, top]
        for yaw, dx, dz in ((0, 0, 1), (180, 0, -1), (90, 1, 0), (270, -1, 0)):
            outside = tops.get((x - dx, z - dz), top - 4)
            if outside >= top:
                continue
            for pid, width, n in ((24309, 2, 3), (50950, 1, 3), (15068, 2, 2), (11477, 1, 2)):
                if color not in stock.get(str(pid), ()):
                    continue
                peak = tops.get((x + (n - 1) * dx, z + (n - 1) * dz))
                if peak is None or not top <= peak <= top + n - 1 or peak - n + 1 <= outside:
                    continue
                low = peak - n + 1
                cols = [
                    (x + k * dx + j * abs(dz), z + k * dz + j * abs(dx))
                    for k in range(n)
                    for j in range(width)
                ]
                heights = [tops.get(pt, low - 1) for pt in cols]
                if min(heights) < low or max(heights) > peak or min(heights[-width:]) < peak:
                    continue
                if any(a > b for a, b in zip(heights, heights[width:])):
                    continue
                if any(tops.get((i - dx, j - dz), low - 1) >= low for i, j in cols[:width]):
                    continue
                if any(
                    (i, j) in body.flat
                    or (i, j, low - 1) not in body.cells
                    or (i, j, tops[i, j]) in body.covered
                    or any(body.cells.get((i, j, h)) != color for h in range(low, tops[i, j] + 1))
                    for i, j in cols
                ):
                    continue
                # Preserve narrow ridges and prefer actual steps over flat parapets.
                if peak == top and tops.get((x + n * dx, z + n * dz), top - 1) < top:
                    continue
                score = (peak - top, n * width, n)
                options.append((score, cols, pid, low, color, yaw))
    used = set()
    for _, cols, pid, low, color, yaw in sorted(options, key=lambda t: t[0], reverse=True):
        if not used.isdisjoint(cols):
            continue
        x, z = map(min, zip(*cols))
        body._part(pid, x, z, low, color, yaw)
        used.update(cols)
        if len(used) > 1200:
            break
