"""Place removable bodywork on measured upward-facing studs of a complete car."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json

import numpy as np

from ..kit import yaw_matrix
from .full_vehicle import VEHICLES
from .importer import read_file

# Local LDraw coordinates relative to the seat on the donor. X runs across the car.
ACCESSORIES = {
    "race wing": (("3024", 0, 0, -8), ("3623", 0, 0, -16), ("63864", 0, 0, -24)),
    "warning light bar": (("3623", 0, 0, -8), ("98138", 57, -20, -16),
                          ("3070b", 0, 0, -16), ("98138", 57, 20, -16)),
    "vented intake": (("3023b", 0, 10, -8), ("2412b", 72, 10, -16)),
    "equipment box": (("3023b", 0, 10, -8), ("3004", 72, 10, -32), ("3069b", 71, 10, -40)),
}


@dataclass(frozen=True)
class Fitting:
    kind: str
    support: int
    section: str
    origin: np.ndarray
    frame: np.ndarray
    adapter: str | None
    remove_trim: int | None
    jumper: int = 0

    def describe(self):
        text = f"{self.kind} | support {self.support} | {self.section} | XYZ {self.origin.round(1).tolist()}"
        if self.jumper:
            text += " | centered on a half-stud jumper"
        if self.adapter:
            text += f" | replaces its surface tile with {self.adapter}"
        if self.remove_trim is not None:
            text += f" | replaces existing trim {self.remove_trim}"
        return text

    def apply(self, source, plan):
        """Expand the selected fitting into ordinary edits before checking the physical result."""
        if self.support in source.removals(plan):
            raise ValueError("The selected support was removed")
        additions = list(plan.get("add", []))
        removed = list(plan["remove_ids"])
        if self.remove_trim is not None and self.remove_trim not in removed:
            removed.append(self.remove_trim)
        if self.adapter:
            old = source.rows[self.support]
            paint = plan.get("colors")
            if not isinstance(paint, dict):
                raise ValueError("Expected a color map")
            color = paint.get(str(old.color), old.color)
            additions.append(dict(part=self.adapter, c=color, xyz=list(old.position), mat=list(old.matrix)))
            removed.append(self.support)
        base = self.origin
        if self.jumper:
            base = self.origin + self.frame @ (self.jumper, -8, 0)
            additions.append(dict(part="15573", c=0, xyz=base.tolist(), mat=self.frame.ravel().tolist()))
        for part, color, x, y in ACCESSORIES[self.kind]:
            position = base + self.frame @ (x, y, 0)
            additions.append(dict(part=part, c=color, xyz=position.tolist(), mat=self.frame.ravel().tolist()))
        return {**plan, "remove_ids": removed, "add": additions}


@dataclass(frozen=True)
class BodyKit:
    """A measured conversion assembled in the local frame of a registered donor part."""

    kind: str
    description: str
    anchor: int
    assembly: str
    replace_ids: list[int]
    colors: dict[str, int]

    def describe(self):
        return f"{self.kind} | {self.description} Select this ID for the complete conversion."

    def apply(self, source, plan):
        model = read_file((VEHICLES / "bodywork" / self.assembly).read_text(encoding="utf-8"))
        if model is None or len(model.sections) != 1:
            raise ValueError("A body kit must contain one LDraw assembly")
        anchor = source.rows[self.anchor]
        frame = np.reshape(anchor.matrix, (3, 3))
        additions = []
        for color, xyz, transform, part in model.sections[model.first].lines:
            additions.append(dict(part=part.removesuffix(".dat"), c=color,
                                  xyz=(anchor.position + frame @ xyz).tolist(),
                                  mat=(frame @ np.reshape(transform, (3, 3))).ravel().tolist()))
        return {**plan, "colors": {**self.colors, **plan["colors"]},
                "remove_ids": sorted(set(self.replace_ids).union(plan["remove_ids"])),
                "add": additions + plan.get("add", [])}


@lru_cache(maxsize=1)
def _catalog():
    return json.loads((VEHICLES / "car-fittings.json").read_text(encoding="utf-8"))


def workshop_options(source, bench):
    """Resolve catalog anchors in the installed part's frame, including cars with pitched chassis."""
    key = source.example.set_id
    entry = _catalog().get(key)
    if not entry:
        return {}
    if sha256((VEHICLES / (key + ".mpd")).read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError("Fitting measurements refer to a different donor revision")
    result = {}
    for index, option in enumerate(entry["options"]):
        if "assembly" in option:
            result[str(index)] = BodyKit(**option)
            continue
        support = option["support"]
        row = source.rows[support]
        adapter = option.get("adapter")
        shape = bench.shapes.get(adapter or row.part)
        local = option["stud"]
        if not any(np.allclose(s[:3], local, atol=1e-4) and s[4] < -.99 for s in shape.studs):
            raise ValueError("The catalog fitting has no stud at its measured location")
        turn = np.reshape(row.matrix, (3, 3))
        result[str(index)] = Fitting(option["kind"], support, row.module, turn @ local + row.position,
                                     turn @ np.reshape(yaw_matrix(option["yaw"]), (3, 3)), adapter,
                                     option.get("remove_trim"), option.get("jumper", 0))
    return result


def seating_feedback(build, bench):
    """Show actual underside heights and nearby retained studs when freeform bodywork fails."""
    studs = []
    added = []
    for i, p in enumerate(build.placements):
        shape = bench.shapes.get(p.part)
        frame = np.reshape(p.matrix, (3, 3))
        if p.module == "added trim":
            if frame[1, 1] > .93:
                added.append((p, shape, frame))
            continue
        for stud in shape.studs:
            if (frame @ stud[3:])[1] < -.93:
                studs.append((i, frame @ stud[:3] + p.position))
    lines = []
    for p, shape, frame in added[:12]:
        offsets = []
        for i, point in studs:
            rel = frame.T @ (point - p.position)
            if shape.lo[0] < rel[0] < shape.hi[0] and shape.lo[2] < rel[2] < shape.hi[2]:
                distance = rel[1] - shape.hi[1]
                if abs(distance) <= 48:
                    offsets.append((abs(distance), i, distance))
        if offsets:
            _, support, distance = min(offsets)
            position = (p.position + frame[:, 1] * distance).round(5).tolist()
            lines.append(f"{p.part} at {list(map(float, p.position))} has local underside Y={shape.hi[1]:g}. "
                         f"XYZ {position} puts that underside on the measured stud plane of retained output "
                         f"piece {support}. Check horizontal socket alignment and clearance before using it.")
    return "\n".join(lines)
