"""Mechanical fixes made to a build before it is checked.

These mistakes cost a model a whole turn although fixing them takes no judgment:

* a plain brick, plate or tile that runs into another part, usually because two sections of the
  script claim the same cells. The plain part is cut back to the cells that are free;
* a part that is not stocked at all. It is replaced by the same mould under another number, or
  by a stocked part that measures the same, when there is one;
* a part asked for in a color it is not sold in. It gets the closest color it is sold in;
* a glazing pane placed at a known approximation of its frame seat.

Pip can use a spare of the same mold and transparency for an overdrawn lot in a finite
inventory. The repaired build goes through the normal checker before publication.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from math import dist

from .catalog import PartFinder
from .checks import OVERLAP_TOLERANCE, colliding_pairs, hash_boxes, world_boxes
from .kit import KIND_HEIGHT, Build, Kit, KitError, Placement
from .ldraw import LDrawError, LDrawLibrary
from .material import MaterialReview
from .palette import Palette, nearest_color
from .seats import seat
from .shape import PLATE, STUD, ShapeLibrary
from .stock import StockedParts

MAX_PASSES = 3
GLAZING_PARTS = ("57895", "60603")
GLAZING_REPAIR_DISTANCE = 4.0  # LDU, covers the old inset approximation


@dataclass
class Repairs:
    """What was changed, in words the model and the customer's record can use."""

    recolored: Counter = field(default_factory=Counter)  # (part, from color, to color) -> parts
    inventory_swaps: Counter = field(default_factory=Counter)  # (part, requested color, spare color)
    trimmed: Counter = field(default_factory=Counter)  # module -> plain parts cut back
    removed: Counter = field(default_factory=Counter)  # module -> plain parts wholly inside another part
    seated_glazing: int = 0
    restocked: Counter = field(default_factory=Counter)  # (part, stocked part used instead) -> parts

    def __bool__(self) -> bool:
        return bool(self.recolored or self.inventory_swaps or self.trimmed or self.removed
                    or self.restocked or self.seated_glazing)

    def notes(self, color_names: dict[int, str]) -> list[str]:
        notes = []
        cut, gone = sum(self.trimmed.values()), sum(self.removed.values())
        if cut or gone:
            where = Counter(self.trimmed) + Counter(self.removed)
            listed = ", ".join(f"{module} {count}" for module, count in where.most_common(6))
            notes.append(f"Automatic repair: {cut + gone} plain part(s) overlapped another part and were cut back "
                         f"to the free cells ({gone} had no free cell and were removed). By module: {listed}. "
                         "Look at those places in the pictures.")
        for (part, stocked), count in sorted(self.restocked.items()):
            notes.append(f"Automatic repair: {count} part(s) {part} are not stocked and were replaced by {stocked}, "
                         "which measures the same.")
        for (part, old, new), count in sorted(self.recolored.items()):
            notes.append(f"Automatic repair: {part} does not come in {color_names.get(old, old)}; {count} placed in "
                         f"{color_names.get(new, new)} instead.")
        for (part, old, new), count in sorted(self.inventory_swaps.items()):
            notes.append(f"Inventory repair: used {count} spare {part} in {color_names.get(new, new)} "
                         f"after the {color_names.get(old, old)} supply ran out.")
        if self.seated_glazing:
            notes.append(f"Automatic repair: seated {self.seated_glazing} glazing pane(s) in their frames.")
        return notes


