"""Look up complete OMR vehicle examples and edit their original physical placements."""
from __future__ import annotations

import json
import os.path
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from src.utils.prompt_parts_limit import without_piece_budgets

from ..kit import Build, Placement
from ..ldraw import LDrawLibrary, normalize_part_id
from .importer import MAX_DEPTH, read_file

VEHICLES = Path(__file__).parent / "vehicles"


@dataclass(frozen=True)
class VehicleExample:
    set_id: str
    title: str
    aliases: tuple[str, ...]
    pieces: int
    year: int | None = None
    exclusions: tuple[str, ...] = ()
    catalog: str | None = None
    flat_export: bool = False
    description: str = ""
    open_top: bool = False
    description_aliases: tuple[str, ...] = ()
    source_url: str | None = None
    preview_url: str | None = None


def _words(value):
    folded = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", plain))


MUSTANG = VehicleExample("10265-1-brickwith", "1967 Ford Mustang", ("mustang", "10265 1"), 1381, 1967,
                         ("mach e", "shelby", "dark horse", "p 51", "aircraft", "plane", "fighter"), "Brickwith",
                         description="Classic fastback muscle coupe with a long hood and a short rear deck.")
SIAN = VehicleExample("42115-1-brickwith", "Lamborghini Sián FKP 37",
                      ("sian", "lamborghini sian", "sian fkp 37", "fkp 37"), 2572, 2019,
                      catalog="Brickwith", flat_export=True,
                      description="Angular wedge-shaped hybrid supercar with a low cockpit and wide rear haunches.")
BRACED_SIAN = replace(SIAN, set_id="42115-1-braced", title="Lamborghini Sián FKP 37 with reinforced chassis", pieces=2691)


def catalog_vehicles():
    records = json.loads((VEHICLES / "catalog-cars.json").read_text(encoding="utf-8"))
    return tuple(
        VehicleExample(row["set"], row["title"], tuple(_words(alias) for alias in row["aliases"]),
                       row["pieces"], row["year"], catalog="Brickwith", flat_export=True, description=row["description"],
                       open_top=row.get("open_top", False),
                       description_aliases=tuple(_words(alias) for alias in row.get("description_aliases", ())),
                       source_url=row.get("source"), preview_url=row.get("preview_url"))
        for row in records
    )


EXAMPLES = (
    MUSTANG,
    SIAN,
    VehicleExample("10252-1", "Volkswagen Beetle", ("volkswagen beetle", "vw beetle"), 1166,
                   exclusions=("new beetle",), description="Rounded classic two-door compact with domed roof and curved fenders."),
    *catalog_vehicles(),
)


def vehicle_candidates(query: str, limit: int | None) -> tuple[VehicleExample, ...]:
    words = " " + _words(query) + " "
    if re.search(r"\b(garage|showroom|diorama|dealership|parking lot|museum|logo|emblem|horse)\b", words):
        return ()
    wants_braced_chassis = re.search(
        r"\b(?:reinforced|braced|strengthened|restored|original style) (?:technic )?(?:chassis|underframe|frame)\b",
        words)
    examples = (BRACED_SIAN if v == SIAN and wants_braced_chassis else v for v in EXAMPLES)
    return tuple(v for v in examples if (limit is None or v.pieces <= limit)
                 and not any(f" {a} " in words for a in v.exclusions))


def requested_set(query: str) -> str | None:
    match = re.search(r"(?<![\w-])(\d{3,5})-1(?!\d)", query) or re.search(
        r"\b(?:set|model)\s*#?\s*(\d{3,5})\b", query, re.I)
    return match.group(1) if match else None


def find_vehicle(query: str, limit: int | None) -> VehicleExample | None:
    words = " " + _words(query) + " "
    eligible = vehicle_candidates(query, limit)
    number = requested_set(query)
    if number:
        return next((v for v in eligible if v.set_id.split("-")[0] == number), None)
    years = {int(s) for s in re.findall(r"\b(?:19|20)\d{2}\b", words)}
    matches = [(len(alias), v) for v in eligible if not years or years == {v.year}
               for alias in v.aliases if alias not in {"racer", "racing car", "race car"}
               and f" {alias} " in words]
    if not matches:
        description = _words(without_piece_budgets(query))
        description = re.sub(r"^(?:(?:can you )?(?:build|make|create)(?: me)? )?(?:(?:a|an|the) )?", "", description)
        exact = [v for v in eligible if description in v.description_aliases]
        return exact[0] if len(exact) == 1 else None
    longest = max(size for size, _ in matches)
    best = {v for size, v in matches if size == longest}
    return best.pop() if len(best) == 1 else None


