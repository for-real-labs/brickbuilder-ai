"""Compile bounded Lua commands to measured System elements. Coordinates x,z,y."""

import math
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import product

from .ldraw import palette
from .parts import (
    DIRS,
    FAIRINGS,
    NAMED,
    RECESSES,
    RECT,
    broad_slot,
    centered_lens,
    centered_slot,
    centered_trim,
    diagonal_pair,
    dims,
    facade,
    layout_colors,
    match,
    profile,
    rectangles,
    rosette,
    standard,
    wheel,
)


@dataclass
class Draft:
    parts: list
    report: dict
    order: list
    changes: list
    before: dict
    raw: list

    def ready(self):
        return self.report.get("exportable", False) and len(self.order) == len(self.parts)


def integer(x):
    v = float(x)
    if not math.isfinite(v) or abs(v - round(v)) > 0.0001:
        raise ValueError("Need integer grid coordinate " + str(x))
    return round(v)


def direction(d):
    d = str(d).upper()
    if d not in DIRS:
        raise ValueError("Invalid direction " + d)
    return d


def color(c):
    c = integer(c)
    if c not in palette() or c in (16, 24):
        raise ValueError("Unknown color " + str(c))
    return c


def volume(x, z, y, w, d, h):
    return product(range(x, x + w), range(z, z + d), range(y, y + h))


