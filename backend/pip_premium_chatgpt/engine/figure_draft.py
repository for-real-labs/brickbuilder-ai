"""Compose an editable reference draft before the workshop writes its Lua program."""

import json
import logging
import re
from dataclasses import asdict, dataclass

from . import (
    audit,
    export,
    figure,
    ldraw,
    physical,
    portfolio,
    provider,
    seated_figure,
    study_plan,
)
from .build import Draft
from .paths import write_json


@dataclass(frozen=True)
class Style:
    pose: str
    vest: int | None = None
    shorts: int | None = None
    skin: int | None = None
    hair: int = 0
    gloves: int | None = None
    suit: int | None = None
    helmet: bool = False
    pack: bool = False
    stripe: int = 4
    visor: int = 0


COLORS = {
    "dark brown": 308,
    "olive-brown": 28,
    "red": 4,
    "green": 2,
    "blue": 1,
    "black": 0,
    "white": 15,
    "yellow": 14,
    "orange": 25,
    "grey": 71,
    "gray": 71,
    "brown": 70,
    "olive": 28,
    "tan": 19,
}


def interpret(prompt, features):
    """Read independent cues in brief order. Exclude guesses and example descriptions."""
    text = "\n".join(
        [
            prompt,
            *[f["detail"] for f in features if f.get("source") in {"request", "photo"}],
        ]
    ).lower()

    def color(noun, default=None):
        match = re.search(
            r"\b(" + "|".join(COLORS) + r") (?:[a-z-]+ ){0,2}(?:" + noun + r")\b", text
        )
        return COLORS[match[1]] if match else default

    def wants(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", text)) and not re.search(
            r"\b(?:no|without|omit) (?:a |an )?(?:[a-z-]+ ){0,2}(?:" + pattern + r")\b",
            text,
        )

    boxing = wants("boxer|boxing gloves|padded fists")
    space = wants("astronaut|space ?suit|cosmonaut")
    wave = wants("wav(?:e|es|ing)|raised hand")
    vest = color("vest|jacket|shirt")
    shorts = color("shorts|trousers|pants")
    pack = wants("backpack|life-support pack")
    helmet = wants("visor|space helmet") or (
        space and not re.search(r"\b(no|without|omit) (a )?helmet\b", text)
    )
    if not (
        boxing
        or space
        or pack
        or helmet
        or wave
        or vest is not None
        or shorts is not None
    ):
        return None
    return Style(
        pose="wave" if wave else "guard" if boxing or wants("guard") else "rest",
        vest=vest,
        shorts=shorts if shorts is not None else (2 if boxing else None),
        skin=color("skin", 19) if boxing else None,
        hair=color("hair", 0),
        gloves=color("gloves|fists", 4) if boxing and wants("gloves|fists") else None,
        suit=color("space ?suit|suit", 15) if space else None,
        helmet=helmet,
        pack=pack,
        stripe=color("stripes?|trim", 4),
        visor=color("visor", 0),
    )


def program(style):
    values = [
        style.pose,
        style.vest,
        style.shorts,
        style.skin,
        style.hair,
        style.gloves,
        style.suit,
        int(style.helmet),
        int(style.pack),
        style.stripe,
        style.visor,
    ]
    args = ", ".join(json.dumps(v if v is not None else -1) for v in values)
    return f"-- Seated figure adapted from Nick Lever, Together by the Water’s Edge\nseatedFigure({args})\n"


def compile_figure(args):
    """Decode a bounded workshop command and plan the entire model with its supports."""
    if len(args) != 11 or args[0] not in ("guard", "rest", "wave"):
        raise ValueError("Expected seatedFigure pose and ten options")
    if any(type(v) is not int for v in args[1:]) or any(
        v not in (0, 1) for v in args[7:9]
    ):
        raise ValueError("Expected integer colors and binary helmet and pack flags")
    values = list(args)
    for i in (1, 2, 3, 4, 5, 6, 9, 10):
        if values[i] == -1 and i in (1, 2, 3, 5, 6):
            values[i] = None
        elif values[i] not in ldraw.palette() or values[i] in (16, 24):
            raise ValueError("Unknown figure color")
    style = Style(*values)
    row = portfolio.catalog()[seated_figure.SOURCE]
    model = []
    for line in portfolio.placements(row):
        color, xyz, matrix, name = ldraw.read1(line)
        model.append(ldraw.Instance(name.removesuffix(".dat"), color, xyz, matrix))
    parts = seated_figure.supported(seated_figure.assemble(model, style))
    report, _, order, _ = physical.analyze(parts)
    return Draft(parts, report, order, [], report, parts)


