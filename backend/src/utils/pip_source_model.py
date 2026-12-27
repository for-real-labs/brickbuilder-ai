"""Import saved LDraw placements into a Pip build script, including nested submodels."""
import re
from dataclasses import replace

import numpy as np
from pip_agent.authored_guide import AuthoredGuide, Operation, has_routes, motion_rows
from pip_agent.examples.importer import MAX_FILE_BYTES, read_file
from pip_agent.kit import Build, Placement
from pip_agent.sandbox import MAX_SCRIPT_BYTES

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


def read_source_build(text: str, max_parts: int | None, *, instruction_upload: bool = False) -> Build:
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
    # A tiny nested MPD can expand exponentially. Bound work even for uncapped builds.
    max_visits = max_parts * 8 if max_parts is not None else MAX_FILE_BYTES // 32
    visited = scopes = 0
    rows = motion_rows(text) if has_routes(text) else {}
    if rows and (any(len(rows[key]) != len(section.lines) for key, section in model.sections.items())
                 or re.search(r"^[ \t]*([2-5]\s+|0\s+!COLOUR\s+)", text, re.MULTILINE | re.IGNORECASE)):
        raise ValueError("The supplied guide must contain only standard library parts and submodels.")
    operations = []
    flat = all(name == model.first or name.endswith(".dat") for name in model.sections)
    modules = _flat_modules(text) if flat and "0 // " in text else {}

    def walk(section, offset, rotation, inherited_color, ancestry=()):
        nonlocal visited, scopes
        if section in ancestry or len(ancestry) >= 64:
            raise ValueError("The saved model has recursive or overly nested submodels.")
        scope = scopes
        scopes += 1
        for index, (color, position, matrix, name) in enumerate(model.sections[section].lines):
            start = len(build.placements)
            child = None
            visited += 1
            at_limit = max_parts is not None and len(build.placements) >= max_parts
            if instruction_upload and at_limit:
                raise ValueError(f"Upload a model with at most {max_parts:,} parts, including all submodels.")
            if visited > max_visits or at_limit:
                raise ValueError("The saved model is too large for Pip to edit.")
            position = offset + rotation @ position
            matrix = rotation @ np.reshape(matrix, (3, 3))
            if not np.isfinite(position).all() or not np.isfinite(matrix).all():
                raise ValueError("The saved model has an invalid placement.")
            color = inherited_color if color == 16 else color
            if name.endswith(".dat"):
                if (instruction_upload or rows) and name in model.sections:
                    raise ValueError("Export the model using standard library parts. Embedded custom parts are unsupported.")
                module = modules.get(len(build.placements), build.placements[-1].module if build.placements else "model")
                build.placements.append(Placement(normalize_part_id(name), color, tuple(position), tuple(matrix.flat), module))
            elif name in model.sections:
                child = walk(name, position, matrix, color, (*ancestry, section))
            else:
                raise ValueError("A submodel is missing from the saved model.")

            if rows:
                if not np.allclose(matrix.T @ matrix, np.eye(3), atol=0.002, rtol=0):
                    raise ValueError("The supplied guide contains a scaled or sheared placement.")
                motion = rows[section][index]
                # Vectors in the file are expressed in the local axes of the assembly.
                motion = replace(motion, direction=tuple(rotation @ motion.direction) if motion.direction else None,
                                 approach=tuple(rotation @ motion.approach) if motion.approach else None)
                members = tuple(range(start, len(build.placements)))
                if not members:
                    raise ValueError("A guide assembly has no physical parts.")
                operations.append(Operation(scope, model.sections[section].name, motion, members, child))
        return scope

    walk(model.first, np.zeros(3), np.eye(3), 16)
    if not build.placements:
        raise ValueError("The model contains no physical parts.")
    if rows:
        build.guide = AuthoredGuide(text, operations, tuple(build.placements))
    return build


def import_source(content: bytes, max_parts: int | None = None) -> tuple[str, str]:
    """Return an editable script plus its routed guide or flat edit geometry."""
    build = read_source_build(normalize_ldraw_upload("model.ldr", content), max_parts)
    lines, geometry = [], []
    # Share repeated matrix literals if the plain editable script is too large.
    rotations: dict[str, str] = {}
    placements = []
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
        prefix = f"place_ldu({placement.part!r}, {placement.color}, ({xyz}), "
        placements.append((len(lines), prefix, turn))
        lines.append(f"{prefix}({turn}))")
    script = "\n".join(lines)
    if len(script.encode()) > MAX_SCRIPT_BYTES:
        for index, prefix, turn in placements:
            name = rotations.setdefault(turn, f"orientation{len(rotations)}")
            lines[index] = f"{prefix}{name})"
        definitions = [f"{name} = ({turn})" for turn, name in rotations.items()]
        script = "\n".join([*definitions, *lines])
    if not script or len(script.encode()) > MAX_SCRIPT_BYTES:
        raise ValueError("Pip could not import this model within its build limits.")
    return script, build.guide.text if build.guide else "\n".join(geometry)


def flat_view(text: str) -> str:
    """Existing image and edit-comparison consumers read physical world-space rows."""
    if text.startswith(("0 FILE premium.ldr\r\n0 Pip Premium\r\n", "0 FILE premium.ldr\n0 Pip Premium\n")):
        from pip_premium.assembly import row
        from pip_premium.geometry import expand, sections
        return "\n".join(map(row, expand(sections(text))))
    from pip_agent.kit import PANEL_HEADER
    if not has_routes(text) and not text.startswith(PANEL_HEADER):
        return text
    build = read_source_build(text, None)
    return "\n".join(
        "1 {} {} {}.dat".format(p.color, " ".join(format(v, ".12g") for v in (*p.position, *p.matrix)), p.part)
        for p in build.placements
    )
