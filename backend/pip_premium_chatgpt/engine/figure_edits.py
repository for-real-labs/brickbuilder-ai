"""Edit measured reference parts in their own coordinate systems."""

import numpy as np

from . import export, ldraw, parts, physical, portfolio
from . import seated_figure as rig
from .build import Draft


def donor():
    row = portfolio.catalog()[rig.SOURCE]
    model = []
    for line in portfolio.placements(row):
        c, x, m, n = ldraw.read1(line)
        model.append(ldraw.Instance(n.removesuffix(".dat"), c, x, m))
    if portfolio.fingerprint(model, ordered=True) != rig.ORDER:
        raise ValueError("Reviewed figure placement order changed")
    return model


def compile_edits(commands):
    first, *edits = commands
    if len(first) != 2 or first[1] not in ("rest", "wave", "guard") or len(edits) > 120:
        raise ValueError("Expected pose rest, wave or guard and at most 120 edits")
    model = donor()
    rig.pose(model, first[1])
    count = len(model)
    removed = set()
    equipped = set()
    for cmd in edits:
        match cmd:
            case ["wear", str(item), int(primary), int(trim)]:
                if (
                    item in equipped
                    or primary not in parts.palette()
                    or trim not in parts.palette()
                ):
                    raise ValueError("Use each equipment type once with valid colors")
                equipped.add(item)
                start = len(model)
                if item == "gloves":
                    removed.update(rig.gloves(model, primary))
                elif item == "helmet":
                    removed.update(rig.helmet(model, primary, trim))
                elif item == "pack":
                    rig.backpack(model, primary, trim)
                else:
                    raise ValueError("Unknown equipment")
                if any(
                    p.color in (16, 24) or p.color not in parts.colors(p.part)
                    for p in model[start:]
                ):
                    raise ValueError("Equipment finish unavailable")
            case ["tintRange", int(a), int(b), int()] | ["omitRange", int(a), int(b)]:
                if not 0 <= a <= b < count:
                    raise ValueError("Invalid reference range")
                if cmd[0] == "omitRange":
                    removed.update(range(a, b + 1))
                else:
                    for piece in model[a : b + 1]:
                        if cmd[3] in parts.colors(piece.part):
                            piece.color = cmd[3]
            case [
                "fitLocal",
                int(host),
                str(n),
                int(c),
                int(x),
                int(y),
                int(z),
                *turns,
            ]:
                if (
                    not 0 <= host < count
                    or len(turns) > 3
                    or any(type(v) != int or v % 90 for v in turns)
                ):
                    raise ValueError("Invalid frame or rotation")
                if n not in parts.APPROVED or c not in parts.colors(n):
                    raise ValueError(f"Unavailable part/color {n} {c}")
                if max(abs(x), abs(y), abs(z)) > 320:
                    raise ValueError("Local offset exceeds 320 LDU")
                turn = np.eye(3)
                for angle, axis in zip(turns, (1, 0, 2), strict=False):
                    turn = turn @ rig.rotation(angle, axis).round()
                rig.add(model, host, n, c, [x, y, z], turn)
            case _:
                raise ValueError(f"Bad figure edit {str(cmd)[:140]}")
    if len(removed) > 36 or len(model) == count:
        raise ValueError("Keep the reference anatomy and add a new assembly")
    indexed = {i: p for i, p in enumerate(model) if i not in removed}
    assembly = rig.supported(indexed)
    report, _, order, _ = physical.analyze(assembly)
    report["figure_adaptation"] = {
        "source": rig.SOURCE,
        "pose": first[1],
        "equipment": sorted(equipped),
        "retained": count - len(removed),
        "removed": sorted(removed),
        "additions": [{"id": p.part, "color": p.color} for p in model[count:]],
    }
    return Draft(assembly, report, order, [], report, assembly)


def inventory():
    rows = []
    for n in sorted(parts.APPROVED):
        if not parts.colors(n) or not n.isdigit() and not n[:-1].isdigit():
            continue
        try:
            spec = parts.profile(n)
            if max(spec.width, spec.depth) > 6 or not len(spec.sockets):
                continue
            label = export.title(n)
        except (ValueError, OSError):
            continue
        colors = sorted(
            parts.colors(n) & {0, 1, 2, 4, 14, 15, 19, 25, 28, 70, 71, 72, 272, 320}
        )
        if colors:
            rows.append(
                f"{n} {label} xz={round(spec.high[0] - spec.low[0])}x{round(spec.high[2] - spec.low[2])} y={round(spec.low[1])}..{round(spec.high[1])} colors {','.join(map(str, colors))}"
            )
    return "\n".join(rows)


def frames():
    model = donor()
    rows = []
    for i, p in enumerate(model):
        ref = 128 if i >= 124 and i != rig.NECK else 55
        base = model[ref]
        pos = np.rint(base.matrix.T @ (p.xyz - base.xyz)).astype(int).tolist()
        rows.append(f"{i} {p.part} {export.title(p.part)} c{p.color} {pos}")
    return "\n".join(rows)


