"""Constructive geometry in the isolated builder, before real joint validation."""

import json

if __package__:
    from ..grid import P, S, grid, wheel
    from ..kit import I, apply, mul, rx, ry, rz
    from .corners import pitched_steps, ribbed_sections, round_tops, round_walls, shape_surfaces
    from .forms import loft
    from .laminate import brace_edges, laminate
    from .linkage import (
        bearing,
        clip_bar,
        column,
        control,
        coupling_rods,
        fairing,
        jointed,
        links,
        seat,
        wall_seat,
    )
    from .panels import corner_sockets, inlaid_band, mount_panel, plaque, shell, wall_anchors, window_seat
    from .rings import ring, tapered_end, tip
    from .shapes import on_axle, pair
    from .skin import complete_curves, relief, skin
    from .spokes import spokes, try_disc
else:
    from kit import rz


PRINTS = {"clock": "14769p0f", "eye": "14769p01", "lid": "14769p0d"}


class Solid:
    """Coordinates are front-left stud edges X/Z and bottom plate height H."""

    def __init__(self, model, phase=0):
        self.m = model
        self.phase = phase
        self.profile = None
        self.owner = None
        self.packed = False
        self.body_heights = {}
        self.flush_glazing = False
        self.low_arch = False
        self.inset_bands = False
        self.slim_spokes = False
        self.slim_rods = False
        self.lined_arch = False
        self.graduated_links = False
        self.splayed = False
        self.irises = False
        self.cells = {}
        self.covered = set()
        self.protected = set()
        self.seats = {}
        self.anchor_tops = set()
        self.round_tops = set()
        self.features = []
        self.plaques = {}
        self.components = {}
        self.discs = set()
        self.panes = {}
        self.ribbed = None
        self.piston_cap = 0
        self.courses = set()
        self.bevel = False
        self.rounded = False
        self.round_walls = False
        self.continuous_curves = False
        self.recesses = set()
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
        if axis == "h" and w == d == 4 and n == 1 and color is not None:
            self.round_tops.add((x, z, h))
        if self.ribbed and axis == "h" and w == d == 4 and n == 3 and color is not None:
            self.courses.add((x, z, h))
        if self.profile == "flat windows" and axis in ("x", "z") and color is not None:
            span, depth = (w, d) if axis == "z" else (d, w)
            if depth <= 3 and span in (4, 6) and abs(2 * n - 5 * span) <= 2:
                inset = (span - 4) // 2
                key = x + inset * (axis == "z"), z + inset * (axis == "x"), h + (n - 10) // 2, depth, axis
                self.panes.setdefault(key, {})[span] = color
        if self.profile == "spoked discs" and axis in ("x", "z") and color is not None:
            span, depth = (w, d) if axis == "z" else (d, w)
            if depth == 2 and span in (8, 9) and 20 <= n <= 24:
                self.discs.add((x, z, h, span, n, color, axis))
        if color is None and axis == "h" and w == d and w in (2, 4, 6) and 4 <= n <= 25 and n % 3 == 1:
            self.recesses.add((x - 1, z - 1, h - 1, w + 2, n // 3))
        for i in range(w):
            for j in range(d):
                a = 0 if axis == "x" else ((2 * i + 1) / w - 1) ** 2
                b = 0 if axis == "z" else ((2 * j + 1) / d - 1) ** 2
                if a + b > 1:
                    continue
                inset = 0 if axis == "h" else int((n * (1 - max(0, 1 - a - b) ** 0.5) + 1) / 2)
                if n > 2 * inset:
                    self.box(x + i, z + j, h + inset, 1, 1, n - 2 * inset, color)

    def loft(self, stations, color, axis="h", wall=0):
        loft(self, stations, color, axis, wall)

    def runs(self, x, z, h, runs, color):
        """Each run can change width, side offset, elevation and thickness."""
        for depth, dx, width, dy, thickness in runs:
            self.box(x + dx, z, h + dy, width, depth, thickness, color)
            z += depth

    def skin(self, x, z, h, colors, points, axis="z", base=None, under=False):
        self.features.append(("skin", (x, z, h, colors, points, axis, base, under)))

    def relief(self, x, z, h, a, colors, points, base, axis="x"):
        self.features.append(("relief", (x, z, h, a, colors, points, base, axis)))

    def part(self, pid, x, z, h, color, a=0):
        self.features.append(("part", (pid, x, z, h, color, a)))

    def pair(self, key, x, z, h, a=0, colors=None):
        self.features.append(("pair", (key, x, z, h, a, colors)))

    def claw(self, x, z, h, a, color, tip):
        """A downturned tooth under the low end of a curved three-stud grip."""
        if a not in (0, 90, 180, 270):
            raise ValueError("Orient the claw with a quarter turn.")
        dx, _, dz = (round(t) for t in apply(ry(a), (0, 0, 2)))
        left, front = x + min(0, dx), z + min(0, dz)
        self.box(left, front, h, abs(dx) + 1, abs(dz) + 1, 1, color)
        self.part(15070, x, z, h, tip, a)
        self.part(50950, left, front, h + 1, color, a)

    def sprig(self, x, z, h, a, stem, leaves, shoot=None, bloom=None):
        """Use the measured origin of the stem and the distal stud on the leaf."""
        if a not in (0, 90, 180, 270):
            raise ValueError("Orient the sprig with a quarter turn.")
        self.part("3062b", x, z, h, stem)
        self.part(2423, x, z, h + 3, leaves, a)
        if shoot is not None:
            self.part(6255, x, z, h + 4, shoot, a)
        if bloom is not None:
            if not isinstance(bloom, (tuple, list)) or len(bloom) != 2:
                raise ValueError("Give the two bloom colors as (petals, center).")
            dx, _, dz = (round(t) for t in apply(ry(a), (0, 0, -3)))
            self.part(4728, x + dx, z + dz, h + 4, bloom[0])
            self.part(98138, x + dx, z + dz, h + 7, bloom[1])

    def arch(self, x, z, h, color, width=2):
        """Raised six-stud opening with a curved crown. Ends need support."""
        if width not in (1, 2):
            raise ValueError("Arch width must be 1 or 2.")
        for i in range(width):
            self.part(92950, x + i, z, h, color, 90)
        for dz in (0, 3):
            self.part(24309 if width == 2 else 50950, x, z + dz, h + 3, color, 180 if dz else 0)

    def barrel(self, x, z, h, width, length, color, bands=(), pads=(), axis="z", cap=None, rail=None):
        """Round horizontal shell on a two-stud keel. Rings sit across the grain.

        Each pair of longitudinal stations has two opposed inverted slopes.
        Preserve one continuous tie course under the widest part of each ring.
        """
        if (
            axis not in ("x", "z")
            or width not in (6, 8)
            or type(length) is not int
            or not 2 <= length <= 96
            or length % 2
        ):
            raise ValueError("Use width 6 or 8 and even length 2..96 along x or z.")
        wraps = dict(bands)
        seats = set(pads)
        if any(type(k) is not int or k % 2 or not 0 <= k < length for k in [*wraps, *seats]):
            raise ValueError("Each ring or pad needs an even offset inside the shell.")

        def block(i, j, y, w, d, n, c):
            if axis == "z":
                self.box(x + i, z + j, h + y, w, d, n, c)
            else:
                self.box(x + j, z + i, h + y, d, w, n, c)

        def slope(pid, i, j, y, c, a):
            if axis == "z":
                self.part(pid, x + i, z + j, h + y, c, a)
            else:
                self.part(pid, x + j, z + i, h + y, c, a - 90)

        mid = width // 2
        waist = 8 if width == 8 else 5
        block(mid - 1, 0, 0, 2, length, 1, color)
        block(mid - 3, 0, 4, 6, length, 1, color)
        for j in range(0, length, 2):
            c = wraps.get(j, color)
            for i, a in ((mid - 3, 90), (mid, 270)):
                slope("3747b", i, j, 1, c, a)
            if width == 8:
                for i, a in ((0, 90), (6, 270)):
                    for k in (j, j + 1):
                        slope("3665a", i, k, 5, c, a)
                block(2, j, 5, 4, 2, 3, c)
            block(0, j, waist, width, 2, 5, c)
            block(1, j, waist + 5, width - 2, 2, 2, c)
            for i, a in ((0, 90), (width - 1, 270)):
                for k in (j, j + 1):
                    slope(54200, i, k, waist + 5, c, a)
            crown = waist + 7
            if j not in seats:
                for i, a in ((1, 90), (mid, 270)):
                    slope(24309 if width == 8 else 15068, i, j, crown, c, a)
                continue
            block(mid - 1, j, crown, 2, 2, 3 if width == 8 else 2, c)
            for i, a in ((1, 90), (mid + 1, 270)):
                if width == 8:
                    block(i, j, crown, 2, 2, 1, c)
                    slope(15068, i, j, crown + 1, c, a)
                else:
                    for k in (j, j + 1):
                        slope(54200, i, k, crown, c, a)

        if rail is None and self.profile == "side rails" and length >= 8:
            rail = next((shade for shade in wraps.values() if shade != color), None)
        if rail is not None:
            if length < 8:
                raise ValueError("Side rails need an even shell length of at least eight studs.")
            rise = h + waist + 4
            # Sit just below the curved shoulder. Keep two studs free
            # at each end for the cap and adjacent fittings.
            for side in (0, 1):
                edge = side * (width - 1)
                if axis == "z":
                    self.rail(x + edge, z + 2, rise, 90 + 180 * side, length - 4, rail, color)
                else:
                    self.rail(x + 2, z + edge, rise, 180 * side, length - 4, rail, color)
        if cap is not None:
            face, accent = cap
            u, v = (x + mid - 1, z) if axis == "z" else (x, z + mid - 1)
            self.features.append(
                ("cap", (u, v, h + width - 2, 0 if axis == "z" else 90, width, color, accent, face))
            )

    def spokes(self, x, z, h, a, rim, center, base=0):
        """Static open disc on a side wall. Two anchors support one child assembly."""
        if a not in (0, 90, 180, 270):
            raise ValueError("Use a quarter turn for a spoked disc.")
        self.features.append(("spokes", (x, z, h, a, rim, center, base)))

    def optic(self, x, z, h, a, diameter, rim, glass, base=0, mark=None, pupil=None, glint=None):
        """Smooth concentric lens on a two-stud wall seat."""
        if diameter not in (2, 3, 4) or a not in (0, 90, 180, 270):
            raise ValueError("Use a 2, 3 or 4 stud optic with a quarter turn.")
        if mark is not None and (diameter == 3 or glass != 15 or mark not in PRINTS):
            raise ValueError(
                "Printed optics require diameter 2 or 4, white (15) face and an available pattern."
            )
        if pupil is not None and (diameter != 4 or mark is not None or type(pupil) is not int):
            raise ValueError("Use a pupil color with an unprinted diameter 4 optic.")
        if glint is not None and (pupil is None or type(glint) is not int):
            raise ValueError("A highlight color requires a pupil.")
        if self.irises and diameter == 4 and mark is None and pupil is None and base != glass:
            pupil = base
        self.features.append(("optic", (x, z, h, a, diameter, rim, glass, base, mark, pupil, glint)))

    def medallion(self, x, z, h, a, width, color, accent, base=0):
        """A two-anchor dish with concentric molding on a centered jumper."""
        if width not in (6, 8) or a not in (0, 90, 180, 270):
            raise ValueError("Choose a 6 or 8 wide disc, facing 0, 90, 180 or 270.")
        self.features.append(("medallion", (x, z, h, a, width, color, accent, base)))

    def screen(self, x, z, h, width, glass=40):
        """Freestanding screen with the full leading row and two side returns."""
        if width not in (4, 6):
            raise ValueError("Use a four or six wide screen.")
        self.part(92583 if width == 6 else 3823, x, z, h, glass)

    def skylight(self, x, z, h, color, glass=40, closed=False):
        """Two opposing panes. The four outer stud pairs can carry rails or a flush cover."""
        self.part(65632, x, z, h, glass)
        self.part(65632, x, z + 6, h, glass, 180)
        if closed:
            for row in range(4, 8):
                self.part(6636, x, z + row, h + 4, color)
        else:
            for side in (x, x + 5):
                self.part(2431, side, z + 4, h + 4, color, 90)

    def visor(self, x, z, h, width, color, glass=40, trim=None, panorama=False):
        """Swept glass with the lip, crown and rear slopes on distinct seats."""
        if self.profile == "skylight" and width == 6:
            return self.skylight(x, z, h, color, glass)
        if width == 6 and panorama and (self.profile == "raked glazing" or self.flush_glazing):
            return self.skylight(x, z, h, color if trim is None else trim, glass, closed=True)
        if self.profile == "raked glazing" or self.flush_glazing:
            return self.roof(x, z, h, width, color, glass, color if trim is None else trim)
        if width not in (4, 6):
            raise ValueError("Curved glazing must be four or six studs wide.")
        self.part(65633 if width == 6 else 18973, x, z, h, glass)
        if panorama:
            self.part(65633 if width == 6 else 18973, x, z + 6, h, glass, 180)
            # Bridge both pairs of raised bosses with one real tile.
            self.part(87079, x + width // 2 - 2, z + 5, h + 4, color if trim is None else trim)
            return
        self.box(x, z + 6, h, width, 3, 4, color)
        self.box(x, z + 9, h, width, 3, 1, color)
        for i in range(width):
            edge = trim if trim is not None and i in (0, width - 1) else color
            self.features.append(("crown", (x + i, z + 5, h + 4, edge, color)))
            self.part(50950, x + i, z + 9, h + 1, color, 180)

    def _crown(self, x, z, h, edge, color):
        # The ends of 93273 are at the seat. Its two middle sockets are
        # one plate higher. Restore the shoulder after clearing the arch.
        self._vacate(x, z, h, 1, 4, 2)
        self.box(x, z + 1, h, 1, 2, 1, color)
        self.covered.update(((x, z + 1, h), (x, z + 2, h)))
        self.place(93273, x, z, h, edge)

    def roof(self, x, z, h, width, color, glass=40, edge=None, flush=False):
        """Continuous glazed enclosure with an open front interior and a supported rear taper."""
        if width not in (4, 6):
            raise ValueError("Use width 4 or 6 for the swept roof.")
        if self.profile == "skylight" and width == 6:
            return self.skylight(x, z, h, color, glass)
        if width == 6 and self.flush_glazing:
            return self.skylight(x, z, h, color, glass, closed=True)
        flush = flush or self.flush_glazing
        if flush:
            # The taller lip is level with the top of a tile. 65632 has
            # two pairs of raised outer studs, 18972 has one pair.
            offset = width // 2 + 1
            self.part(65632 if width == 6 else 18972, x, z, h, glass)
            pier = offset + 2
            if width == 4:
                self.part(87079, x, z + offset, h + 4, color)
            for row in range(pier if width == 4 else offset, 8):
                self.part(2431 if width == 4 else 6636, x, z + row, h + 4, color)
        else:
            pier = 6
            self.part(65633 if width == 6 else 18973, x, z, h, glass)
            if width == 6:
                for i in (x, x + width - 1):
                    self.part("3070b", i, z + 6, h + 4, color)
            self.part(87079, x + width // 2 - 2, z + 5, h + 4, color)
            self.part(2431 if width == 4 else 6636, x, z + 7, h + 4, color)
        for i in (x, x + width - 1):
            self.box(i, z + pier, h, 1, 8 - pier, 3, glass)
        self.box(x, z + pier, h + 3, width, 8 - pier, 1, color)
        rise = 2 if flush else 1
        # Merge the stair-stepped supports into the outer columns. A dark
        # backing stays behind the glazing. Honor explicit trim, including 0.
        for i in range(width):
            outer = i in (0, width - 1)
            backing = edge if edge is not None else (color if outer else 0)
            self.box(x + i, z + 8, h, 1, 4, rise, backing)
            self.features.append(("rake", (x + i, z + 8, h + rise, color if outer else glass, backing)))

    def _rake(self, x, z, h, color, edge):
        # The underside drops by one plate on each of the first two rows.
        self._vacate(x, z, h, 1, 4, 3)
        for j, height in enumerate((2, 1)):
            self.box(x, z + j, h, 1, 1, height, edge)
            self.covered.add((x, z + j, h + height - 1))
        self.place(61678, x, z, h, color, 180)

    def canopy(self, x, z, h, width, depth, color, glass=40):
        """Two inclined glazed ends. Tie both corner studs into a curved roof."""
        if width not in (4, 6) or not width + 2 <= depth <= width + 14:
            raise ValueError("Canopy needs width 4 or 6 and depth width+2 to width+14.")
        if self.profile == "open screen":
            return self.screen(x, z, h, width, glass)
        run = width // 2
        gap = depth - width
        pid = 92583 if width == 6 else 3823
        self.screen(x, z, h, width, glass)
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

    def track(self, x, z, width, length, rail=71, ties=70):
        """A display support with level running surfaces. Never count a tyre as a joint."""
        if not 6 <= width <= 32 or not 6 <= length <= 128:
            raise ValueError("Track width must be 6-32, length 6-128.")
        self.box(x - 1, z, 0, width + 2, length, 1, 72)
        for j in range(z, z + length, 2):
            self.box(x - 1, j, 1, width + 2, 1, 1, ties)
        inset = 3 if width >= 8 else 2
        self.box(x + inset, z + 2, 1, width - 2 * inset, length - 4, 4, 0)
        for i in (x, x + width - 2):
            self.box(i, z, 2, 2, length, 1, 72)
            self.features.append(("rail", (i, z, length, rail)))

    def drivers(self, x, z, floor, count=3, pitch=6, color=4, link=71, drive=False):
        """Cross axles, flanged wheels and a pinned beam on each side."""
        if (count, pitch) not in ((2, 6), (3, 5), (3, 6), (3, 7)):
            raise ValueError("Use two drivers at pitch 6, or three at pitch 5, 6 or 7.")
        if self.profile == "second linkage":
            drive = True
        self.features.append(("drivers", (x, z, floor, count, pitch, color, link, drive)))

    def _drivers(self, x, z, floor, count, pitch, color, link, drive):
        bottom = floor + 4
        cx, cy = 20 * x + 80, -8 * (bottom + 3) + 10
        span = (count - 1) * pitch
        frame = (0, 1, 0, -1, 0, 0, 0, 0, 1)
        # The eccentric pin normally sits above the axle. A quarter turn
        # brings it forward, exactly level with a fixed crosshead bore.
        height = cy if drive else cy - 20
        front = z - 1 if drive else z
        for i in range(count):
            j = z + pitch * i
            self._vacate(x + 1, j - 1, bottom, 6, 2, 3)
            for col in (x + 1, x + 6):
                self.place(3700, col, j - 1, bottom, 0, 90)
            self.m.add(3707, 0, cx, cy, 20 * j)
            for side in (-1, 1):
                angle = ry(-90 * side)
                if drive:
                    angle = mul(angle, rz(-90 * side))
                self.m.add("85489a", color, cx + 70 * side, cy, 20 * j, angle)
                if self.slim_rods:
                    continue
                hole = 20 * (front + pitch * i)
                if drive and i == 0:
                    self.m.add(32556, 0, cx + 90 * side, height, hole, ry(180 if side < 0 else 0))
                else:
                    self.m.add(3673, 0, cx + 80 * side, height, hole)
        for side in (-1, 1):
            self._vacate(x - 1 if side < 0 else x + 7, z - 3, floor, 2, span + 6, 12)
            if self.slim_rods:
                stations = [front + i * pitch for i in range(count)]
                if drive:
                    stations.insert(0, front - 6)
                coupling_rods(self.m, cx + 80 * side, height, side, stations, link)
                continue
            pid = {6: 32524, 10: 32525, 12: 41239, 14: 32278}[span]
            self.m.add(pid, link, cx + 90 * side, height, 20 * front + 10 * span, frame)
        if drive:
            self._crosshead(x, front - 6, bottom, cx, cy, frame, link)

    def _crosshead(self, x, j, bottom, cx, cy, frame, link):
        """Static demonstration of a second pinned linkage. No claim of moving stroke."""
        # A clipped rod shares the wheels' outer mounting plane. The
        # second beam sits one stud farther out, beyond the first beam.
        left, width = (x, 8) if self.slim_rods else (x - 1, 10)
        self.box(left, j - 1, bottom - 3, width, 2, 3, 0)
        self.box(left - 1, j - 3, bottom - 3, width + 2, 2, 3, 0)
        self.box(left, j - 2, bottom, width, 1, 3, 0)
        self.box(left, j - 2, bottom + 3, width, 3, 1, 0)
        for side in (-1, 1):
            col = left if side < 0 else left + width - 1
            self._vacate(col, j - 1, bottom, 1, 2, 3)
            self.place(3700, col, j - 1, bottom, 0, 90)
            if not self.slim_rods:
                self.m.add(3673, 0, cx + 100 * side, cy, 20 * j)
                self.m.add(32524, link, cx + 110 * side, cy, 20 * (j + 3), frame)
            # A double-sided brick ties the cylinder to a round piston
            # aligned with the beam bore. Leave 2 LDU at the beam nose.
            outside = col + side
            self._vacate(outside, j - 3, bottom, 1, 1, 3)
            mount = self.place("47905", outside, j - 3, bottom, 0)
            self._anchor(col, j - 3, bottom, 0, 0)
            studs = self.joints[mount[0]]["stud"]
            front, back = [
                next(k for k, site in enumerate(studs) if site[-3:] == [0, 0, dz]) for dz in (-1, 1)
            ]
            self.m.snap("3062b", link, mount, stud=back)
            casing, depth = ("4032a", 8) if self.slim_rods else ("3941", 24)
            seats = self.joints[casing + ".dat"]["socket"]
            socket = next(k for k, site in enumerate(seats) if site[:3] == [10 * side, depth, -10])
            housing = self.m.snap(casing, 0, mount, stud=front, socket=socket)
            self._layer(housing, "4032a", link, 0, -8, 0)
            if self.slim_rods:
                self._layer(housing, "18674", 0, 0, -16, 0)
                self._layer(housing, "98138", link, 0, -24, 0)

    def _rail(self, x, z, length, color):
        # Stagger seams away from the point of contact. A gap at the
        # exact lowest tread point is not a manufactured bearing.
        with open("refs/stock.json") as stream:
            stock = json.load(stream)
        centers = {args[1] for kind, args in self.features if kind == "axle"}
        for kind, args in self.features:
            if kind == "drivers":
                centers.update(args[1] + i * args[4] for i in range(args[3]))
        finish = z + length
        runs = {finish: []}
        for j in range(finish - 1, z - 1, -1):
            if j in centers:
                continue
            for pid, n in (("87079", 4), ("3068b", 2), ("3069b", 1)):
                if color in stock.get(pid, ()) and j + n in runs:
                    runs[j] = [(pid, j, n), *runs[j + n]]
                    break
        if z not in runs or finish in centers:
            raise ValueError("No tile course clear of the axles. Adjust track length, spacing or color.")
        self._vacate(x, z, 3, 2, length, 1)
        for pid, j, n in runs[z]:
            self.m.add(pid, color, 20 * (x + 1), -32, 20 * j + 10 * n, ry(90 if n == 4 else 0))

    def axle(
        self, x, z, width, floor=0, rim=71, large=False, guard=None, flush=False, curved=False, fairing=None
    ):
        if width < 6:
            raise ValueError("A measured wheel pair needs at least six studs of total width.")
        if guard is not None and large:
            raise ValueError("The molded mudguard fits the small tyres only.")
        if fairing is not None and (not large or curved):
            raise ValueError("Use fairing with large=True and flush for the choice of crown.")
        if (guard is not None or fairing is not None) and self.profile == "alternate arches":
            flush = not flush
        self.features.append(
            ("axle", (x, z, width, floor, rim, large, guard, flush, curved or self.low_arch, fairing))
        )

    def face(self, x, z, h, a, color, base=0, pid=98138):
        self.features.append(("face", (x, z, h, a, color, base, pid)))

    def rotors(self, x, z, h, a, count, pitch, color, link=71, base=0):
        """A row of four-stud drums with rigid connecting bars for a static display."""
        if not 1 <= count <= 12 or pitch not in (4, 6, 8):
            raise ValueError("Use 1-12 rotors with pitch 4, 6 or 8.")
        self.features.append(("rotors", (x, z, h, a, count, pitch, color, link, base)))

    def vane(self, x, z, h, a, length, hand, color, accent, base=0):
        """Handed downward taper. Local left and right are real wedge elements."""
        if length not in (3, 6) or hand not in (-1, 1):
            raise ValueError("Vane length 3 or 6 and hand -1 or 1 required.")
        self.features.append(("vane", (x, z, h, a, length, hand, color, accent, base)))

    def sweep(self, x, z, h, a, run, length, color, accent, base=0, hand=1):
        """A rigid diagonal, held by two spaced studs on an outside wall."""
        if a not in (0, 90, 180, 270) or hand not in (-1, 1):
            raise ValueError("Use a quarter turn and a real left or right wedge.")
        if abs(run) not in (3, 8) or length not in (6, 8, 10, 12) or (abs(run) == 8 and length != 12):
            raise ValueError("Use a signed run of 3 with length 6/8/10/12, or 8 with length 12.")
        self.features.append(("sweep", (x, z, h, a, run, length, color, accent, base, hand)))

    def rod(self, x, z, h, a, length, color, base=0, drop=1):
        if drop is None:
            raise ValueError("Give the drop in plates for a vertical bar.")
        self.features.append(("clip_bar", (x, z, h, a, length, color, base, drop)))

    def rail(self, x, z, h, a, length, color, base=0):
        self.features.append(("clip_bar", (x, z, h, a, length, color, base, None)))

    def jointed(self, x, z, h, a, angles, color, accent, pin=71):
        self.features.append(("jointed", (x, z, h, a, angles, color, accent, pin)))

    def links(self, x, z, h, a, angles, color, accent, pin=71, taper=None):
        if self.profile == "tapered links" and taper is None and len(angles) >= 4:
            taper = color
        self.features.append(("links", (x, z, h, a, angles, color, accent, pin, taper)))

    def fan(self, x, z, h, a, lengths, hand, color, accent, base=0, rise=1, spread=False):
        """Build an ascending stepped spar with a row of rigid, swept panels.

        The columns carrying the lower studs also carry the next panel's
        upper studs. Count from the root so left and right use the same list.
        """
        if a not in (0, 90, 180, 270) or hand not in (-1, 1) or rise not in (0, 1, 2):
            raise ValueError("Fan needs a quarter turn, hand -1 or 1 and rise 0, 1 or 2.")
        if not 2 <= len(lengths) <= 10 or any(size not in (6, 8, 10, 12) for size in lengths):
            raise ValueError("Use 2-10 panels, each of length 6, 8, 10 or 12.")
        sideways = a % 180 != 0
        if type(spread) is not bool or (spread and len(lengths) < 3):
            raise ValueError("A spread fan needs at least three lengths.")
        if self.profile == "splayed tips" or self.splayed:
            spread = len(lengths) >= 3
        if spread:
            rise = 3
        elif self.profile == "fan elevation":
            rise = 2 if rise < 2 else 1
        span = 3 * len(lengths)
        last = span - 3 if spread else span
        for i in range(span + 1):
            bay = min(i // 3, last // 3 - 1)
            level = h + rise * bay
            offset = i if hand == 1 else span - i
            u, v = (x, z + offset) if sideways else (x + offset, z)
            # Leave the bottom of the end bay open up to the lowest support.
            cut = 6 if i > last else 0
            self.box(u, v, level + cut, 3 if sideways else 1, 1 if sideways else 3, 17 - cut, base)
            self.part("50950", u, v, level + 17, accent if i % 3 == 0 else color, a)
            u += 2 * (a == 270)
            v += 2 * (a == 180)
            if i % 3 == 0 and i < last:
                args = (u, v, level + 13, a, hand * 3, lengths[bay], color, accent, base, hand)
                self.features.append(("sweep", (*args, "primary" if spread else None)))
            elif spread and i in (last, last + 2):
                # The terminal pair fits in the same span and twelve-stud overhang.
                height, angle = (14, "level") if i == last else (11, "shallow")
                args = (u, v, level + height, a, hand, min(8, lengths[-1]), color, accent, base, hand)
                self.features.append(("sweep", (*args, angle)))

    def fringe(self, x, z, h, a, lengths, hand, color, accent, base=0, rise=0):
        """Bond a contoured spar under individual curved caps and tapered side panels."""
        if a not in (0, 90, 180, 270) or rise not in (-2, -1, 0, 1, 2):
            raise ValueError("Use quarter turns and an integer rise between -2 and 2.")
        if not 2 <= len(lengths) <= 12 or any(size not in (3, 6) for size in lengths):
            raise ValueError("Use 2-12 tapered ends of length 3 or 6.")
        if hand not in (-1, 1):
            raise ValueError("Use hand -1 or 1.")
        sideways = a % 180 != 0
        w, d = (3, 2) if sideways else (2, 3)
        for i, size in enumerate(lengths):
            u = x if sideways else x + 2 * i
            v = z + 2 * i if sideways else z
            bottom = h + i * rise
            self.box(u, v, bottom, w, d, 6, base)
            self.vane(u + 2 * (a == 270), v + 2 * (a == 180), bottom + 1, a, size, hand, color, accent, base)
            self.part(24309, u, v, bottom + 6, accent, a)

    def band(self, x, z, h, a, colors, base=0, grille=None, slim=False):
        """Flush sideways mosaic arranged along the exposed side of a wall."""
        if not 1 <= len(colors) <= 64:
            raise ValueError("Use a short row of tile colors.")
        if slim or (
            self.inset_bands
            and len(colors) == 2
            and colors[0] in (33, 36, 40, 43, 46, 47)
            and colors[0] == colors[1]
            and grille is None
        ):
            if len(colors) != 2 or colors[0] != colors[1] or grille is not None or a not in (0, 90, 180, 270):
                raise ValueError("Slim strips require two equal colors, a quarter turn and no grille.")
            for row, color in enumerate((base, colors[0], base)):
                self.part("3023b", x, z, h + row, color, a)
            return
        if self.inset_bands and len(colors) in (6, 8) and len(set(colors)) == 1 and grille is None:
            grille = base
        if grille is not None:
            self.features.append(("inlay", (x, z, h, a, colors, base, grille)))
        else:
            self.features.append(("band", (x, z, h, a, colors, base)))

    def porthole(self, x, z, h, a, diameter=6, glass=47, base=0, rim=None):
        if rim is not None and (diameter != 6 or type(rim) is not int):
            raise ValueError("Use a rim color only on a diameter 6 window.")
        if self.profile == "flat windows" and diameter == 6 and rim is None:
            rim = base
        self.features.append(
            ("plaque", (x, z, h, a, 6 if diameter == 8 else 4, 4, base, [], (diameter, glass, rim)))
        )

    def shell(self, x, z, h, a, width, rows, color, center=None, base=0, finish="smooth"):
        self.features.append(
            (
                "shell",
                (
                    x,
                    z,
                    h,
                    a,
                    width,
                    rows,
                    color,
                    color if center is None else center,
                    base,
                    finish,
                ),
            )
        )

    def plaque(self, x, z, h, a, width, rows, base, details):
        self.features.append(("plaque", (x, z, h, a, width, rows, base, details)))

    def propeller(self, x, z, h, a, blades=3, color=71, base=0):
        if blades not in (3, 8) or a not in (0, 90, 180, 270):
            raise ValueError("Use 3 or 8 blades and a quarter turn.")
        self.features.append(("propeller", (x, z, h, a, blades, color, base)))

    def gear(self, x, z, h, a, color=297, base=72, teeth=24):
        self.gears(x, z, h, a, [(teeth, color)], base)

    def gears(self, x, z, h, a, wheels, base=72):
        """A row of through-mounted spurs at their nominal pitch distances."""
        if a not in (0, 90, 180, 270) or not 1 <= len(wheels) <= 8:
            raise ValueError("Use a quarter turn and one to eight wheels.")
        prior = 0
        for i, (teeth, color) in enumerate(wheels):
            if teeth not in (24, 40):
                raise ValueError("Use 24 or 40 teeth.")
            if i:
                step = (teeth + prior) // 16
                if a % 180:
                    z += step
                else:
                    x += step
            self.features.append(
                ("gear", (x, z, h, a, color, base, teeth, i % 2 if len(wheels) > 1 else None))
            )
            prior = teeth

    def trim(self, x, z, h, a, style, color, accent, base=0):
        self.features.append(("trim", (x, z, h, a, style, color, accent, base)))

    def column(self, x, z, h, height, color, metal, accent, foot=4, style="stays", cap=2):
        self.features.append(("column", (x, z, h, height, color, metal, accent, foot, style, cap)))

    def seat(self, x, z, h, color, base=0, a=0, depth=3, high=True):
        if depth not in (3, 4) or type(depth) is not int or type(high) is not bool:
            raise ValueError("Use a 3 or 4 stud deep seat and a boolean high option.")
        self.features.append(("seat", (x, z, h, a, depth, high, color, base)))

    def control(self, x, z, h, rim=0, base=71, a=0):
        self.features.append(("control", (x, z, h, a, rim, base)))

    def _component(self, kind, params):
        """Build in a local frame and install one intact copy per placement."""
        x, z, h, *args = params
        if kind == "column":
            a = 0
            height, _, _, _, foot, *_ = args
            self._vacate(x, z, h, 4, 4, height)
            if foot == 6:
                self._vacate(x - 1, z - 1, h, 6, 6, 4)
            make = column
        else:
            a, *args = args
            if a not in (0, 90, 180, 270):
                raise ValueError("Use a quarter turn for a component.")
            if kind == "links":
                angles, *colors = args
                if not 1 <= len(angles) <= 6:
                    raise ValueError("Use one to six links.")
                wall = wall_seat(self, x, z, h, a, angles[0], colors[0])
                args = (tuple(angles), *colors, wall, self.graduated_links)
                make = links
                w, d, height = 3, 1, 0 if wall else 2
            elif kind == "bearing":
                make = bearing
                w, d, height = 4, 4, args[0]
            elif kind == "seat":
                make = seat
                w, d, height = 2, args[0], 10 if args[1] else 8
            else:
                make = control
                w, d, height = 2, 3, 7
            dx, _, dz = (round(v) for v in apply(ry(a), (w, 0, d)))
            if height:
                self._vacate(x, z, h, abs(dx), abs(dz), height)
            x, z = x - min(dx, 0), z - min(dz, 0)
        self._install(kind, make, args, x, z, h, a)

    def _child(self, name):
        # Nested builders share one MPD namespace. Independent parents can
        # each have a first seat, first plaque, etc.
        if len(self.m.groups) >= 64:
            raise ValueError("Reuse a unit. A model supports up to 63 children.")
        name = name.lower()
        if name + ".ldr" in self.m.groups:
            for index in range(2, 65):
                if f"{name}-{index}.ldr" not in self.m.groups:
                    name = f"{name}-{index}"
                    break
        return self.m.child(name)

    def unit(self, name, width, depth, base=0):
        """Start a named local design on a single plate, ready to build at H=1."""
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 32
            or not name.isascii()
            or not name[0].isalnum()
            or any(not c.isalnum() and c not in " _-" for c in name)
        ):
            raise ValueError("Give the unit a short alphanumeric name.")
        if any(type(n) is not int for n in (width, depth, base)):
            raise ValueError("Give an integer width, depth and plate color.")
        pid = P.get((max(width, depth), min(width, depth)))
        if pid is None:
            raise ValueError("Use a single stocked plate for the unit's foot.")
        unit = Solid(self._child(name), self.phase)
        unit.owner = self
        unit.body_heights = self.body_heights
        unit.bevel = self.bevel
        unit.profile = self.profile
        unit.foot = unit.m.add(pid, base, 10 * width, -8, 10 * depth, ry(90 if depth > width else 0))
        unit.footprint = width, depth
        return unit

    def mount(self, unit, x, z, h, a=0, wall=None):
        """Install a whole unit from above, or snap it upright against a wall."""
        if not isinstance(unit, Solid) or unit.owner is not self:
            raise ValueError("Mount the unit on the parent that defined it.")
        if any(type(v) is not int for v in (x, z, h, a)) or a not in (0, 90, 180, 270):
            raise ValueError("Give integer grid coordinates and a quarter turn.")
        if wall is not None and (type(wall) is not int or unit.footprint[0] < 2):
            raise ValueError("A wall mount needs two spaced anchors and a base color.")
        self.features.append(("mount", (unit, x, z, h, a, wall)))

    def _mount(self, unit, x, z, h, a, wall):
        if not unit.packed:
            unit.finish()
            if len(unit.m.groups[unit.m.name]) < 2:
                raise ValueError("Build the unit above its foot at h=1 before mounting it.")
            unit.packed = True
        w, d = unit.footprint
        if wall is not None:
            anchors = wall_anchors(self, x, z, h, a, w, d, wall)
            sockets = corner_sockets(self, unit.foot, w, d)
            mount_panel(self, anchors, unit.m.name, unit.foot, *sockets)
            return
        dx, _, dz = (round(t) for t in apply(ry(a), (w, 0, d)))
        # A child must fit the volume the designer left. Never carve a
        # conflicting parent or use a tile under the designated footprint.
        for i in range(x, x + abs(dx)):
            for j in range(z, z + abs(dz)):
                self.covered.add((i, j, h - 1))
                self.flat.add((i, j))
        self.m.put(unit.m, x - min(dx, 0), z - min(dz, 0), h, a)

    def _install(self, kind, make, args, x, z, h, a):
        key = (kind, *args)
        if key not in self.components:
            child = self._child(f"{kind}-{len(self.components) + 1}")
            unit = Solid(child, self.phase)
            unit.place = grid(child)[3]
            make(unit, *args)
            self.components[key] = child
        self.m.put(self.components[key], x, z, h, a)

    def piston(self, x, z, h, height, color, rod=71, band=297, a=0, cap=None):
        """Flanged four-wide cylinder with paired stays and a stepped inner shaft."""
        if type(height) is not int or height % 3 or not 12 <= height <= 36 or a not in (0, 90, 180, 270):
            raise ValueError("Use height 12..36 in steps of 3 and a quarter turn.")
        if cap is None:
            cap = self.piston_cap if height >= 15 + 3 * self.piston_cap else 0
        if type(cap) is not int or cap not in (0, 1, 2) or (cap and height < 15 + 3 * cap):
            raise ValueError("Choose cap=0, cap=1 at height 18+ or cap=2 at height 21+.")
        if cap:
            self.features.append(("bearing", (x, z, h, a, height, color, rod, band, cap)))
            return
        n = height - 6
        for level in (h, h + height - 3):
            self.part(87081, x, z, level, color)
        for i, j in ((1, 0), (2, 3)) if a % 180 == 0 else ((0, 2), (3, 1)):
            for k in range(0, n, 3):
                self.part("3062b", x + i, z + j, h + 3 + k, band if k in (0, n - 3) else rod)
        self.drum(x + 1, z + 1, h + 3, [(2, 1, band), (2, n - 2, rod), (2, 1, band)])

    def ring(self, x, z, h, width, color, courses=1, rim=None):
        """A studded floor with a clear center above it and a smooth circular rim."""
        self.features.append(("ring", (x, z, h, width, color, courses, rim)))

    def tip(self, x, z, h, style, color, trim, end=None, a=None, base=0):
        self.features.append(("tip", (x, z, h, style, color, trim, end, a, base)))

    def drum(self, x, z, h, layers, a=None, base=0):
        """Coaxial round plates and bricks. Horizontal stacks seat on two real side studs."""
        if (
            self.profile == "flanged cylinders"
            and a is None
            and 3 <= len(layers) <= 12
            and all(diameter == 4 and n > 0 and n % 3 == 0 for diameter, n, _ in layers)
        ):
            height = sum(n for _, n, _ in layers)
            colors = list(dict.fromkeys(color for _, _, color in layers))
            if 12 <= height <= 36 and len(colors) == 3 and layers[0][2] == layers[-1][2]:
                return self.piston(x, z, h, height, colors[0], colors[2], colors[1])
        self.features.append(("drum", (x, z, h, layers, a, base)))

    def horn(self, x, z, h, a, color=15, base=72):
        self.features.append(("horn", (x, z, h, a, color, base)))

    def _vacate(self, x, z, h, w, d, n):
        self.box(x, z, h, w, d, n, None)
        for i in range(x, x + w):
            for j in range(z, z + d):
                self.seats.setdefault((i, j), []).append((h, h + n))
                self.covered.add((i, j, h - 1))

    def _tile_cover(self, x, z, h, color):
        """Fit the automatic 2x2 cap around fully seated one-plate markings."""
        remaining = {(i, j) for i in (x, x + 1) for j in (z, z + 1)}
        for kind, args in self.features:
            if kind != "part":
                continue
            pid, i, j, level, _, a = args
            if level != h or str(pid) not in ("98138", "3070b", "3069b", "2412b", "3068b"):
                continue
            width, depth, *_ = S[str(pid)]
            if a % 180:
                width, depth = depth, width
            mark = {(i + u, j + v) for u in range(width) for v in range(depth)}
            if mark <= remaining:
                remaining -= mark
        if len(remaining) == 4:
            self.place("3068b", x, z, h, color)
            return
        # Keep every explicit part for stock, contact and overlap checks.
        # Only the exposed portion of the automatic cap goes to the tiler.
        for i, j in sorted(remaining):
            self.box(i, j, h, 1, 1, 1, color)
            self.flat.add((i, j))

    def _fairing(self, col, z, seat, side, color, flush, curved):
        """Two underside sockets carry the shallow arch. The rolled version uses four.

        On 35789 the two rows differ by one plate. The inner tips are
        lower by one more plate, exactly matching 1x1 spacers and 93273.
        """
        outside = col + side
        x = min(col, outside)
        if curved:
            # Both rows of the shallow guard seat the two recessed middle
            # sockets of 93273. Its ends drop one plate over the open tips.
            self._vacate(x, z - 2, seat, 2, 4, 4)
            self.place(98282, x, z - 2, seat, color, -90 * side)
            for i in (col, outside):
                self.place(93273, i, z - 2, seat + 2, color)
            return
        self._vacate(x, z - 2, seat, 2, 4, 4 if flush else 5)
        self.place(98282 if flush else 35789, x, z - 2, seat, color, -90 * side)
        if flush:
            self._tile_cover(x, z - 1, seat + 3, color)
            return
        for j in (z - 2, z + 1):
            self.place(3024, col, j, seat + 1, color)
        self.place(93273, outside, z - 2, seat + 3, color)
        self.place(93273, col, z - 2, seat + 2, color)

    def _line_arch(self, col, z, floor, color):
        """Cover the bearing with a recessed tile below the half-stud lip."""
        # The 2458 top is six plates above the floor. One spacer brings
        # its two studs level with both end supports. A studded cap in
        # this location would project into the inside edge of the 62361.
        course = [(col, j, floor + 7) for j in range(z - 3, z + 3)]
        center = [(col, j, floor + 6) for j in (z - 1, z)]
        if any(p in self.protected or self.cells.get(p, color) != color for p in course + center):
            return
        self._vacate(col, z - 3, floor + 7, 1, 6, 1)
        self._vacate(col, z - 1, floor + 6, 1, 2, 1)
        self.place("3023b", col, z - 1, floor + 6, color, 90)
        self.place(6636, col, z - 3, floor + 7, color, 90)

    def _wide_arch(self, col, z, floor, side, color, flush):
        # Projecting the inner arch mesh onto the wheel plane gives a minimum
        # radius of 40.97 LDU at h8 vs 38 for 92402. At h7 it drops to 32.98.
        x = col - 2 if side < 0 else col + 1
        for j in (z - 3, z + 2):
            self.box(min(x, col), j, floor + 2, 3, 1, 6, color)
        if self.lined_arch:
            self._line_arch(col, z, floor, color)
        self._vacate(x, z - 3, floor + 8, 2, 6, 3 if flush else 5)
        # The inside lip projects another half stud into the body.
        self._vacate(col, z - 3, floor + 8, 1, 6, 3)
        self._install("arch", fairing, (color, flush), x, z - 3, floor + 8, 0)

    def _axle(self, x, z, width, floor, rim, large, guard, flush, curved, arch=None):
        # Clear the entire tyre envelope. Connect both pin bricks to one bearing course.
        bottom = floor + (3 if large else 2)
        # On a failed bond, let an existing complete bearing deck span
        # the axle. Painting a black patch across it can split a long
        # structural plate into three pieces with only one stud each.
        continuous = self.phase in (4, 5) and all(
            (i, j, bottom - 1) in self.cells for i in range(x + 2, x + width - 2) for j in (z - 1, z)
        )
        if not continuous:
            self.box(x + 2, z - 1, bottom - 1, width - 4, 2, 1, 0)
        if guard is not None and curved:
            # The arch occupies the next columns, even though those cells
            # are absent from the packing grid. Preserve a neighboring deck
            # within two plates of the crown. No new material goes into cuts.
            for i in range(x + 3, x + width - 3):
                if min(i - x, x + width - 1 - i) > 5:
                    continue
                for j in range(z - 2, z + 2):
                    if (i, j, bottom + 4) in self.cells and (i, j, bottom + 7) not in self.cells:
                        self.flat.add((i, j))
        for side, col in ((-1, x + 2), (1, x + width - 3)):
            self._vacate(col, z - 1, bottom, 1, 2, 3)
            self._vacate(col - 2 if side < 0 else col + 1, z - 2, floor, 2, 4, 10 if large else 8)
            if not large:
                wheel(self.m, col, z, bottom, side, rim, 0)
                if guard is not None:
                    self._fairing(col, z, bottom + 3, side, guard, flush, curved)
                continue
            # 2458 mates with the back of 55981 at Z=-30. The tyre and
            # rim share a centre, 38 LDU above the floor.
            center = 20 * col + 10
            top = -8 * (bottom + 3)
            rotation = ry(-90 * side)
            self.m.add(2458, 0, center, top, 20 * z, rotation)
            for pid, c in ((55981, rim), (92402, 0)):
                self.m.add(pid, c, center + 30 * side, top + 10, 20 * z, mul(rotation, ry(180)))

            if arch is not None:
                self._wide_arch(col, z, floor, side, arch, flush)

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

    def _sweep(self, x, z, h, a, run, length, color, accent, base, hand, tip=None):
        # 3-4-5 or 8-6-10 right triangle. Heights are 8 LDU per plate,
        # horizontal offsets and the socket pitch are 20 LDU per stud.
        pitch, drop = (5, 10) if abs(run) == 3 else (10, 15)
        start_side = end_side = -10
        if tip is not None:
            # A two-wide plate can seat its (2,1) socket vector on studs
            # spaced (1,2). This yields a 3:4 incline without reflection.
            # Reverse the active edge when the signed wall tangent reverses.
            side = 10 * hand * (1 if a in (0, 270) else -1)
            start_side = end_side = -side
            if tip == "shallow":
                pitch, drop, start_side = 2, 5, side
            elif tip == "level":
                pitch, drop = 1, 0
        dx, dz = (0, run) if a % 180 else (run, 0)
        first, stud = self._anchor(x, z, h, a, base)
        second, other = self._anchor(x + dx, z + dz, h - drop, a, base)
        pid = {6: "3795", 8: "3034", 10: "3832", 12: "2445"}[length]
        name = pid + ".dat"
        sockets = self.joints[name]["socket"]
        left = 10 - 10 * length
        start, end = [
            next(i for i, v in enumerate(sockets) if v[:3] == [u, 8, edge])
            for u, edge in ((left, start_side), (left + 20 * pitch, end_side))
        ]
        brace = (second, (name, (0, 0, 0), I, name), other, end)
        plate = self.m.snap(pid, color, first, stud=stud, socket=start, brace=brace)
        wing = self._layer(plate, "78444" if hand == 1 else "78443", color, length * 10 + 20, -8, 0, -90)
        self._spine(wing, hand, color, accent)
        for i in range(0, length - 2, 2):
            self._layer(plate, "15068", color if i else accent, left + i * 20 + 10, 0, 0, 90)

    def _vane(self, x, z, h, a, length, hand, color, accent, base):
        ux, _, uz = (round(v) for v in apply(ry(a), (1, 0, 0)))
        px, pz = x - min(ux, 0), z - min(uz, 0)
        first, stud = self._anchor(px, pz, h, a, base)
        self._anchor(px + ux, pz + uz, h, a, base)
        pid = {(3, -1): "43723", (3, 1): "43722", (6, -1): "78443", (6, 1): "78444"}[length, hand]
        sockets = self.joints[pid + ".dat"]["socket"]
        seat = next(i for i, v in enumerate(sockets) if v[:3] == [-10, 8, (length - 1) * 10])
        wing = self.m.snap(pid, color, first, stud=stud, socket=seat)
        if length == 3:
            self._layer(wing, "50950", accent, 10 * hand, -24, 0)
        else:
            self._spine(wing, hand, color, accent)

    def _spine(self, wing, hand, color, accent):
        self._layer(wing, "61678", accent, 10 * hand, -24, -20)
        self._layer(wing, "3069b", color, 0, -8, 50)
        self._layer(wing, "98138", accent, 10 * hand, -8, 30)

    def _band(self, x, z, h, a, colors, base):
        dx, dz = (0, 1) if a % 180 else (1, 0)
        for i, color in enumerate(colors):
            anchor, stud = self._anchor(x + i * dx, z + i * dz, h, a, base)
            self.m.snap("3070b", color, anchor, stud=stud)

    def _rotors(self, x, z, h, a, count, pitch, color, link, base):
        ux, _, uz = (round(v) for v in apply(ry(a), (1, 0, 0)))
        for i in range(count):
            j = i if ux + uz > 0 else count - 1 - i
            seat = self._drum(x + j * pitch * abs(ux), z + j * pitch * abs(uz), h, [(4, 3, color)], a, base)
            # Use the two offset pins of each link, leaving the other
            # row of studs for a highlighted raised counterweight.
            self._layer(seat, "3069b", color, 0, -32, 10)
            for u in (-30, 30):
                self._layer(seat, "98138", base, u, -32, 10)
            if i < count - 1:
                pid = {4: "2431", 6: "6636", 8: "4162"}[pitch]
                self._layer(seat, pid, link, pitch * 10, -32, -10)
            if not i:
                self._layer(seat, "98138", link, -10, -32, -10)
            if i == count - 1:
                self._layer(seat, "98138", link, 10, -32, -10)

    def _disc_mount(self, x, z, h, a, base, plate="4032a"):
        ux, _, uz = (round(v) for v in apply(ry(a), (1, 0, 0)))
        px, pz = x - min(ux, 0), z - min(uz, 0)
        first, stud = self._anchor(px, pz, h, a, base)
        self._anchor(px + ux, pz + uz, h, a, base)
        return self.m.snap(plate, base, first, stud=stud)

    def _drum(self, x, z, h, layers, a, base, *, finish=False):
        if not layers or len(layers) > 96:
            raise ValueError("Give a short sequence of cylindrical layers")
        width = max(w for w, _, _ in layers)
        if a is not None:
            support = self._disc_mount(x, z, h, a, base)
        advance = 0
        for index, (w, n, color) in enumerate(layers):
            if w not in (2, 4) or type(n) is not int or not 1 <= n <= 120 or (w == 4 and n % 3):
                raise ValueError("Use diameter 2 or 4. 4-wide sections must be a multiple of 3 plates.")
            while n:
                step = 3 if n >= 3 else 1
                pid = 87081 if w == 4 else 3941 if step == 3 else "4032a"
                if finish and a is not None and index == len(layers) - 1 and step == n:
                    if w == 4:
                        # The concave rim leaves a recessed central stud.
                        # Use only the end course and retain its requested color.
                        for offset, part in enumerate(("4032a", "68325", "18674", "98138"), 1):
                            self._layer(support, part, color, 0, -8 * (advance + offset), 0)
                        return support
                    if step == 1:
                        pid = "14769"
                if a is None:
                    shift = (width - w) // 2
                    self._part(pid, x + shift, z + shift, h + advance, color, 0)
                else:
                    self._layer(support, pid, color, 0, -8 * (advance + step), 0)
                advance += step
                n -= step
        if a is not None:
            return support

    def _optic(
        self, x, z, h, a, diameter, rim, glass, base, mark=None, pupil=None, glint=None, *, projecting=False
    ):
        if diameter == 3 and not projecting:
            # The jumper itself seats on both side studs. A flat wall needs
            # no spacer behind the dish. Column flanges need the extra room.
            support = self._disc_mount(x, z, h, a, base, 18674)
            self._layer(support, 43898, rim, 0, -8, 0)
            self._layer(support, 98138, glass, 0, -16, 0)
            return
        support = self._drum(x, z, h, [(2, 1, rim)], a, base)
        if diameter == 4:
            # Only the inner four sockets are needed. The clutch surface
            # inside the rim is two plates below its smooth leading edge.
            self._layer(support, 68325, rim, 0, -16, 0)
            if pupil is not None:
                # Center a dish on the jumper inside the rim. The nested
                # dish adds one plate behind a raised highlight.
                self._layer(support, 18674, rim, 0, -24, 0)
                self._layer(support, 43898, glass, 0, -32, 0)
                if glint is None:
                    self._layer(support, 98138, pupil, 0, -40, 0)
                else:
                    self._layer(support, 4740, pupil, 0, -40, 0)
                    self._layer(support, 98138, glint, 0, -48, 0)
                return
            self._layer(support, "4032a", base, 0, -24, 0)
            self._layer(support, PRINTS.get(mark, 67095), glass, 0, -32, 0)
        elif diameter == 3:
            self._layer(support, 18674, base, 0, -16, 0)
            self._layer(support, 43898, rim, 0, -24, 0)
            self._layer(support, 98138, glass, 0, -32, 0)
        else:
            self._layer(support, "4032a", base, 0, -16, 0)
            self._layer(support, PRINTS.get(mark, 14769), glass, 0, -24, 0)

    def _cap(self, x, z, h, a, width, color, accent, base):
        """Shallow circular cover, with the dish rim against the shell."""
        anchor = self._disc_mount(x, z, h, a, base)
        # Both center sockets are 8 LDU behind the face. The small rim
        # reaches back 16 LDU and the large rim 24. The first support
        # already stands 8 LDU off the wall.
        if width == 8:
            self._layer(anchor, "4032a", base, 0, -8, 0)
        depth = 8 if width == 6 else 16
        self._layer(anchor, "44375b" if width == 6 else "3961", color, 0, -depth, 0)
        self._layer(anchor, 18674, accent, 0, -depth - 8, 0)
        self._layer(anchor, 98138, base, 0, -depth - 16, 0)

    def _medallion(self, x, z, h, a, width, color, accent, base):
        support = self._drum(x, z, h, [(2, 1, base)], a, base)
        # The 8-wide rim projects back 24 LDU. Two round plates behind
        # the centre give the rim room to clear the sides of the shell.
        self._layer(support, "44375b" if width == 6 else "3961", color, 0, -16, 0)
        self._layer(support, "18674", accent, 0, -24, 0)
        self._layer(support, "3960", base, 0, -40, 0)
        self._layer(support, "4740", accent, 0, -48, 0)
        self._layer(support, "98138", color, 0, -56, 0)

    def _horn(self, x, z, h, a, color, base):
        cx, cy, cz, dx, dz = self._bearing(x, z, h, a, base)
        frame = ry(a + 180)
        start = (cx + dx * 10, cy, cz + dz * 10)
        self.m.add(40378, color, *start, frame)
        end = [v + t for v, t in zip(start, apply(frame, (0, -36, 120)))]
        self.m.add(40379, color, *end, mul(frame, rx(45)))

    def _propeller(self, x, z, h, a, blades, color, base):
        cx, cy, cz, dx, dz = self._bearing(x, z, h, a, base)
        w, d = (1, 2) if a % 180 else (2, 1)
        self._vacate(x - dx, z - dz, h, w, d, 3)
        # +6 along the outward normal gives [-24,36] on a 3L shaft.
        # The half bush occupies [-21,-11]. The 3700 spans [-10,10].
        axes = ry(a)
        self.m.add(4519, 71, cx + 6 * dx, cy, cz + 6 * dz, mul(axes, ry(-90)))
        self.m.add(32123, 72, cx - 16 * dx, cy, cz - 16 * dz, axes)
        self.m.add(6041 if blades == 3 else 41530, color, cx + 24 * dx, cy, cz + 24 * dz, axes)

    def _gear(self, x, z, h, a, color, base, teeth, offset):
        """Turn the whole keyed assembly, retaining the round hole at the bearing."""
        w, d = (1, 2) if a % 180 else (2, 1)
        cx, cy, cz, dx, dz = self._bearing(x, z, h, a, base)
        self._vacate(x - dx, z - dz, h, w, d, 3)
        pad = 1 if teeth == 24 else 2
        self._vacate(
            x + dx - (w - 1) * pad,
            z + dz - (d - 1) * pad,
            h - 3 * pad,
            w + 2 * (w - 1) * pad,
            d + 2 * (d - 1) * pad,
            3 + 6 * pad,
        )
        # 15 and 9 degrees per tooth. Stagger alternate shafts by half a
        # pitch using poses that clear both sample grids at the bearing.
        phases = (-45, -22.5) if teeth == 24 else (-27, 4.5)
        frame = mul(ry(a), rz(phases[offset] if offset is not None else 0))
        shaft = self.m.add(4519, 71, cx, cy, cz, mul(frame, ry(-90)))
        on_axle(self.m, shaft, 3648 if teeth == 24 else 3649, color, -20)
        self.m.add(3713, 72, cx - dx * 20, cy, cz - dz * 20, frame)

    def _part(self, pid, x, z, h, color, a):
        w, d, r, *_ = S[str(pid)]
        if a % 180:
            w, d = d, w
        rise = {"5852": 2, "11477": 2, "15068": 2, "93273": 2, "54200": 2, "85984": 2, "88930": 2, "98138": 1}
        height = self.body_heights.get(str(pid), rise.get(str(pid), max(1, round(r))))
        # Raised rear sockets on molded slopes leave a one-plate step.
        # Match an exposed painted course immediately underneath when the
        # entire footprint would otherwise float in open space.
        if str(pid) in ("11477", "15068", "24309", "50950", "61678", "54200", "85984", "98138", "2412b"):
            cells = [(i, j) for i in range(x, x + w) for j in range(z, z + d)]
            if not any((i, j, h - 1) in self.cells for i, j in cells) and all(
                (i, j, h - 2) in self.cells and (i, j, h - 2) not in self.covered for i, j in cells
            ):
                h -= 1
        if str(pid) in ("27925", "85080"):
            # Only opposite corners have sockets. The inner arc cuts
            # across a regular stud. Retile just that painted cell and
            # leave the two real mating sites in the underlying course.
            dx, _, dz = apply(ry(a), (-0.5, 0, 0.5))
            i, j = x + round(0.5 + dx), z + round(0.5 + dz)
            inside = (i, j, h - 1)
            if inside in self.cells and (i, j, h - 2) in self.cells and inside not in self.covered:
                backing = self.cells[inside]
                self._vacate(i, j, h - 1, 1, 1, 1)
                self.place("3070b", i, j, h - 1, backing)
        if self.phase in (3, 5) and str(pid) in ("65632", "65633", "18972", "18973", "92583", "3823"):
            self._pane(pid, x, z, h, w, d, height, color, a)
            return
        self._vacate(x, z, h, w, d, height)
        if str(pid) == "28192":
            u, v = ((0, 1), (1, 0), (0, 0), (0, 0))[a % 360 // 90]
            self.box(x + u, z + v, h, 1, 1, 2, color)
            self.covered.add((x + u, z + v, h + 1))
        if self.phase != 1 and str(pid) == "61678":
            # The two sockets at the high end of the four-stud bow
            # step up by one and two plates. Only raise an existing seat.
            for step, rise in enumerate((2, 1)):
                u, v = ((0, 3 - step), (3 - step, 0), (0, step), (step, 0))[a % 360 // 90]
                seat = x + u, z + v, h - 1
                if seat in self.cells:
                    self.box(x + u, z + v, h, 1, 1, rise, self.cells[seat])
                    self.covered.add((x + u, z + v, h + rise - 1))
        if self.phase != 1 and str(pid) in ("15068", "24309", "11477", "50950"):
            # The sockets under the high edge sit one plate above the
            # leading row. Support that lip and close the exposed slot.
            for i in range(x, x + w):
                for j in range(z, z + d):
                    if (j == z + d - 1, i == x + w - 1, j == z, i == x)[a % 360 // 90]:
                        self.box(i, j, h, 1, 1, 1, color)
                        self.covered.add((i, j, h))
        self.place(pid, x, z, h, color, a)

    def _ports(self, name):
        if self.joints is None:
            with open("refs/joints.json") as stream:
                self.joints = json.load(stream)
        return self.joints.get(name, {})

    def _pane(self, pid, x, z, h, w, d, height, color, a):
        """Leave only the pane's actual mounting studs exposed under the glass."""
        name, origin, frame, _ = self.place(pid, x, z, h, color, a)
        sockets = self._ports(name).get("socket", ())
        if not sockets:
            self._vacate(x, z, h, w, d, height)
            return
        self.box(x, z, h, w, d, height, None)
        self.flat.update((i, j) for i in range(x, x + w) for j in range(z, z + d))
        for socket in sockets:
            u, y, v = (p + q for p, q in zip(origin, apply(frame, socket[:3])))
            if abs(y + 8 * h) < 0.01:
                self.covered.add((round(u / 20 - 0.5), round(v / 20 - 0.5), h - 1))

    def _surface(self, x, z, h, a, base):
        # A curved wall may recede by one stud. Only move the ornament
        # onto the exposed edge if its intended column has no vertical seat.
        def supported(i, j):
            return (
                (i, j, h) in self.anchor_tops
                or (i, j, h - 1) in self.cells
                or (i, j, h + 3) in self.cells
            )

        dx, _, dz = (round(v) for v in apply(ry(a), (0, 0, -1)))
        for offset in (0, 1, -1, 2, -2):
            i, j = x + offset * dx, z + offset * dz
            if not supported(i, j):
                continue
            if all((i + dx, j + dz, k) not in self.cells for k in range(h, h + 3)):
                x, z = i, j
                break
        else:
            # Only the alternative fit tries an outward turn. It must
            # stay at the original seat and have a completely open face.
            if (
                self.phase == 1
                and supported(x, z)
                and all((x - dx, z - dz, k) not in self.cells for k in range(h, h + 3))
            ):
                a = (a + 180) % 360
        return self._anchor(x, z, h, a, base)

    def _anchor(self, x, z, h, a, base):
        self._vacate(x, z, h, 1, 1, 3)
        anchor = self.place(87087, x, z, h, base, a)
        studs = self._ports(anchor[0])["stud"]
        # The 87087 replaced three painted cells but still has a real
        # top stud. Keep that seat when the next ornament stacks on it.
        if any(site[-3:] == [0, -1, 0] for site in studs):
            self.anchor_tops.add((x, z, h + 3))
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

    def _layer(self, center, pid, color, x, y, z, yaw=0):
        _, origin, frame, _ = center
        pos = [v + t for v, t in zip(origin, apply(frame, (x, y, z)))]
        return self.m.add(pid, color, *pos, mul(frame, ry(yaw)) if yaw else frame)

    def finish(self, smooth=True, seams=None, ledges=()):
        self.place = grid(self.m)[3]
        for candidate in sorted(self.discs):
            try_disc(self, *candidate)
        for site, paints in sorted(self.panes.items()):
            if paints.get(4) in (33, 40, 43, 47) and 6 in paints and paints[6] != paints[4]:
                window_seat(self, *site, paints[4], paints[6])
        if self.bevel and self.rounded:
            pitched_steps(self)
        pair_seats = set()
        for kind, params in self.features:
            if kind == "pair":
                seats = pair(self.m, *params)
                pair_seats.add(seats[0])
                self.covered.update(seats)
            elif kind == "relief":
                relief(self, *params)
            elif kind == "skin":
                skin(self, *params)
            elif kind == "axle":
                self._axle(*params)
            elif kind == "crown":
                self._crown(*params)
            elif kind == "rake":
                self._rake(*params)
            elif kind == "drivers":
                self._drivers(*params)
            elif kind == "rail":
                self._rail(*params)
            elif kind == "ring":
                ring(self, *params)
            elif kind == "tip":
                tip(self, *params)
            elif kind == "drum":
                if self.profile == "tapered tips" and tapered_end(self, *params):
                    continue
                self._drum(*params, finish=self.profile == "flanged cylinders")
            elif kind == "spokes":
                spokes(self, *params)
            elif kind == "optic":
                self._optic(*params)
            elif kind == "cap":
                self._cap(*params)
            elif kind == "medallion":
                self._medallion(*params)
            elif kind == "horn":
                self._horn(*params)
            elif kind == "trim":
                self._trim(*params)
            elif kind == "rotors":
                self._rotors(*params)
            elif kind == "sweep":
                self._sweep(*params)
            elif kind == "vane":
                self._vane(*params)
            elif kind == "inlay":
                inlaid_band(self, *params)
            elif kind == "band":
                self._band(*params)
            elif kind in ("links", "column", "bearing", "seat", "control"):
                self._component(kind, params)
            elif kind == "mount":
                self._mount(*params)
            elif kind == "clip_bar":
                clip_bar(self, *params)
            elif kind == "jointed":
                jointed(self, *params)
            elif kind == "shell":
                shell(self, *params)
            elif kind == "plaque":
                plaque(self, *params)
            elif kind == "propeller":
                self._propeller(*params)
            elif kind == "gear":
                self._gear(*params)
            elif kind == "face":
                self._face(*params)
            else:
                self._part(*params)
        if self.round_tops and self.phase != 1:
            round_tops(self)
        if self.continuous_curves and self.phase != 1:
            complete_curves(self)
        if self.courses and self.phase != 1:
            ribbed_sections(self)
        if self.round_walls and self.phase != 1:
            round_walls(self)
        if self.bevel:
            if self.rounded:
                shape_surfaces(self)
            rounded_edges(self)
            if self.phase in (3, 5):
                lower_edges(self)
        if missing := pair_seats.difference(self.cells):
            raise ValueError(f"Paint a support under the measured pair at {min(missing)}.")
        if ledges:
            seams = brace_edges(self.cells, self.protected, seams, ledges)
        laminate(self.m, self.cells, self.covered, smooth, self.phase, self.protected, seams)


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


def lower_edges(body):
    """Fair an exposed rising underside with stocked inverted slopes.

    Require a full supporting course above the piece. Leave the ground,
    requested openings, cladding mounts and all explicit solids alone.
    """
    if not body.cells:
        return
    with open("refs/stock.json") as stream:
        stock = json.load(stream)
    cells = body.cells
    ground = min(h for x, z, h in cells)
    bottoms = sorted(
        (x, z, h) for x, z, h in cells if h > ground and (x, z, h - 1) not in cells and (x, z, h + 3) in cells
    )
    # Start at a full-height inner seat. Each footprint rises toward
    # open space. Inspect the local air gap, including above a plinth.
    for pid, width, depth in (("3747b", 2, 3), ("3660", 2, 2), ("3665a", 1, 2)):
        palette = set(stock.get(pid, ()))
        if not palette:
            continue
        for x, z, h in bottoms:
            color = cells.get((x, z, h))
            if color not in palette:
                continue
            for yaw, dx, dz in ((0, 0, 1), (180, 0, -1), (90, 1, 0), (270, -1, 0)):
                cols = [
                    (x - k * dx + j * abs(dz), z - k * dz + j * abs(dx))
                    for k in range(depth)
                    for j in range(width)
                ]
                if any(
                    (i, j) in body.flat
                    or (i, j, h - 1) in cells
                    or (i, j, h + 3) not in cells
                    or cells.get((i, j, h + 2)) != color
                    for i, j in cols
                ):
                    continue
                rise = [next(k for k in range(3) if (i, j, h + k) in cells) for i, j in cols]
                if any(rise[:width]) or min(rise[-width:]) == 0:
                    continue
                if any(a > b for a, b in zip(rise, rise[width:])):
                    continue
                if any((i - dx, j - dz, h + k) in cells for i, j in cols[-width:] for k in range(3)):
                    continue
                if any(
                    (i, j, h + k) in body.protected
                    or (i, j, h + k) in body.covered
                    or (k >= step and cells.get((i, j, h + k)) != color)
                    for (i, j), step in zip(cols, rise)
                    for k in range(3)
                ):
                    continue
                left, front = map(min, zip(*cols))
                body._part(pid, left, front, h, color, yaw)
                break
