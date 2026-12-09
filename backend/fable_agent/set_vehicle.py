"""Lay out a rolling chassis from a finite inventory for a car with a specified width."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .detail_seating import draft_script
from .kit import Kit, yaw_matrix

# 56890 explicitly lists 6014b as a compatible rim. Its centre is 5 LDU outboard
# of the rim (official set 4433). 32828 has a 4 LDU radius bar ending 30 LDU from
# its stud. Its last 8 LDU fit the notched cylindrical bore of the rim.
MOUNT, RIM, TYRE = "32828", "6014b", "56890"
MEASUREMENT = r"(\d{1,4}(?:\.\d{1,3})?)[ -]*(cm|mm|studs?)"
WIDTH = re.compile(rf"(?<![.\d-]){MEASUREMENT}[ -]*(?:wide|in width)\b", re.I)
WIDTH_OF = re.compile(rf"\bwidth(?: of)?\s+{MEASUREMENT}\b", re.I)
FOUR_WHEELS = re.compile(r"\b(cars?|trucks?|buggy|buggies|jeeps?|pickups?|crawlers?|rovers?|suvs?)\b", re.I)


@dataclass(frozen=True)
class SetChassis:
    script: str
    brief: str
    width: int


def vehicle_subject(query: str) -> str:
    """Keep the vehicle name when the title generator shortens the prompt to a few words."""
    return " ".join(WIDTH.sub("", WIDTH_OF.sub("", query)).split())


def requested_width(query):
    match = WIDTH.search(query) or WIDTH_OF.search(query)
    if not match or not FOUR_WHEELS.search(query) or re.search(r"\b(?:tracked|half[ -]track|six[ -]wheeled)\b", query, re.I):
        return None
    value, unit = match.groups()
    studs = float(value) / {"cm": 0.8, "mm": 8}.get(unit.lower(), 1)
    return round(studs) if 12 <= studs <= 32 and abs(round(studs) - studs) < 0.001 else None


class MissingStock(Exception):
    pass


def set_chassis(bench, width, max_parts=None):
    """Two outrigger pairs carry a continuous studded deck. Every seam has an underside splice."""
    palette = bench.palette
    counts = Counter({(part, color): palette.quantity_limit(part, color) or 0
                      for part in palette.part_ids() for color in palette.colors_for(part)})
    if any(sum(counts[part, c] for c in palette.colors_for(part)) < 4 for part in (MOUNT, RIM, TYRE)):
        return None
    guard_parts = ("3005", "87580", "98282")
    guards_available = all(sum(counts[p, c] for c in palette.colors_for(p)) >= 4 for p in guard_parts)
    layouts = [(deck, rail, guarded) for deck, rail in ((8, 4), (8, 2), (8, 0), (6, 0))
               for guarded in ((True, False) if guards_available else (False,))]
    for deck_width, shoulder, guarded in layouts:
        try:
            frame, brief = _frame(bench, counts.copy(), width, deck_width, shoulder, guarded)
        except MissingStock:
            continue
        if max_parts and len(frame.placements) >= max_parts:
            continue
        report = bench.checker.check(frame)
        if report.ok and abs(report.bounds[3] - report.bounds[0] - width * 20) < 0.01:
            return SetChassis(draft_script(frame), brief, width)
    return None


def _frame(bench, counts, width, center, shoulder, guarded):
    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder, finite_inventory=True)
    plates = bench.finder.basic_alternatives("plate")
    track = width - 4  # outer tyres extend two studs beyond each end of the studded frame
    deck = center + 2 * shoulder
    left = (track - deck) // 2
    if left < 0:
        raise MissingStock

    def take(parts):
        lots = [(counts[p, c], p, c) for p in parts for c in bench.palette.colors_for(p) if counts[p, c]]
        if not lots:
            raise MissingStock
        _, part, color = max(lots)
        counts[part, color] -= 1
        return part, color

    def plate(x, y, z, sizes):
        for wide, deep in sizes:
            try:
                part, color = take(plates.get(tuple(sorted((wide, deep))), ()))
            except MissingStock:
                continue
            rot = 0 if round(kit.part(part).w) == wide else 90
            kit.place(part, color, x, y, z, rot=rot)
            return deep
        raise MissingStock

    kit.module("Chassis deck")
    length = ((width + 3) // 4) * 4
    lanes = [(left + shoulder, center)]
    if shoulder:
        lanes.extend(((left, shoulder), (left + shoulder + center, shoulder)))
    for x, lane_width in lanes:
        z = 0
        while z < length:
            if z:
                # The splice straddles the seam. Both halves have a stud above.
                plate(x + lane_width // 2 - 1, 4, z - 1, [(2, 2), (1, 2), (2, 3), (1, 3)])
            remaining = length - z
            sizes = [(lane_width, depth) for depth in (6, 8, 12, 10, 4)
                     if depth == remaining or depth <= remaining - 4]
            z += plate(x, 5, z, sizes)
    for station in (1, length - 3):
        kit.module("Axle and outriggers")
        for right in (False, True):
            # Allow room between the outriggers for the splice under each deck seam.
            for reach in range(track // 2, max(left, track - deck - left), -1):
                try:
                    plate(track - reach if right else 0, 4, station, [(reach, 2), (reach, 1)])
                    break
                except MissingStock:
                    continue
            else:
                raise MissingStock
            x = (track - 1 if right else 0) * 20 + 10
            z = station * 20 + 10
            turn = 0 if right else 180
            holder = kit.place_ldu(*take([MOUNT]), (x, -32, z), yaw_matrix(turn))
            wheel = kit.attach(*take([RIM]), holder, (30, 2, 0), yaw_matrix(270), "bar in rim bore")
            kit.attach(*take([TYRE]), wheel, (0, 0, -5), None, "balloon tyre on rim")
            if guarded:
                # A centered jumper shifts the arch half a stud on both axes. The riser
                # keeps the jumper itself clear of the tyre, even at its widest section.
                side = 1 if right else -1
                kit.place_ldu(*take(["3005"]), (x, -64, z))
                kit.place_ldu(*take(["87580"]), (x + 10 * side, -72, z + 10))
                kit.place_ldu(*take(["98282"]), (x + 20 * side, -96, z), yaw_matrix(270 if right else 90))
    return kit.build, _body_brief(bench, counts, width, left, deck, length, guarded)


def _body_brief(bench, counts, width, left, deck, length, guarded):
    brief = (f"The loaded rolling chassis was computed from this set. It measures {width} studs across the "
             f"tyres. Its flat deck has exposed studs at y=6 over x={left}..{left + deck - 1}, z=0..{length - 1} "
             "(inclusive). Front is z=0. Keep the wheel and deck script. Append a newly designed three-dimensional "
             "body in the requested style, with a shaped nose and lights, a raised cabin, glazing, rear bodywork and "
             "fenders. Extend the body sideways on bonded plates where appropriate. Use the existing floor studs. "
             "Center the grille, hood and cab across the width. Build a substantial hood and rear "
             "body over the deck, with continuous shoulders on both sides. Keep the cabin in proportion to "
             "the tyres. Follow the requested colors. Otherwise select a coherent body color and put "
             "mismatched plates inside. A bare chassis is unfinished. Add the body with "
             "stack_on_studs(part, colors, x, z, rot=0, facing=None). "
             "This uses a remaining copy and seats it on an exposed stud at the actual height. It returns None "
             "if the footprint has no seat or the lot is exhausted. colors may be a ranked list, or None for "
             "any available color. Use a ranked list of body colors for hidden plates. Assemble from the "
             "bottom up, place paired features at mirrored footprints, and bridge your cabin uprights last. "
             "Use patch to append new calls after the last chassis line. Inspect the resulting model.")
    if guarded:
        brief += " Four verified mudguards are already centered above the tyres. Join the bodywork to their inboard sides."
    fittings, structural = [], []
    for entry in bench.finder.entries():
        if not re.search(r"windscreen|steering|mudguard|slope|^brick +[1234] x|^plate +[1246] x", entry.description, re.I):
            continue
        available = ", ".join(f"{c}:{counts[entry.part_id, c]}" for c in bench.palette.colors_for(entry.part_id)
                              if counts[entry.part_id, c])
        if available:
            rows = fittings if re.search(r"windscreen|steering|mudguard", entry.description, re.I) else structural
            rows.append(f"{entry.part_id} {entry.description.strip()} [{available}]")
    rows = (fittings + structural)[:120]
    return brief + "\nRemaining body stock (color:quantity). Use parts_left for other lots.\n" + "\n".join(rows)