def build(out, source, style):
    """Run the exact editable command through the normal planner, exporter and audit."""
    from .repair import construct

    if source != seated_figure.SOURCE:
        raise ValueError("No rig for selected section")
    code = program(style)
    draft = construct(code)
    if not draft.ready():
        raise ValueError(f"Figure failed planning: {draft.report['errors'][:3]}")
    folder = out / "verified"
    title = (
        "Boxer"
        if style.gloves is not None
        else "Space explorer"
        if style.helmet
        else "Seated figure"
    )
    export.export(draft, folder, f"{title} · adapted from Nick Lever", size=950)
    checked = audit.verify(folder)
    (folder / "design.lua").write_text(code)
    report = {
        "source": source,
        "style": asdict(style),
        "parts": checked["parts"],
        "assembly_verified": checked["assembly"]["replay_verified"],
        "guide_steps": checked["guide_steps"],
        "rectangular": sum(p.part in figure.BASIC for p in draft.parts),
        "curves": sum(p.part in figure.CURVES for p in draft.parts),
    }
    write_json(out / "study.json", report)
    return report


def evidence(design):
    plan = getattr(design, "feature_plan", None)
    if not (
        design.o.workshop
        and design.o.strategy == "G"
        and plan
        and plan.get("domain") == "figure"
        and plan.get("studies")
    ):
        return []
    try:
        choices = study_plan.plan(plan["studies"], "figure")
        source = choices.get("scale", {}).get("id")
        if source != seated_figure.SOURCE:
            return []
        style = interpret(design.o.prompt, design.target)
        if style is None:
            return []
        out = design.path / "reference-draft"
        report = build(out, source, style)
        return [
            provider.say(
                f"Adapted construction study from {source}, {report['parts']} parts including "
                f"{report['rectangular']} plain and {report['curves']} curved or round. "
                "Use this compact limb thickness, side-mounted shaping and joint layout as a starting point. "
                "This seated build with support has passed assembly replay. If compatible, use its complete "
                "program below as the entire design. Edit pose (rest, guard, wave), vest, shorts, skin, hair, "
                "gloves, suit, helmet flag, pack flag, stripe and visor in that order. Use -1 for absent "
                "optional colors and 0/1 for flags. Honor the requested pose, features and scale. "
                + program(style)
                + "Change or discard incompatible details. Use supported connections and verify your own build."
            ),
            provider.image_block(out / "verified" / "angle.png", 640),
        ]
    except (OSError, ValueError, KeyError, RuntimeError):
        logging.getLogger(__name__).warning(
            "Skipping incompatible figure study", exc_info=True
        )
        return []


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Create a seated CAD study without provider calls"
    )
    input_mode = parser.add_mutually_exclusive_group(required=True)
    input_mode.add_argument(
        "--run", type=Path, help="Replay a saved Premium analysis and selection"
    )
    input_mode.add_argument(
        "--prompt", help="Try the seated rig directly with a new brief"
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = seated_figure.SOURCE
    if args.run:
        plan = json.loads((args.run / "feature-studies.json").read_text())
        target = json.loads((args.run / "target.json").read_text())
        choices = study_plan.plan(plan.get("studies", {}), plan["domain"])
        source = choices.get("scale", {}).get("id")
        style = interpret(target["brief"], target["features"])
    else:
        style = interpret(args.prompt, [])
    if not style or source != seated_figure.SOURCE:
        parser.error("No compatible figure study")
    print(build(args.output, source, style)["parts"], "parts, assembly replay verified")
