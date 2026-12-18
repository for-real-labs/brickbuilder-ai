"""Give the two design calls bounded, local evidence from the local LDraw library."""

import json
import re
from collections import Counter
from pip_agent.ldraw import LDrawLibrary, LDrawError

from src.utils.parts_catalog import normalize_part_id

from .engine import FAMILY_PARTS, PALETTE


def inspect_part(part):
    library = LDrawLibrary()
    code = normalize_part_id(part)
    try:
        points = library.surface(code).reshape(-1, 3)
        ports = library.ports(code)
        studs = library.geometry(code).studs
    except LDrawError:
        return {"status": "missing from local LDraw library"}
    if not len(points):
        return {"status": "empty geometry"}
    low, high = points.min(axis=0), points.max(axis=0)
    examples = [[p.kind, p.position, p.axis] for p in ports[:6]]
    examples.extend(["stud", s[:3].tolist(), s[3:].tolist()] for s in studs[:6-len(examples)])
    return {"bounds": {"min": low.tolist(), "max": high.tolist()}, "size": (high-low).tolist(),
            "connector_count": len(ports) + len(studs), "examples": examples}


def draft_parts(plan):
    """Explicit placements are worth inspecting even when compilation fails."""
    if isinstance(plan, list):
        for row in plan:
            if isinstance(row, list) and len(row) == 6 and row[0] == "repeat":
                row = row[-1]
            if isinstance(row, list) and len(row) == 7 and row[0] == "part":
                yield str(row[5]).lower().removesuffix(".dat")


def placed_parts(rows):
    return [
        p
        for p, _ in Counter(
            r.split()[-1].lower().removesuffix(".dat") for r in rows
        ).most_common()
    ]


class PartLookup:
    def __init__(self, catalog):
        self.names = {}
        self.colors = {}
        self.measured = {}
        for (part, color), item in catalog.parts.items():
            if item.max_quantity != 0:
                self.names[part] = item.name
                self.colors.setdefault(part, set()).add(color)

    def candidates(self, brief):
        words = set(re.findall(r"[a-z0-9_-]+", brief.lower()))
        named = sorted(words & self.names.keys())
        terms = {w for w in words if len(w) >= 3} - {
            "the",
            "and",
            "with",
            "for",
            "this",
            "that",
            "like",
            "use",
            "model",
            "from",
            "build",
            "lego",
            "part",
            "brick",
            "piece",
            "pieces",
        }
        matches = []
        for part, name in self.names.items():
            overlap = terms.intersection(re.findall(r"[a-z0-9_-]+", name.lower()))
            if overlap:
                matches.append(
                    (-len(overlap), part not in FAMILY_PARTS, len(name), part)
                )
        return (
            named
            + [row[-1] for row in sorted(matches)]
            + ["3001", "3024", "3039", "4070"]
        )

    def context(self, candidates):
        selected = [p for p in dict.fromkeys(candidates) if p in self.colors][:4]
        facts = {}
        for part in selected:
            if part not in self.measured:
                self.measured[part] = inspect_part(part)
            facts[part] = {
                "name": self.names[part],
                "common_colors": sorted(self.colors[part].intersection(PALETTE)),
                **self.measured[part],
            }
        return (
            "Part measurements in local LDraw units (20 per stud, 8 per plate, -Y up). "
            "Bounds include protrusions. Connector examples are [kind,position,axis]; "
            "samples do not verify a join. Use measured offsets and leave clearance.\n"
            + json.dumps(facts, separators=(",", ":"))
        )