class BuildRepairer:
    def __init__(self, library: LDrawLibrary, shapes: ShapeLibrary, palette: Palette, finder: PartFinder, *,
                 require_material: bool = False, limited_inventory: bool = False, protected_colors: Iterable[int] = ()):
        self._protected_colors = frozenset(protected_colors)
        self._limited_inventory = limited_inventory
        self._library = library
        self._shapes = shapes
        self._palette = palette
        self._finder = finder
        self._material = MaterialReview(library, shapes) if require_material else None
        self._plain: dict[str, str] | None = None
        self._stock = StockedParts(library, shapes, palette)

    def repair(self, build: Build) -> tuple[Build, Repairs]:
        repairs = Repairs()
        build = self._restock(build, repairs)
        build = self._recolor(build, repairs)
        if self._material is not None and build.guide is None:
            build = self._seat_glazing(build, repairs)
        for _ in range(MAX_PASSES):
            build, changed = self._trim(build, repairs)
            if not changed:
                break
        if self._limited_inventory and not build.guide:
            build = self._use_spare_colors(build, repairs)
        return build, repairs

    @staticmethod
    def _seat_glazing(build: Build, repairs: Repairs) -> Build:
        panes = [(i, p) for i, p in enumerate(build.placements) if p.part in GLAZING_PARTS]
        if not panes:
            return build
        seats = defaultdict(list)
        for frame in build.placements:
            for pane_id in GLAZING_PARTS:
                offset = seat(frame.part, pane_id)
                if offset is None:
                    continue
                position = tuple(origin + sum(frame.matrix[3 * row + col] * offset[col] for col in range(3))
                                 for row, origin in enumerate(frame.position))
                # Before 60598 had a seat, inset() centered 60603 at local (0, 10, 0).
                legacy = None
                if (frame.part, pane_id) == ("60598", "60603"):
                    legacy = tuple(origin + 10 * frame.matrix[3 * row + 1]
                                   for row, origin in enumerate(frame.position))
                seats[frame.module, frame.matrix, pane_id].append((position, legacy))

        claims = defaultdict(list)
        for index, pane in panes:
            nearby = [position for position, legacy in seats.get((pane.module, pane.matrix, pane.part), ())
                      if dist(pane.position, position) <= GLAZING_REPAIR_DISTANCE
                      or (legacy is not None and dist(pane.position, legacy) < 1e-6)]
            # Include already seated panes and ambiguous matches so no repair can double-book their seats.
            for position in nearby:
                claims[pane.module, pane.matrix, position].append((index, pane, len(nearby)))

        placements = list(build.placements)
        for (_, _, position), occupants in claims.items():
            if len(occupants) == 1:
                index, pane, nearby_count = occupants[0]
                if nearby_count == 1 and dist(pane.position, position) > 1e-6:
                    placements[index] = replace(pane, position=position)
                    repairs.seated_glazing += 1
        return replace(build, placements=placements) if repairs.seated_glazing else build

    # ----- parts ----------------------------------------------------------

    def _restock(self, build: Build, repairs: Repairs) -> Build:
        """Swap each part the catalog stocks in no color for the most similar part it does stock.

        A part with no safe stand-in is left as it is, so the report still names it.
        """
        placements = []
        for placement in build.placements:
            if not self._palette.colors_for(placement.part):
                stocked = self._stock.find(placement.part) or self._stock.similar(placement.part)
                if stocked is not None and stocked != placement.part:
                    repairs.restocked[(placement.part, stocked)] += 1
                    position, matrix = self._stock.placed(placement.part, stocked, placement.position, placement.matrix)
                    placement = replace(placement, part=stocked, position=position, matrix=matrix)
            placements.append(placement)
        return replace(build, placements=placements)

    # ----- colors ---------------------------------------------------------

    def _recolor(self, build: Build, repairs: Repairs) -> Build:
        placements = []
        for placement in build.placements:
            if not self._palette.allows(placement.part, placement.color):
                closest = nearest_color(self._library, self._palette, placement.part, placement.color)
                if closest is not None and closest != placement.color:
                    repairs.recolored[(placement.part, placement.color, closest)] += 1
                    placement = replace(placement, color=closest)
            placements.append(placement)
        return replace(build, placements=placements)

    def _use_spare_colors(self, build: Build, repairs: Repairs) -> Build:
        """Reserve all requested lots first. Only substitute excess units with the same mold and opacity."""
        used = Counter((p.part, p.color) for p in build.placements)
        colors = self._library.colors()
        design_colors = {p.color for p in build.placements}
        pieces = list(build.placements)
        for i in reversed(range(len(pieces))):
            p = pieces[i]
            limit = self._palette.quantity_limit(p.part, p.color)
            if (limit is None or used[p.part, p.color] <= limit or
                    p.color not in colors or p.color in self._protected_colors):
                continue
            spares = []
            for c in self._palette.colors_for(p.part):
                if c not in design_colors or c not in colors or c in self._protected_colors:
                    continue
                if colors[c].transparent != colors[p.color].transparent:
                    continue
                available = self._palette.quantity_limit(p.part, c)
                if available is not None and used[p.part, c] < available:
                    spares.append(c)
            closest = nearest_color(self._library, self._palette, p.part, p.color, candidates=spares)
            if closest is not None:
                pieces[i] = replace(p, color=closest)
                used[p.part, p.color] -= 1
                used[p.part, closest] += 1
                repairs.inventory_swaps[p.part, p.color, closest] += 1
        return replace(build, placements=pieces)

    # ----- overlaps -------------------------------------------------------

    def _plain_kind(self, part_id: str) -> str | None:
        if self._plain is None:
            self._plain = {part: kind for kind in KIND_HEIGHT
                           for parts in self._finder.basic_alternatives(kind).values() for part in parts}
        return self._plain.get(part_id)

    def _can_give_way(self, placement: Placement) -> bool:
        """A plain part standing upright. One built sideways was placed with care and is left alone."""
        return self._plain_kind(placement.part) is not None and placement.matrix[4] > 0.999

    def _boxes(self, build: Build) -> dict[int, list]:
        boxes = {}
        for index, placement in enumerate(build.placements):
            if all(min(abs(v), abs(abs(v) - 1)) < 1e-6 for v in placement.matrix):
                try:
                    boxes[index] = world_boxes(self._shapes.get(placement.part), placement)
                except LDrawError:
                    continue
        return boxes

    def _trim(self, build: Build, repairs: Repairs) -> tuple[Build, bool]:
        placements = build.placements
        boxes = self._boxes(build)
        protected = {part for pair in build.required_joints for part in pair}
        makes_room: dict[int, set[int]] = {}
        candidates = colliding_pairs(placements, boxes, hash_boxes(boxes))
        if self._material and candidates:
            confirmed = {tuple(sorted(pair)) for pair in self._material.collisions(placements)}
            candidates = [pair for pair in candidates if pair in confirmed]
        for first, second in candidates:
            if placements[first].allow_overlap or placements[second].allow_overlap:
                continue
            # The later of two plain parts gives way; a shaped part never does.
            if second not in protected and self._can_give_way(placements[second]):
                makes_room.setdefault(second, set()).add(first)
            elif first not in protected and self._can_give_way(placements[first]):
                makes_room.setdefault(first, set()).add(second)
        if not makes_room:
            return build, False

        replaced: dict[int, list[Placement]] = {}
        for index, others in makes_room.items():
            pieces = self._cut_back(placements[index], boxes[index],
                                    [box for other in others for box in boxes[other]])
            if pieces is not None:
                replaced[index] = pieces
                (repairs.trimmed if pieces else repairs.removed)[placements[index].module] += 1
        if not replaced:
            return build, False
        result, moved = [], {}
        for index, placement in enumerate(placements):
            if index in replaced:
                result += replaced[index]
            else:
                moved[index] = len(result)
                result.append(placement)
        links = [(moved[a], moved[b], note) for a, b, note in build.links if a in moved and b in moved]
        required = {(moved[a], moved[b]) for a, b in build.required_joints}
        return replace(build, placements=result, links=links, required_joints=required), True

    def _cut_back(self, placement: Placement, own: list, blockers: list) -> list[Placement] | None:
        """The plain parts that cover what is left of ``placement``; None when it cannot be cut."""
        lo = [min(box[axis] for box in own) for axis in range(3)]
        hi = [max(box[axis + 3] for box in own) for axis in range(3)]
        cells = {(x, z) for x in range(round(lo[0] / STUD), round(hi[0] / STUD))
                 for z in range(round(lo[2] / STUD), round(hi[2] / STUD))}
        taken = set()
        for box in blockers:
            if min(hi[1], box[4]) - max(lo[1], box[1]) <= OVERLAP_TOLERANCE:
                continue
            taken |= {(x, z) for x in range(int((box[0] + OVERLAP_TOLERANCE) // STUD),
                                            int((box[3] - OVERLAP_TOLERANCE) // STUD) + 1)
                      for z in range(int((box[2] + OVERLAP_TOLERANCE) // STUD),
                                     int((box[5] - OVERLAP_TOLERANCE) // STUD) + 1)}
        free = cells - taken
        if free == cells:
            return None  # the overlap is not on the stud grid; leave it for the model
        if not free:
            return []
        kit = Kit(self._library, self._shapes, self._palette, self._finder)
        try:
            kit.fill(free, -hi[1] / PLATE, placement.color, self._plain_kind(placement.part), bond=False)
        except KitError:
            return None
        return [replace(piece, module=placement.module, step=placement.step) for piece in kit.build.placements]