def sian_for_reduction(query, limit, edit_text=None):
    """Recognize an explicit whole-car reduction or an exact saved Sián revision."""
    # The measured compact layout needs 393 placements before optional customer edits.
    if limit is None or not 393 <= limit < SIAN.pieces:
        return None
    words = _words(query)
    if not re.search(r"\b(?:make (?:it|this|(?:this|the|my) (?:car|model|(?:lamborghini )?sian)) (?:a bit )?smaller|"
                     r"(?:smaller|compact|miniature) (?:[a-z]+ ){0,2}(?:version|model|build|sian|lamborghini)|"
                     r"(?:shrink|downsize|scale down) (?:it|this|the|my|a))\b", words):
        return None
    if edit_text is None:
        example = find_vehicle(query, None)
        return example if example in (SIAN, BRACED_SIAN) else None

    from src.utils.pip_source_model import read_source_build
    try:
        current = read_source_build(edit_text, BRACED_SIAN.pieces, instruction_upload=True).placements
    except ValueError:
        return None
    for example in (SIAN, BRACED_SIAN):
        if len(current) == example.pieces and _placement_signature(current) == _catalog_signature(example):
            return example
    return None


def _placement_signature(rows):
    return Counter((p.part, p.color, *(format(float(v), ".9g") for v in (*p.position, *p.matrix))) for p in rows)


@lru_cache(maxsize=2)
def _catalog_signature(example):
    return _placement_signature(load_vehicle(example).rows)


@dataclass
class Source:
    example: VehicleExample
    rows: list[Placement]
    paths: list[tuple[str, ...]]
    credit: str
    cc_by_4: bool = False

    @property
    def sections(self):
        return {s for path in self.paths for s in path}

    def removals(self, plan):
        sections = set(plan["remove_sections"])
        return set(plan["remove_ids"]) | {i for i, path in enumerate(self.paths) if sections.intersection(path)}

    def edit(self, plan: dict, library: LDrawLibrary, limit: int | None):
        if not isinstance(plan, dict) or not isinstance(plan.get("reason"), str):
            raise ValueError("Expected a JSON edit plan with a reason")
        sections, ids, colors = (plan.get(k) for k in ("remove_sections", "remove_ids", "colors"))
        if (not isinstance(sections, list) or any(not isinstance(s, str) or s not in self.sections
                                                  or s == self.paths[0][0] for s in sections)):
            raise ValueError("Unknown section or whole-model removal")
        if not isinstance(ids, list) or any(type(i) is not int or not 0 <= i < len(self.rows) for i in ids):
            raise ValueError("Invalid source placement ID")
        if not isinstance(colors, dict):
            raise ValueError("Expected a color map")
        palette = library.colors()
        allowed = set(palette) - {16, 24}
        used = {p.color for p in self.rows}
        if any(not str(k).isdecimal() or int(k) not in used or type(v) is not int or v not in allowed
               for k, v in colors.items()):
            raise ValueError("Unknown source or destination color")
        paint = {int(k): v for k, v in colors.items()}
        omit = self.removals(plan)
        pieces = [replace(p, color=paint.get(p.color, p.color)) for i, p in enumerate(self.rows) if i not in omit]
        changed = sum(i not in omit and p.color != paint.get(p.color, p.color) for i, p in enumerate(self.rows))
        additions = plan.get("add", [])
        if not isinstance(additions, list) or len(additions) > 64:
            raise ValueError("Expected up to 64 added placements")
        for a in additions:
            if not isinstance(a, dict) or not isinstance(a.get("part"), str):
                raise ValueError("Invalid added part")
            part = normalize_part_id(a["part"])
            color = a.get("c")
            if not library.has_part(part) or type(color) is not int or color not in allowed:
                raise ValueError("Unknown added part or color")
            xyz, matrix = (np.asarray(a.get(k), dtype=float) for k in ("xyz", "mat"))
            if (xyz.shape != (3,) or matrix.shape != (9,) or not np.isfinite([*xyz, *matrix]).all()
                    or max(abs(xyz)) > 10000 or not np.allclose(matrix.reshape(3, 3).T @ matrix.reshape(3, 3),
                                                                np.eye(3), atol=.005)):
                raise ValueError("Invalid added transform")
            pieces.append(Placement(part, color, tuple(xyz), tuple(matrix), "added trim"))
        if not pieces or (limit is not None and len(pieces) > limit):
            raise ValueError("Edited model falls outside the piece limit")
        return Build(pieces, credits={self.credit}, cc_by_4=self.cc_by_4), {"removed": len(omit), "recolored": changed, "added": len(additions)}


