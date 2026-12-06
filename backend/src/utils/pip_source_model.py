"""Import saved LDraw placements into a Pip build script, including nested submodels."""
import re

import numpy as np
from fable_agent.examples.importer import MAX_FILE_BYTES, read_file
from fable_agent.kit import Build, Placement
from fable_agent.sandbox import MAX_SCRIPT_BYTES

from .ldraw_upload import MAX_UPLOAD_BYTES, normalize_ldraw_upload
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


def read_source_build(text: str, max_parts: int, *, instruction_upload: bool = False) -> Build:
    """Flatten a normalized MPD into physical placements with inherited colors and transforms."""
    # The example-file reader skips direct RGB colors. An edit must account for every placement.
    if re.search(r"^\s*1\s+0x", text, re.MULTILINE | re.IGNORECASE):
        raise ValueError("Pip needs standard LDraw colors to edit this model.")
    if instruction_upload and re.search(r"^[ \t]*[2-5]\s+", text, re.MULTILINE):
        raise ValueError("Export the model with standard library parts. Custom drawn geometry is unsupported.")
    model = read_file(text, max_bytes=MAX_UPLOAD_BYTES if instruction_upload else MAX_FILE_BYTES)
    if not model:
        raise ValueError("The saved model is too large or empty.")
    build = Build()
    visited = 0
    modules = _flat_modules(text) if len(model.sections) == 1 and "0 // " in text else {}

    def walk(section, offset, rotation, inherited_color):
        nonlocal visited
        for color, position, matrix, name in model.sections[section].lines:
            visited += 1
            if visited > max_parts * 8 or len(build.placements) >= max_parts:
                raise ValueError("The saved model is too large for Pip to edit.")
            position = offset + rotation @ position
            matrix = rotation @ np.reshape(matrix, (3, 3))
            if not np.isfinite(position).all() or not np.isfinite(matrix).all():
                raise ValueError("The saved model has an invalid placement.")
            color = inherited_color if color == 16 else color
            if name.endswith(".dat"):
                if instruction_upload and name in model.sections:
                    raise ValueError("Export the model using standard library parts. Embedded custom parts are unsupported.")
                module = modules.get(len(build.placements), build.placements[-1].module if build.placements else "model")
                build.placements.append(Placement(normalize_part_id(name), color, tuple(position), tuple(matrix.flat), module))
            elif name in model.sections:
                walk(name, position, matrix, color)
            else:
                raise ValueError("A submodel is missing from the saved model.")

    walk(model.first, np.zeros(3), np.eye(3), 16)
    if not build.placements:
        raise ValueError("The model contains no physical parts.")
    return build


def import_source(content: bytes, max_parts: int) -> tuple[str, str]:
    """Return the editable script and the original flattened geometry for edit review."""
    build = read_source_build(normalize_ldraw_upload("model.ldr", content), max_parts)
    lines, geometry = [], []
    module = "model"
    for placement in build.placements:
        if module != placement.module:
            module = placement.module
            lines.append(f"module({module!r})")
            geometry.append(f"0 // {module}")
        xyz = ", ".join(format(n, ".9g") for n in placement.position)
        turn = ", ".join(format(n, ".9g") for n in placement.matrix)
        transform = " ".join(format(n, ".9g") for n in (*placement.position, *placement.matrix))
        geometry.append(f"1 {placement.color} {transform} {placement.part}.dat")
        lines.append(f"place_ldu({placement.part!r}, {placement.color}, ({xyz}), ({turn}))")
    script = "\n".join(lines)
    if not script or len(script.encode()) > MAX_SCRIPT_BYTES:
        raise ValueError("Pip could not import this model within its build limits.")
    return script, "\n".join(geometry)
