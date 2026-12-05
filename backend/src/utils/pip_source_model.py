"""Import saved LDraw placements into a Pip build script, including nested submodels."""
import re

import numpy as np
from fable_agent.examples.importer import read_file
from fable_agent.sandbox import MAX_SCRIPT_BYTES

from .ldraw_upload import normalize_ldraw_upload
from .parts_catalog import normalize_part_id


def _flat_modules(text: str) -> dict[int, str]:
    """Map the first placement of each named group in a flat Pip export."""
    changes = {}
    position = 0
    previous = name = "model"
    for line in text.splitlines():
        if line.startswith("0 // "):
            label = line[5:].strip()
            if re.fullmatch(r"[A-Za-z0-9 _.-]{1,40}", label):
                name = label
        elif line.split(maxsplit=1)[:1] == ["1"]:
            if name != previous:
                changes[position] = name
                previous = name
            position += 1
    return changes


def import_source(content: bytes, max_parts: int) -> tuple[str, str]:
    """Return the editable script and the original flattened geometry for edit review."""
    text = normalize_ldraw_upload("model.ldr", content)
    # The example-file reader skips direct RGB colors. An edit must account for every placement.
    if re.search(r"^\s*1\s+0x", text, re.MULTILINE | re.IGNORECASE):
        raise ValueError("Pip needs standard LDraw colors to edit this model.")
    model = read_file(text)
    if not model:
        raise ValueError("The saved model is too large or empty.")
    lines = []
    geometry = []
    visited = 0
    pieces = 0
    modules = _flat_modules(text) if len(model.sections) == 1 and "0 // " in text else {}

    def walk(section, offset, rotation, inherited_color):
        nonlocal visited, pieces
        for color, position, matrix, name in model.sections[section].lines:
            visited += 1
            if visited > max_parts * 8 or pieces >= max_parts:
                raise ValueError("The saved model is too large for Pip to edit.")
            position = offset + rotation @ position
            matrix = rotation @ np.reshape(matrix, (3, 3))
            if not np.isfinite(position).all() or not np.isfinite(matrix).all():
                raise ValueError("The saved model has an invalid placement.")
            color = inherited_color if color == 16 else color
            if name.endswith(".dat"):
                if pieces in modules:
                    lines.append(f"module({modules[pieces]!r})")
                    geometry.append(f"0 // {modules[pieces]}")
                pieces += 1
                part = normalize_part_id(name)
                xyz = ", ".join(format(n, ".9g") for n in position)
                turn = ", ".join(format(n, ".9g") for n in matrix.flat)
                transform = " ".join(format(n, ".9g") for n in (*position, *matrix.flat))
                geometry.append(f"1 {color} {transform} {part}.dat")
                lines.append(f"place_ldu({part!r}, {color}, ({xyz}), ({turn}))")
            elif name in model.sections:
                walk(name, position, matrix, color)
            else:
                raise ValueError("A submodel is missing from the saved model.")

    walk(model.first, np.zeros(3), np.eye(3), 16)
    script = "\n".join(lines)
    if not script or len(script.encode()) > MAX_SCRIPT_BYTES:
        raise ValueError("Pip could not import this model within its build limits.")
    return script, "\n".join(geometry)