@lru_cache(maxsize=4)
def load_vehicle(example: VehicleExample) -> Source:
    data = None
    if example.catalog:
        from .vehicle_workshop import workshop
        data = workshop(example.set_id)
    if data:
        pieces = data["model"].placements
        paths = [tuple(data["section_paths"][n]) for n in data["placement_sections"]]
        if len(paths) != len(pieces) or len(pieces) != example.pieces:
            raise ValueError("The catalog vehicle and section index disagree")
        rows = [replace(p, module=path[-1]) for p, path in zip(pieces, paths)]
        return Source(example, rows, paths, data["credit"])
    text = (VEHICLES / f"{example.set_id}.mpd").read_text(encoding="utf-8")
    model = read_file(text)
    if example.flat_export:
        # Flat Pip exports keep their editable section names in placement comments.
        from src.utils.pip_source_model import read_source_build

        if model is None or len(model.sections) != 1:
            raise ValueError("Expected a single exported vehicle with named placement groups")
        rows = read_source_build(text, 5000, instruction_upload=True).placements
        if len(rows) != example.pieces:
            raise ValueError(f"Incorrect placement count for {example.set_id}: {len(rows)}")
        root = model.first.removesuffix(".ldr")
        cc_by_4 = "0 !LICENSE Licensed under CC BY 4.0 : see CAreadme.txt" in text.splitlines()
        return Source(example, rows, [(root, row.module) for row in rows], model.sections[model.first].author, cc_by_4)
    prefix = os.path.commonprefix(list(model.sections)).rsplit(" ", 1)[0] + " "
    names = {key: key.removeprefix(prefix).rsplit(".", 1)[0] for key in model.sections}
    rows, paths = [], []

    def walk(name, xyz, rotation, shade, path):
        if len(path) > MAX_DEPTH:
            raise ValueError("Vehicle submodel nesting exceeds the library limit")
        for c, offset, transform, ref in model.sections[name].lines:
            pos = xyz + rotation @ offset
            mat = rotation @ np.reshape(transform, (3, 3))
            color = shade if c == 16 else c
            if ref in model.sections:
                walk(ref, pos, mat, color, (*path, names[ref]))
            else:
                rows.append(Placement(normalize_part_id(ref), color, tuple(pos), tuple(mat.flat), path[-1]))
                paths.append(path)

    walk(model.first, np.zeros(3), np.eye(3), 16, (names[model.first],))
    if len(rows) != example.pieces:
        raise ValueError(f"Incorrect placement count for {example.set_id}: {len(rows)}")
    return Source(example, rows, paths, f"Adapted from LDraw OMR {example.set_id} by {model.sections[model.first].author}")


