"""Compare flattened, repaired Pip models before accepting a requested edit."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


def placements(model: Path) -> Counter:
    return placement_counts(model.read_text(encoding="utf-8"))


def placement_counts(model: str) -> Counter:
    result = Counter()
    from src.utils.pip_source_model import flat_view
    for line in flat_view(model).splitlines():
        fields = line.split()
        if fields[:1] == ["1"]:
            transform = tuple(round(float(value), 4) for value in fields[2:14])
            result[(fields[14].lower(), transform, int(fields[1]))] += 1
    return result


@dataclass
class EditDelta:
    removed: Counter
    added: Counter

    @classmethod
    def compare(cls, before: Counter, after: Counter):
        return cls(before - after, after - before)

    def geometry_changed(self) -> bool:
        geometry = Counter()
        for changes, sign in ((self.removed, -1), (self.added, 1)):
            for (part, transform, _color), count in changes.items():
                geometry[part, transform] += sign * count
        return any(geometry.values())

    def description(self) -> str:
        if not self.added and not self.removed:
            return "Every part, color, position and orientation matches the starting model."
        if not self.geometry_changed():
            return "Only colors changed. Every part, position and orientation matches the starting model."
        return f"Removed or moved {self.removed.total()} placements; added or moved {self.added.total()}."

    def evidence(self) -> str:
        lines = [self.description()]
        for label, changes in (("Before", self.removed), ("After", self.added)):
            parts = Counter()
            for (part, _transform, color), count in changes.items():
                parts[part, color] += count
            examples = ", ".join(f"{count} × {part} (color {color})"
                                 for (part, color), count in parts.most_common(12))
            lines.append(f"{label}, most frequent affected parts: {examples or 'none'}.")
        return "\n".join(lines)

    def bounds(self) -> tuple:
        # Center identical before/after cameras on the affected region, with room for neighboring parts.
        points = [transform[:3] for _, transform, _ in self.removed.keys() | self.added.keys()]
        return tuple(min(axis) - 80 for axis in zip(*points)) + tuple(max(axis) + 80 for axis in zip(*points))