class Plan:
    def __init__(self, cmds, *, repair_loads=False):
        self.repair_loads = repair_loads
        self.cells = {}
        self.fixed = {}
        self.where = {}
        self.section = "Main"
        self.cost = 0
        self.finish = "studs"
        self.events = Counter()
        self.bearings = []
        self.requests = []
        mount = None
        nested = False
        sub = []
        for i, cmd in enumerate(cmds, 1):
            if nested:
                if cmd[0] == "mount":
                    raise ValueError("Too many panel levels")
                sub.append(cmd)
                nested = cmd[0] != "endpanel"
                continue
            if cmd[0] == "mount":
                if mount:
                    if len(mount) != 8 or len(cmd) != 7 or cmd[4] not in DIRS or cmd[6]:
                        raise ValueError("Expected a rigid face inside a bearing")
                    if mount[4] in ("H", "D") or mount[6] % 90:
                        raise ValueError(
                            "Side panel on a tilted bearing cannot be validated. "
                            "Build the load directly in the bearing grid with local layers and paint."
                        )
                    nested = True
                    sub.append(cmd)
                    continue
                mount = cmd
                sub = []
                continue
            if mount:
                if cmd[0] != "endpanel":
                    if cmd[0] == "wheel" or (
                        cmd[0] == "face" and mount[4] != "J" and len(mount) != 8
                    ):
                        raise ValueError("Use regular parts inside a panel")
                    sub.append(cmd)
                    continue
                cmd = [*mount, sub]
                mount = None
            try:
                self.command(*cmd)
            except (ValueError, IndexError, KeyError, TypeError, OverflowError) as e:
                raise ValueError(f"Command {i} {cmd!r} failed: {e}") from None
        if not self.cells:
            raise ValueError("Empty design")
        if len(self.cells) > 125000:
            raise ValueError("Too much solid material. Hollow the core.")

    def check(self, x, z, y, w, d, h):
        if min(w, d, h) <= 0:
            raise ValueError("Nonpositive size")
        if max(abs(x), abs(z), abs(x + w - 1), abs(z + d - 1)) > 120 or y < 0 or y + h > 220:
            raise ValueError("Outside allowed grid")
        self.cost += w * d * h
        if self.cost > 600000:
            raise ValueError("Edit volume limit")

    def setcell(self, key, c):
        old = self.where.pop(key, None)
        if old is not None and old in self.fixed:
            del self.fixed[old]
            self.events["overwritten_elements"] += 1
        if c is None:
            self.cells.pop(key, None)
        else:
            self.cells[key] = (c, self.section)

    def command(self, kind, *args):
        if kind == "section":
            self.section = " ".join(str(args[0]).split())[:65]
            return
        if kind == "finish":
            self.finish = args[0]
            return
        if kind == "course":
            from .part_advisor import course

            x, z, y, span = map(integer, args[1:5])
            c = color(args[5])
            dr = direction(args[6] if len(args) > 6 else "F")
            names, used = course(args[0], span, c)
            if used != c:
                self.events["recolored_courses"] += 1
            for name in names:
                self.command("piece", name, x, z, y, used, dr)
                width = profile(NAMED[name]).width
                if dr in ("F", "B"):
                    x += width
                else:
                    z += width
            return
        if kind == "ellipsoid":
            cx, cz, cy, rx, rz, ry, c = args
            if min(rx, rz, ry) <= 0:
                raise ValueError("Bad radius")
            x, z, y = math.ceil(cx - rx), math.ceil(cz - rz), max(0, math.ceil(cy - ry - 0.5))
            w, d, h = (
                math.floor(cx + rx) - x + 1,
                math.floor(cz + rz) - z + 1,
                math.floor(cy + ry - 0.5) - y + 1,
            )
            self.check(x, z, y, w, d, h)
            c = color(c)
            for a, b, t in volume(x, z, y, w, d, h):
                if ((a - cx) / rx) ** 2 + ((b - cz) / rz) ** 2 + (
                    (t + 0.5 - cy) / ry
                ) ** 2 <= 1 + 1e-9:
                    self.setcell((a, b, t), c)
            return
        if kind in ("box", "erase", "paint"):
            x, z, y, w, d, h = map(integer, args[:6])
            self.check(x, z, y, w, d, h)
            c = None if kind == "erase" else color(args[6])
            for key in volume(x, z, y, w, d, h):
                # Repainting an already matching sill must not unlock its
                # molded parts and reduce them to ordinary rectangular cells.
                if kind == "paint" and (key not in self.cells or self.cells[key][0] == c):
                    continue
                self.setcell(key, c)
            return
        parts = []
        if kind in RECT:
            x, z, y, w, d, c = map(integer, args)
            h = 3 if kind == "brick" else 1
            c = color(c)
            if (choice := rectangles().get((kind, w, d))) and c in layout_colors(choice[0]):
                parts = [standard(choice[0], x, z, y, c, choice[1], self.section)]
            else:
                self.events["split_rectangles"] += 1
        elif kind == "piece":
            name = args[0]
            x, z, y, c = map(integer, args[1:5])
            dr = direction(args[5] if len(args) > 5 else "F")
            if name == "seatCurve":
                # The entire cushion rests on one plate, so two 2x2 curves
                # can replace a 4x2 without changing its load path or color.
                if c not in layout_colors(NAMED["hood"]) and c in layout_colors(NAMED["curve2"]):
                    dx, dz = (2, 0) if dr in ("F", "B") else (0, 2)
                    self.command("piece", "curve2", x, z, y, c, dr)
                    self.command("piece", "curve2", x + dx, z + dz, y, c, dr)
                    self.events["paired_seat_curves"] += 1
                    return
                name = "hood"
            if name == "diagonal":
                number = "35787"
                parts, w, d, h = diagonal_pair(x, z, y, color(c), dr, self.section, color(args[6]))
            elif name == "centerLens":
                number = NAMED["dot"]
                base = color(args[6]) if len(args) > 6 else 0
                parts, w, d, h = centered_lens(x, z, y, base, dr, self.section, color(c))
            elif name == "broadSlot":
                number = NAMED["halfRoundTile"]
                base = color(args[6]) if len(args) > 6 else 71
                parts, w, d, h = broad_slot(x, z, y, base, dr, self.section, color(c))
            elif name in ("centerDot", "centerSlot"):
                base = color(args[6]) if len(args) > 6 else 0
                if name == "centerSlot":
                    number = NAMED["ovalTile"]
                    parts, w, d, h = centered_slot(x, z, y, base, dr, self.section, color(c))
                else:
                    number = NAMED["dot"]
                    parts, w, d, h = centered_trim("dot", x, z, y, base, dr, self.section, color(c))
            elif name in ("grilleBadge", "deckBadge"):
                printed = "ponyEmblem" if name == "grilleBadge" else "ponyRoundel"
                number = NAMED[printed]
                parts, w, d, h = centered_trim(printed, x, z, y, color(c), dr, self.section)
            else:
                number = NAMED[name]
                w, d, h = dims(number, dr)
                parts = [standard(number, x, z, y, color(c), dr, self.section)]
        elif kind == "lattice":
            from .parts import lattice_panes

            x, z, y = map(integer, args[:3])
            c, tint = map(color, args[3:5])
            dr = direction(args[5] if len(args) > 5 else "F")
            w, d, h = dims("60594", dr)
            frame = standard("60594", x, z, y, c, dr, self.section)
            parts = [frame, *lattice_panes(frame, tint)]
        elif kind == "roofplane":
            from .roof import plane

            x, z, y = map(integer, args[:3])
            dr = direction(args[3])
            d, rows, overhang, angle = map(integer, args[4:8])
            c, roof = map(color, args[8:10])
            w, h = 1, 3
            self.check(x, z, y, w, d, h)
            self.cost += max(0, rows) * d * 3
            if self.cost > 600000:
                raise ValueError("Roof volume limit")
            parts = plane(
                x, z, y, dr, d, rows, overhang, angle, c, roof, integer(args[10]), self.section
            )
        elif kind == "rosette":
            x, z, y = map(integer, args[:3])
            c, inner, heart, petals = map(color, args[3:])
            parts = rosette(x, z, y, c, inner, heart, petals, self.section)
            w, d, h = 4, 4, 5
        elif kind == "face":
            x, z, y = map(integer, args[:3])
            dr = direction(args[3])
            if isinstance(args[4], str) and not args[4].isdigit():
                args = (*args[:4], self.cells.get((x, z, y), (0, ""))[0], *args[4:])
                self.events["inferred_mount_color"] += 1
            c = color(args[4])
            style = args[5]
            a, b, e = list(map(color, args[6:9])) + ([c] * max(0, 9 - len(args)))
            parts = facade(x, z, y, dr, c, style, a, b, e, self.section)
            k = 2 if parts[0].part == "32952" else 1
            w, d, h = (k, 1, 3 if k == 1 else 5) if dr in ("F", "B") else (1, k, 3 if k == 1 else 5)
            if style in ("pull", "plaque", "mirror"):
                width = 4 if style == "plaque" else 2
                w, d = (width, 1) if dr in ("F", "B") else (1, width)
            elif style in ("slenderFlare", "layeredFlare"):
                w, d, h = 1, 4, 1
            elif style == "offsetFlare":
                w, d, h = 1, 6, 5
            elif style == "closeFlare":
                w, d, h = 1, 6, 3
            elif style in ("archLip", "archPair", "wheelFlare", "archFlare", "archCurve"):
                w, d, h = (1, 4, 3) if style in ("archLip", "archPair", "wheelFlare") else (1, 2, 5)
            elif style in ("valance", "printedValance"):
                w, d, h = 8, 1, 5
            elif style == "aeroMirror":
                w, d, h = 1, 1, 6
            elif style == "bumperGuard":
                w, d, h = 1, 1, 5
            elif style in ("lampBar", "letteredBar"):
                w, d, h = 10, 1, 3
            elif style == "rakedLens":
                w, d, h = 3, 1, 4
            elif style == "throat":
                w, d, h = 1, 1, 5
            elif style == "insetEye":
                w, d, h = 2, 2, 12
            elif style == "flushEye":
                w, d, h = 1, 4, 10
            elif style == "framedEye":
                w, d, h = 1, 6, 15
        elif kind == "mount":
            from .jig import panel

            x, z, y = map(integer, args[:3])
            dr = (
                args[3]
                if args[3] in ("U", "D", "J", "S", "E", "H", "C", "T", "P", "Q")
                else direction(args[3])
            )
            c = color(args[4])
            angle = args[5] if dr == "D" else integer(args[5])
            if abs(angle) > 180:
                raise ValueError("Panel angle must be in degrees between -180 and 180")
            sub = Plan(args[-1])
            self.cost += sub.cost
            if self.cost > 600000:
                raise ValueError("Panel volume limit")
            assembly, _ = sub.compile()
            if len(args) == 8 and self.repair_loads and 2 <= len(assembly) <= 300:
                # Course bonding operates on horizontal layers in the local frame.
                from .bond import reinforce

                changes = []
                assembly, _, _, _ = reinforce(assembly, changes, passes=2)
                if changes:
                    self.events["bond moving load before rotation"] += len(changes)
            if len(assembly) > 1000:
                raise ValueError("Panel part limit")
            parts, w, d, h = panel(x, z, y, dr, c, angle, assembly, self.section)
            if len(args) == 8:
                from .bearing_plan import transplant

                if len(self.bearings) >= 12 or not assembly:
                    raise ValueError("Expected up to 12 loaded bearings")
                key = args[6]
                count = len(parts) - len(assembly)
                parts = transplant(key, parts, count)
                self.bearings.append(
                    (
                        key,
                        self.section,
                        parts[2:count] if dr in ("F", "B", "L", "R") else parts[:count],
                    )
                )
        elif kind == "wheel":
            x, z, y = map(integer, args[:3])
            c = 0
            offset = integer(args[6]) if len(args) > 6 else 0
            w, d, h = (2, 2, 5) if offset else (1, 2, 3)
            parts = wheel(
                x,
                z,
                y,
                direction(args[3]),
                color(args[4] if len(args) > 4 else 179),
                self.section,
                integer(args[5]) if len(args) > 5 else 0,
                offset,
                str(integer(args[7])) if len(args) > 7 else None,
                plain_axle=len(args) > 8 and args[8] == "plain",
            )
        else:
            raise ValueError("Unknown operation")
        self.check(x, z, y, w, d, h)
        stamp = len(self.requests)
        self.requests.append((kind, args))
        keys = list(volume(x, z, y, w, d, h))
        if kind == "roofplane":
            occupied = {
                int((p.xyz[2] - 10) / 20) + j for p in parts if p.part == "3937" for j in range(2)
            }
            keys = [k for k in keys if k[1] in occupied]
        if kind == "mount" and dr == "C":
            keys = [k for k in keys if k[0] - x in (0, 1, 8, 9)]
        if kind == "piece" and number in ("48092", "27507"):
            # Leave the clear 2 by 2 corner inside the four-stud arc.
            ox, _, oz = parts[0].xyz
            keys = [k for k in keys if max(abs(20 * k[0] - ox), abs(20 * k[1] - oz)) > 30]
        if kind == "piece" and number in ("13547", "32803", "24201"):
            # Reserve up to each stud plane on the stepped top of the inverted curve.
            p = parts[0]
            plane = profile(number).studs[:, :3] @ p.matrix.T + p.xyz
            top = {(round(a / 20), round(b / 20)): round(-t / 8) for a, t, b in plane}
            keys = [k for k in keys if k[2] < top[k[:2]]]
        if kind == "piece" and (number in RECESSES or number in FAIRINGS):
            # Leave room under each raised mounting row. Reserve the full
            # height of an overhang with no underside attachment point.
            p = parts[0]
            plane = (profile(number).sockets @ p.matrix.T) + p.xyz
            bottom = {(round(a / 20), round(b / 20)): round(-t / 8) for a, t, b in plane}
            keys = [k for k in keys if k[2] >= bottom.get(k[:2], y)]
        for key in keys:
            self.setcell(key, c)
            if parts:
                self.where[key] = stamp
        if parts:
            self.fixed[stamp] = (parts, keys, kind)
            # A jumper has its own requested base color, distinct from
            # the insert. Compare like for like on two-color mounts.
            anchor = (
                base
                if kind == "piece" and name in ("centerDot", "centerSlot", "broadSlot", "centerLens")
                else c
            )
            if parts[0].color != anchor:
                self.events["recolored_anchors"] += 1

    def compile(self, mode=0, drop=None):
        unlocked = set(drop or ())
        parts = []
        fixed_cells = set()
        sources = []
        material = self.cells.copy()
        smooth = self.finish in ("smooth", "contour")
        for idx, (pieces, keys, kind) in self.fixed.items():
            if idx in unlocked:
                continue
            if mode and kind in RECT and kind != "tile":
                continue
            if mode and kind == "tile" and any((a, b, t + 1) in material for a, b, t in keys):
                continue
            if mode and kind == "wheel" and pieces[1].part == "3749":
                x, z, y, dr = self.requests[idx][1][:4]
                side = -1 if dr == "L" else 1
                for delta in (1, 2):
                    for key in volume(
                        int(x) + side * delta, int(z) - 1, max(0, int(y) - 2), 1, 4, 8
                    ):
                        if key in material:
                            material.pop(key)
                            if key in self.where:
                                unlocked.add(self.where[key])
        # Preserve specialty panels as atomic groups, never shear a bearing.
        for idx, (pieces, keys, kind) in self.fixed.items():
            if idx in unlocked or (mode and kind in ("plate", "brick")):
                continue
            if mode and kind == "tile" and any((a, b, t + 1) in material for a, b, t in keys):
                continue
            if not all(k in material for k in keys):
                continue
            fixed_cells.update(keys)
            parts.extend(pieces)
            sources.extend([idx] * len(pieces))
        remaining = {k: v for k, v in material.items() if k not in fixed_cells}
        if self.finish == "contour" and mode < 2:
            from .surface import contours

            curved = contours(remaining, material)
            parts.extend(curved)
            sources.extend([None] * len(curved))
        packed = pack(remaining, material, smooth, mode)
        parts.extend(packed)
        sources.extend([None] * len(packed))
        from .brickwith import assemble

        parts, sources = assemble(parts, sources)
        if len(parts) > 8000:
            raise ValueError("Part count exceeds 8000. Reduce scale.")
        return parts, sources