def inventory_text(source: Source, query: str, library: LDrawLibrary, focus=()) -> str:
    """Summarize every section. Include nearby individual mounts even when owned by another section."""
    groups = {}
    for i, p in enumerate(source.rows):
        groups.setdefault(p.module, []).append(i)
    coords = np.array([p.position for p in source.rows])
    words = set(re.findall(r"[a-z]+", query.lower())) - {"with", "the", "from", "and", "make", "a", "me"}
    if words.intersection({"convertible", "roadster", "topless"}):
        words.add("roof")
    selected = {s for s in groups if s in focus or set(s.split()).intersection(words)}
    lines = ["Sections (direct count, color:count, XYZ bounds in LDU):"]
    children = {}
    for path in source.paths:
        for parent, child in zip(path[1:], path[2:]):
            children.setdefault(parent, set()).add(child)
    for parent, names in sorted(children.items()):
        lines.append(f"{parent} includes: {', '.join(sorted(names))}")
    for name, ids in groups.items():
        colors = Counter(source.rows[i].color for i in ids)
        bounds = coords[ids]
        lines.append(f"{name} | {len(ids)} | {dict(colors.most_common(7))} | "
                     f"{bounds.min(axis=0).round().astype(int).tolist()} to {bounds.max(axis=0).round().astype(int).tolist()}")
    # Include attachment hardware around the target. Use model-relative margins in each dimension.
    nearby = np.zeros(len(coords), dtype=bool)
    margin = np.maximum(40, np.ptp(coords, axis=0) * [.20, .35, .17])
    for name in selected:
        region = coords[groups[name]]
        nearby |= ((coords >= region.min(axis=0) - margin) & (coords <= region.max(axis=0) + margin)).all(axis=1)
    lines.append("Indexed placements by section: source ID, LDraw color, part ID, installed extent "
                 "Xmin:Xmax Ytop:Ybottom Zmin:Zmax in LDU (negative Y is up; 20 LDU/stud, 8/plate).")
    ranked = sorted(np.flatnonzero(nearby), key=lambda i: (source.rows[i].module not in selected, coords[i, 1]))
    visible = set(range(len(coords))) if len(coords) <= 150 else set(ranked[:450])
    parts = {}
    for name, ids in groups.items():
        relevant = visible.intersection(ids)
        if relevant:
            lines.append(name)
        for i in sorted(relevant):
            p = source.rows[i]
            if p.part not in parts:
                parts[p.part] = library.colored_surface(p.part)[0].reshape(-1, 3)
            vertices = parts[p.part] @ np.reshape(p.matrix, (3, 3)).T + p.position
            if not len(vertices):
                vertices = np.asarray([p.position])
            box = " ".join(f"{round(lo)}:{round(hi)}" for lo, hi in zip(vertices.min(axis=0), vertices.max(axis=0)))
            pose = ""
            if source.example.catalog and len(coords) <= 150:
                pose = f" origin={np.round(p.position, 4).tolist()} mat={np.round(p.matrix, 6).tolist()}"
            lines.append(f"{i} {p.color} {p.part} {box}{pose}")
    lines.append("Part descriptions:")
    lines.extend(f"{part} {library.description(part)[:72]}" for part in parts)
    return "\n".join(lines)


def cut_review(source, plan, bench):
    """Tell Sol what each proposed cut used to support. Extent proximity is labeled separately."""
    omitted = set(plan["remove_ids"])
    omitted.update(i for i, path in enumerate(source.paths) if set(plan["remove_sections"]).intersection(path))
    if not omitted:
        return ""
    neighbors = {}
    for a, b in sorted(bench.checker.measured_joint_pairs(source.rows)):
        if (a in omitted) != (b in omitted):
            keep, cut = (b, a) if a in omitted else (a, b)
            neighbors.setdefault(keep, []).append(cut)
    lines = ["Measured original contacts across your proposed cut (retained ID <- removed IDs). "
             "Review the base of each removed stack down to the body. Remove exposed pedestals that only "
             "mounted deleted trim; preserve independently functional mounts and continuous interior trim."]
    for i, adjacent in list(neighbors.items())[:150]:
        p = source.rows[i]
        lines.append(f"{i} {p.module}/{p.part} <- {adjacent}")

    # A hinge pair can be off-axis and missed by the connection checker. Show the editor
    # overlapping envelopes of complementary fittings, explicitly as candidates, not proof.
    fittings = []
    for i, p in enumerate(source.rows):
        name = bench.library.description(p.part).lower()
        if not any(word in name for word in ("clip", "handle", "bar ", "hinge")):
            continue
        v = bench.library.colored_surface(p.part)[0].reshape(-1, 3) @ np.reshape(p.matrix, (3, 3)).T + p.position
        if len(v):
            fittings.append((i, p, name, v.min(axis=0), v.max(axis=0)))
    lines.append("Nearby fittings from different sections (overlapping extents; inspect function before removing).")
    for i, p, desc, lo, hi in fittings:
        if "clip" not in desc or (i not in omitted and i not in neighbors):
            continue
        for j, mate, name, other_lo, other_hi in fittings:
            if (p.module != mate.module and "clip" not in name
                    and np.all(hi + 1 >= other_lo) and np.all(other_hi + 1 >= lo)):
                lines.append(f"{i} {p.module} {desc} beside {j} {mate.module} {name}")
    return "\n".join(lines)
