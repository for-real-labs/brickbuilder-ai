"""Session-local construction references. Source files are data, never executable code."""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass

import numpy as np

from .examples.vocabulary import expanded, words
from .kit import Kit, Placement
from .ldraw import LDrawError
from .render import RenderError
from .tools import ToolError

FORMAT = (
    "LDraw units (20 per stud, 8 per plate, negative Y up). M rows give rotation ID and nine "
    "row-major values. P rows give placement number, part ID, color, x y z and rotation ID. "
    "Color 16 is inherited. Choose real colors for the new model. Use place_ldu for raw transforms."
)
NEIGHBORS = 48


@dataclass(frozen=True)
class ReferenceModel:
    """An explicitly selected LDraw model from a trusted caller, independent of subject photos."""

    title: str
    ldraw: str


def _number(value):
    return str(int(value)) if float(value).is_integer() else str(float(value))


def _geometry(indexed):
    matrices, rows = {}, []
    for i, placement in indexed:
        rotation = matrices.setdefault(placement.matrix, len(matrices))
        xyz = " ".join(map(_number, placement.position))
        rows.append(f"P {i} {placement.part} {placement.color} {xyz} {rotation}")
    header = [f"M {index} " + " ".join(map(_number, matrix)) for matrix, index in matrices.items()]
    return "\n".join([*header, *rows])


def _render(session, library, key, placements):
    """Only available part meshes enter the preview. Retain every placement for planning."""
    from .software_render import SoftwareRenderer

    lower, upper = np.full(3, np.inf), np.full(3, -np.inf)
    lines, missing = [], set()
    for p in placements:
        if not library.has_part(p.part):
            missing.add(p.part)
            continue
        try:
            points = library.surface(p.part).reshape(-1, 3)
        except LDrawError:
            missing.add(p.part)
            continue
        if not len(points):
            missing.add(p.part)
            continue
        world = points @ np.reshape(p.matrix, (3, 3)).T + p.position
        lower, upper = np.minimum(lower, world.min(axis=0)), np.maximum(upper, world.max(axis=0))
        values = " ".join(map(_number, (*p.position, *p.matrix)))
        lines.append(f"1 {p.color} {values} {p.part}.dat")
    if not lines:
        return [], sorted(missing)
    path = session.path(f"references/{key}.ldr")
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    renderer = SoftwareRenderer(library, size=(560, 430), large_models=True)
    views = renderer.render(path, path.parent, ["front-right", "back-left"], [*lower, *upper], prefix=key)
    return [session.image_block(v.path) for v in views], sorted(missing)


def _register(session, library, title, placements: list[Placement]):
    models = session.meta.setdefault("reference_models", {})
    key = f"R{len(models) + 1}"
    images, missing = _render(session, library, key, placements)
    labels = {part: library.description(part) for part in sorted({p.part for p in placements} - set(missing))}
    hints = {part: hint for part in labels if (hint := library.assembly_help(part))}
    models[key] = {
        "title": title, "images": images, "missing": missing, "labels": labels, "hints": hints,
        "placements": [
            (p.part, p.color, tuple(map(float, p.position)), tuple(map(float, p.matrix))) for p in placements
        ],
    }


def load_models(session, library, models):
    from src.utils.pip_source_model import read_source_build

    for model in models:
        build = read_source_build(model.ldraw, max_parts=None)
        _register(session, library, model.title, build.placements)
    session.meta["require_blueprint"] = True


def _literal_placements(bench, example):
    """Decode only literal kit calls. Never execute an example, even from the bundled archive."""
    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    allowed = {"place": kit.place, "place_ldu": kit.place_ldu}
    for statement in ast.parse(example.script).body:
        call = statement.value if isinstance(statement, ast.Expr) else None
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id not in allowed:
            raise ValueError("Requires a scripted reference")
        args = [ast.literal_eval(arg) for arg in call.args]
        kwargs = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords}
        allowed[call.func.id](*args, **kwargs)
    if not kit.build.placements or len(kit.build.placements) != example.entry.parts:
        raise ValueError("Incomplete reference")
    return kit.build.placements