@lru_cache(maxsize=512)
def choices(c, tiling):
    result = []
    for (k, w, d), (number, dr) in rectangles().items():
        if k == "tile" and not tiling:
            continue
        if c not in layout_colors(number):
            continue
        h = profile(number).height
        result.append((w, d, h, k, number, dr))
    return sorted(
        result, key=lambda x: (x[0] * x[1] * x[2], x[3] == "tile", min(x[0], x[1])), reverse=True
    )


def pack(remaining, grid, smooth, mode):
    """Pack on alternating diagonals, favor wide ties that straddle existing seams."""
    out = []
    placed = {}

    def order(xzy):
        x, z, y = xzy
        return y, z if (y + mode) % 4 < 2 else -z, x if (y + mode) % 2 else -x

    for key in sorted(remaining, key=order):
        entry = remaining.get(key)
        if entry is None:
            continue
        c, section = entry
        x, z, y = key
        sx = 1 if (y + mode) % 2 else -1
        sz = 1 if (y + mode) % 4 < 2 else -1
        best = None
        high = -1
        exposed = smooth and (x, z, y + 1) not in grid
        # Several colors are stocked in larger bricks or tiles but have no
        # 1x1 plate. Try the requested stock before falling back for a gap.
        options = choices(c, exposed)
        exact = len(options)
        if c not in layout_colors("3024"):
            options = options + choices(match("3024", c), exposed)
        for index, (w, d, h, k, number, dr) in enumerate(options):
            if index == exact:
                if best:
                    break
                c = match("3024", c)
            score = w * d * h
            if score * 1.7 < high:
                continue
            a = x if sx == 1 else x - w + 1
            b = z if sz == 1 else z - d + 1
            far = (x + sx * (w - 1), z + sz * (d - 1), y + h - 1)
            if remaining.get(far, (None,))[0] != entry[0]:
                continue
            if not all(remaining.get(t, (None,))[0] == entry[0] for t in volume(a, b, y, w, d, h)):
                continue
            if k == "tile" and any(t in grid for t in volume(a, b, y + 1, w, d, 1)):
                continue
            below = {placed.get(t) for t in volume(a, b, y - 1, w, d, 1)} - {None}
            score *= (
                1
                + 0.10 * min(len(below), 3)
                + 0.065 * (min(w, d) > 1)
                + 0.20 * (k == "tile")
                + 0.03 * ((w > d) == ((y + mode) % 2 == 0))
            )
            if score > high:
                high = score
                best = (number, a, b, w, d, h, dr)
        if not best:
            raise ValueError("No legal rectangular parts")
        number, a, b, w, d, h, dr = best
        out.append(standard(number, a, b, y, c, dr, section))
        for t in volume(a, b, y, w, d, h):
            del remaining[t]
            placed[t] = len(out)
        if len(out) > 8000:
            raise ValueError("Packed part count over 8000")
    return out
