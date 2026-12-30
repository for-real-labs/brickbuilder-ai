"""Reusable winning sections and an independent check of their final placements."""

import json
from collections import Counter

import numpy as np

from . import ldraw, provider
from .build import integer
from .paths import write_json

MANIFEST = "required-sections.json"


def module(name, commands):
    """Emit only validated sandbox operations. Shift anchors, never child sockets."""
    lines = [f"local function {name}(x,z,y)", f'  section("{name}")']
    for op, *args in commands:
        values = [json.dumps(arg, allow_nan=False) for arg in args]
        if op == "anchorPart":
            for index, axis in enumerate("xzy", 1):
                values[index] = f"{axis}{integer(args[index]):+d}"
        elif op != "growPart":
            raise ValueError("Unexpected section command")
        lines.append(f"  {op}({','.join(values)})")
    lines.extend(['  section("Main")', "end"])
    return "\n".join(lines)


def publish(design, records):
    winners = {}
    for number, result in enumerate(records, 1):
        for row in result["trials"]:
            if row.get("winner"):
                name = f"trial{number}"
                winners[name] = {
                    "feature": result["feature"],
                    "geometry": row["geometry"],
                    "image": row["image"],
                    "source": module(name, row["commands"]),
                }
    write_json(design.path / MANIFEST, winners)
    if not winners:
        raise ValueError("No miniature passed assembly checks")
    return evidence(design.path)


def read(path):
    file = path / MANIFEST
    return json.loads(file.read_text()) if file.exists() else {}


def evidence(path):
    winners = read(path)
    if not winners:
        return []
    items = [
        provider.say(
            "REQUIRED assemblies. Call EACH listed function at least once at integer "
            "(x,z,y) in the model. They are predefined. Do not copy their definitions. "
            "Start the build with these assemblies, integrate them at the intended features, "
            "and design the surrounding structure to support them. Allow room for all their "
            "pieces. They cannot be erased or replaced. Calls reset the section to Main. "
            "Use hand construction if an example conflicts. The final geometry is checked."
        )
    ]
    for name, winner in winners.items():
        pieces = [
            ldraw.Instance(part, color, np.array(xyz), np.array(matrix), name)
            for part, color, xyz, matrix in winner["geometry"]
        ]
        box = ldraw.bounds(pieces)[:, [0, 2, 1]] / [20, 20, -8]
        limits = np.sort(box, axis=0).round(2).tolist()
        items.extend(
            [
                provider.say(
                    f"Required {name}(x,z,y): {winner['feature']}\n"
                    f"Local min/max x,z,y including studs: {limits}\n{winner['source']}"
                ),
                provider.image_block(path / winner["image"], 320),
            ]
        )
    return items


def include(path, code):
    """Keep the exported Lua standalone, including after a full rewrite."""
    library = "\n".join(row["source"] for row in read(path).values())
    if library and not code.startswith(library):
        return library + "\n" + code
    return code


def pose(part, color, xyz, matrix):
    return part, color, tuple(np.round(xyz, 5)), tuple(np.round(matrix, 6).flat)


def present(name, expected, pieces):
    """Require a complete translated copy in one section after packing and repairs."""
    actual = [p for p in pieces if p.section == name]
    if len(actual) < len(expected):
        return False
    placed = Counter(pose(p.part, p.color, p.xyz, p.matrix) for p in actual)
    first, color, origin, _ = expected[0]
    for p in actual:
        if p.part != first or p.color != color:
            continue
        shift = p.xyz - origin
        required = Counter(
            pose(n, c, shift + xyz, matrix) for n, c, xyz, matrix in expected
        )
        if required <= placed:
            return True
    return False


def verify(path, pieces, info):
    winners = read(path)
    if not winners:
        return
    matches = {
        name: present(name, row["geometry"], pieces) for name, row in winners.items()
    }
    info["required_sections"] = matches
    missing = [name for name, ok in matches.items() if not ok]
    if missing:
        info["valid"] = False
        info["errors"] = [["missing_required_assembly", *missing], *info["errors"]]