def load_examples(session, bench, examples):
    """Keep nonliteral or unavailable assemblies in the normal script-only reference path."""
    remaining = []
    for example in examples:
        try:
            placements = _literal_placements(bench, example)
            _register(session, bench.library, example.entry.title, placements)
        except (ValueError, TypeError, SyntaxError, RenderError, OSError):
            remaining.append(example)
    return remaining


def _indexed(model):
    for i, row in enumerate(model["placements"], 1):
        part, color, xyz, matrix = row
        yield i, Placement(part, color, tuple(xyz), tuple(matrix))


def planning_blocks(session):
    blocks = [{"type": "text", "text": (
        "Construction references only. The customer brief and subject photos define your target. "
        "Study these complete models now. Compare proportions, attachment geometry and visible details. "
        "Carry useful decisions into a detailed plan_sections blueprint. For each section choose a nearby "
        "placement in focus, e.g. R1:24 for placement 24 of R1. Its neighborhood will accompany that "
        "stage. After planning use extract_ref with any Rn:placement for another region.\n" + FORMAT
    )}]
    for key, model in session.meta["reference_models"].items():
        missing = ", ".join(model["missing"])
        note = f"\nMissing local meshes, avoid these IDs: {missing}" if missing else ""
        title = f"{key} {model['title']} ({len(model['placements'])} placements)"
        blocks.append({"type": "text", "text": title + note + "\n" + _geometry(_indexed(model))})
        blocks.extend(model["images"])
    return blocks


def find_regions(session, query):
    """Search the current models too, even when the archive has no matching example."""
    terms = words(query)
    names = expanded({t for t in terms if t.isalpha() and len(t) > 2} -
                     {"the", "and", "for", "with", "part", "parts", "from", "using", "two", "one"})
    hits = []
    for key, model in session.meta.get("reference_models", {}).items():
        labels = model.get("labels", {})
        # One hint per shape and model. Show alternative anchors for repeated joints.
        by_part = {}
        for i, row in enumerate(model["placements"], 1):
            by_part.setdefault(row[0], []).append(f"{key}:{i}")
        for part, ids in by_part.items():
            label = labels.get(part, "")
            exact = part in terms
            score = len(names & words(label))
            if exact or score:
                alternatives = ", ".join(ids[:3])
                text = f"Loaded model {key}, {part} {label}. Use extract_ref on [{alternatives}]"
                if hint := model.get("hints", {}).get(part):
                    text += f" LDraw mounting notes: {hint}"
                hits.append(((exact, score), ids[:3], text))
    hits.sort(key=lambda item: item[0], reverse=True)
    return [(ids, text) for _, ids, text in hits[:3]]


def anchor(session, identity):
    match = re.fullmatch(r"(R[1-9]\d{0,3}):([1-9]\d{0,8})", identity)
    if match:
        key, number = match.groups()
        model = session.meta.get("reference_models", {}).get(key)
        if model and int(number) <= len(model["placements"]):
            return model, int(number)
    raise ToolError("Choose an existing model and placement, e.g. R1:12.")


def neighborhood(session, identity):
    model, index = anchor(session, identity)
    center = model["placements"][index - 1][2]
    # Long parts may attach at the far end. Preserve adjacent source rows as well
    # as spatial neighbors so that a nearby loose part cannot crowd out a joint.
    def priority(row):
        number, piece = row
        return abs(number - index) > 3, math.dist(piece.position, center), number != index

    rows = sorted(_indexed(model), key=priority)[:NEIGHBORS]
    hints = model.get("hints", {})
    notes = [f"LDraw mounting notes for {part}: {hints[part]}" for part in
             dict.fromkeys(piece.part for _, piece in rows) if part in hints]
    title = f"{identity} nearby placements from {model['title']}. {FORMAT}"
    return "\n".join([title, *notes[:6], _geometry(rows)])
