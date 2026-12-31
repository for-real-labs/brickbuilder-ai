"""Private review records and read-only assembly snapshots per generation."""

import hashlib
import json
import re
from dataclasses import replace
from functools import lru_cache

from . import assemblies, export, ldraw, parts
from .paths import RUNS, write_json


def fingerprint(recipe):
    encoded = json.dumps(recipe, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def describe(module):
    """Keep generated text out of instructions. Only transmit tested part data."""
    if module.leaves:
        return {
            "44567b": "Locking hinge",
            "3938": "Tilt hinge",
            "60470a": "Bar and clip",
            "14418": "Ball joint",
            "3679": "Turntable",
        }.get(module.pieces[module.roots].part, "Joint")
    return "Detail mount"


def record(module, preferred=None):
    if len(module.pieces) < 3 or not assemblies.preflight(module):
        return None
    recipe = {
        "roots": module.roots,
        "leaves": module.leaves,
        "drawing": [p.line() for p in module.pieces],
    }
    if module.leaves:
        for angles, other in assemblies.alternate(module, module.pieces, preferred):
            if assemblies.preflight(replace(module, pieces=other)):
                recipe.update(angles=angles, alternate=[p.line() for p in other])
                break
        if module.pieces[module.roots].part in (
            "3938",
            "44567b",
            "60470a",
            "3679",
        ) and not recipe.get("alternate"):
            return None
    title = f"{describe(module)} · {module.section[:65]} · {len(module.pieces)} parts"
    return {
        "title": title,
        "recipe": recipe,
        "fingerprint": fingerprint(recipe),
        "indices": list(module.indices),
    }


def collect(draft):
    if not draft.ready() or not draft.report["assembly"]["replay_verified"]:
        return {}
    modules = assemblies.extract_model("candidate", draft.parts)
    selected = []
    seen = []
    for module in sorted(
        modules.values(), key=lambda m: (-m.leaves, -len(m.pieces), m.key)
    )[:30]:
        ids = set(module.indices)
        if any(ids <= other for other in seen):
            continue
        transfer = draft.report.get("payload_transfer", {})
        row = record(module, max(transfer.get("tested_angles", []), default=None))
        if row:
            selected.append(row)
            seen.append(ids)
        if len(selected) == 6:
            break
    if not selected:
        return {}
    return {"source": [p.line() for p in draft.parts], "items": selected}


def restore(entry):
    recipe = entry["recipe"]
    digest = fingerprint(recipe)
    if entry["fingerprint"] != digest:
        raise ValueError("Changed assembly")
    drawing = recipe["drawing"]
    roots, leaves = recipe["roots"], recipe["leaves"]
    if not 1 <= roots < len(drawing) <= 80 or not 0 <= leaves <= len(drawing) - roots:
        raise ValueError("Invalid assembly")
    elements = []
    for line in drawing:
        color, pos, rot, name = ldraw.read1(line)
        number = name.removesuffix(".dat")
        if not re.fullmatch("[a-z0-9]+", number) or color not in parts.colors(number):
            raise ValueError("Invalid part")
        elements.append(ldraw.Instance(number, color, pos, rot, "Approved assembly"))
    module = assemblies.Module("review-" + digest[:24], "", elements, roots, leaves, ())
    module.tested_angles = tuple(recipe.get("angles", ()))
    module.section = describe(module) + " / " + export.title(elements[-1].part)
    return module


@lru_cache(maxsize=1)
def snapshot():
    file = RUNS.parent / "approved-assemblies.json"
    if not file.is_file():
        return {}
    modules = {}
    for entry in json.loads(file.read_text()):
        try:
            module = restore(entry)
            modules[module.key] = module
        except (KeyError, TypeError, ValueError, OSError):
            continue
    return modules


def prepare(entries):
    write_json(RUNS.parent / "approved-assemblies.json", entries)
    snapshot.cache_clear()
    if modules := snapshot():
        write_json(
            RUNS.parent / "assembly-library.json",
            [m.describe() for m in modules.values()],
        )
    else:
        (RUNS.parent / "assembly-library.json").unlink(missing_ok=True)
