"""Editable section operations on the reviewed Premium bird and house drawings."""

import json
from dataclasses import replace

from . import ldraw, parts, physical, portfolio
from .build import Draft
from .paths import REF

# Each operation acts on donor-local landmarks. Section colors are restricted
# to the named materials so trim, hinges, glazing and eyes retain their roles.
STYLES = {
    "autumn-lakehouse": (
        "twin-flue",
        {"roof": (308,), "walls": (484,), "porch": (308,), "maple": (25, 297, 191)},
    ),
    "mountain-a-frame": (
        "tall-flue",
        {"roof": (72,), "dormer": (378,), "entry": (28,), "forest": (288, 2)},
    ),
    "display-peacock": (
        "round-spots",
        {"fan": (27,), "spots": (5,), "breast": (1, 322)},
    ),
    "perched-toucan": ("ridged-bill", {"bill": (25,), "wings": (0,), "torso": (15,)}),
    "toco-toucan": (
        "rounded-bill",
        {"bill": (25,), "wing": (0,), "flowers": (5,), "tail": (0,)},
    ),
    "ring-necked-pheasant": (
        "raised-bands",
        {"tail": (0,), "body": (484,), "wings": (484,), "head": (288,)},
    ),
}


def drawing(name):
    key = "reviewed-" + name
    row = portfolio.catalog()[key]
    if not row.get("replay_verified") or row["book"] != key + ".zip":
        raise ValueError("Expected reviewed Premium assembly")
    data = json.loads((REF / "portfolio" / (key + ".json")).read_text())
    model = [
        ldraw.Instance(number.removesuffix(".dat"), color, xyz, matrix, "Main")
        for color, xyz, matrix, number in map(ldraw.read1, portfolio.placements(row))
    ]
    if portfolio.fingerprint(model, ordered=True) != data["ordered_sha256"]:
        raise ValueError("Reviewed assembly placement order changed")
    sections = {}
    for row in data["sections"]:
        pieces = [model[i - 1] for i in row["placements"]]
        sections[row["id"]] = pieces
        for piece in pieces:
            piece.section = row["id"]
    if name == "display-peacock":
        sections["spots"] = [p for p in sections["fan"] if p.part == "24866"]
    return model, sections


def reshape(model, sections, detail):
    if detail == "original":
        return
    if detail in ("twin-flue", "tall-flue"):
        # Extend the existing vertical round stack beneath its original cap.
        pipe, cap = (1566, 1575) if detail == "twin-flue" else (2001, 2020)
        model[cap].xyz[1] -= 24
        model.append(
            replace(model[pipe], xyz=model[pipe].xyz - [0, 24, 0], section="chimney")
        )
        if detail == "twin-flue":
            for i in (1562, pipe, len(model) - 1, cap):
                model.append(
                    replace(model[i], xyz=model[i].xyz + [20, 0, 0], section="chimney")
                )
    elif detail == "round-spots":
        # Swap both layers. A round tile alone fouls the original leaf surround.
        for i, piece in enumerate(model):
            if piece.section == "fan" and piece.part == "24866":
                if model[i - 1].part != "32607":
                    raise ValueError("Missing eyespot surround")
                model[i - 1].part = "4073"
                piece.part = "98138"
    else:
        section, old, new = {
            "raised-bands": ("tail", "3069b", "85984"),
            "ridged-bill": ("bill", "3069b", "85984"),
            "rounded-bill": ("bill", "3068b", "15068"),
        }[detail]
        for piece in sections[section]:
            if piece.part == old:
                # Slopes use their bottom plane as origin, including on the tilted tail.
                piece.xyz += piece.matrix @ [0, 8, 0]
                piece.part = new


def compile_model(args):
    if len(args) < 2 or len(args) % 2 or args[0] not in STYLES:
        raise ValueError("Expected reviewedModel(name, detail, section, color, ...)")
    name, detail, *options = args
    shape, materials = STYLES[name]
    if detail not in ("original", shape):
        raise ValueError("Incompatible detail")
    changes = {}
    for key, color in zip(options[::2], options[1::2], strict=True):
        if (
            key not in materials
            or key in changes
            or type(color) is not int
            or color in (16, 24)
        ):
            raise ValueError("Invalid reviewed section or color")
        changes[key] = color
    if any(color not in ldraw.palette() for color in changes.values()):
        raise ValueError("Invalid reviewed section or color")
    model, sections = drawing(name)
    before = [p.line() for p in model]
    reshape(model, sections, detail)
    operations = []
    if detail != "original":
        replaced = sum(p.line() != line for p, line in zip(model, before, strict=False))
        operations.append(
            {"action": detail, "modified": replaced, "added": len(model) - len(before)}
        )
    for key, color in changes.items():
        matches = [
            b
            for b in sections[key]
            if b.color in materials[key] and color in parts.colors(b.part)
        ]
        if not matches:
            raise ValueError("No compatible stock for " + key)
        operations.append(
            {
                "action": "section color",
                "section": key,
                "color": color,
                "modified": sum(piece.color != color for piece in matches),
            }
        )
        for piece in matches:
            piece.color = color
    report, _, order, _ = physical.analyze(model)
    return Draft(model, report, order, operations, report, model)