def compatible(design):
    import re

    plan = getattr(design, "feature_plan", None) or {}
    if (
        plan.get("domain") != "figure"
        or not design.o.workshop
        or design.o.strategy != "G"
    ):
        return False
    from . import study_edits

    name = study_edits.candidate(design)
    # A local rig is usable only on the selected drawing with its exact joint frames.
    row = portfolio.catalog().get(rig.SOURCE, {})
    if not name or row.get("parent") != "reviewed-" + name:
        return False
    if re.search(
        r"\b(standing|stand|running|walking|striding|upright|lying|full.length|kneeling|jumping)\b",
        design.o.prompt,
        re.IGNORECASE,
    ):
        return False
    try:
        donor()
    except (OSError, ValueError, KeyError):
        return False
    return True


def instructions():
    return (
        """You are a LEGO designer customizing a measured articulated figure. Output only a short Lua program. The user's short occupation or character prompt controls design. The generic construction reference has no presets for the new equipment. Invent the characteristic shapes using small parts. Keep the face, limbs, compact scale and joints. Use the supplied seated pose unless user explicitly requires otherwise. Inferred details and poses in studies are optional, ignore incompatible background, tools, other subjects. Keep this single model original and recognizable. Give it strong color blocking, accents on limbs and torso, and build a distinctive accessory from scratch, using curves or slopes and real connections. No placeholders or mere recolors.
This program exclusively uses the following commands. Do not use ordinary workshop helpers or other commands.
adaptFigure("rest") once first (or "wave" or "guard"). The donor includes its seat.
wear("pack",primaryColor,trimColor) for a backpack, "gloves" for padded fists or "helmet" for a full enclosed visor helmet, only if appropriate. These optional measured attachments each fit once. Alternatively build original equipment with fitLocal.
tintRange(first,last,color) inclusive original part indices, skips unavailable colors. Individual indices allowed by repeating index. Leave facial features visible.
omitRange(first,last) remove original decoration you replace, up to 36 pieces. Keep load-bearing connections.
fitLocal(hostIndex,"partID",color,x,y,z,yaw,pitch,roll) adds ONE actual part. Use any original donor index as a coordinate frame, even if removed. All coordinates absolute within that local frame, not relative to previous addition. Last three optional angles in degrees, matrix Ry(yaw)*Rx(pitch)*Rz(roll), right handed. No other syntax except ordinary Lua. Each part must attach to real exposed studs without overlapping anything. Keep equipment compact. Spend most of your design effort on one signature feature. Use only offered stock IDs, directions and available colors. Do not use studs on smooth tops.
LDraw units: 20 per stud, 8 per plate, 24 per brick. Part origin is horizontal center, Y DOWN. Use the measured xz dimensions in LDU at yaw=0, even if the part name suggests a different orientation. Yaw=90 swaps X/Z. Sit a part with high Y=8 on a y=0 surface by placing origin at y=-8. Low Y is the new top surface. For curved parts y=-16..0 place origin at contact plane. 15068 slopes up toward +Z, socket row at local Z=-10, second row is recessed. 87087 has side stud pointing -Z at y=10. Color codes 0 black 1 blue 2 green 4 red 14 yellow 15 white 19 tan 25 orange 28 olive 70 brown 71 light gray 72 dark gray 272 navy.
Reference anatomy in original index order: 0..38 hips and thighs, 39..52 legs and boots, 53..94 torso, 95..123 arms, 124..147 face/head except neck 142. Be careful with orientations. Coordinates below rounded, in frame 55 for body (+Y outward back, +X upward) and frame 128 for head (+Z toward nose, -Y up, X across). The two upward studs of 128 at (+/-10,0,0) are under hair. Keep face, bracket and socket. For new coverings clear obstructing hair first. Face projects forward to z=65 near y=0. Try a simple first construction. The verification loop will report conflicts so you can improve it. Preserve joints. Produce complete Lua with comments identifying each local assembly.
Donor inventory (index part description color and relative position):\n"""
        + frames()
        + "\nAvailable additions (part, shape, vertical extent, available colors):\n"
        + inventory()
    )


def draft(design, items, retry=False):
    from . import adaptation, provider

    system = instructions()
    commands = "the figure commands"
    if message := getattr(design, "assembly_guidance", ""):
        system += "\nAdditional authorized figure command. " + message
        commands += " and graft"
    design.sys = system
    (design.path / "figure-system.txt").write_text(system)
    items = [
        *items,
        provider.say(
            f"Design the requested character on the supplied editable donor. Only use {commands}. Use the requested identity, not an incidental reference subject. User request: "
            + design.o.prompt
        ),
    ]
    return adaptation.fit(design, items, rig.SOURCE, "figure", retry)
