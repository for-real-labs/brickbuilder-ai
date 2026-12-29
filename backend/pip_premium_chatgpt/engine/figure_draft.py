"""Compose an editable reference draft before the workshop writes its Lua program."""

import json
import logging
import re
from dataclasses import asdict, dataclass

from . import (
    figure,
    import_review,
    ldraw,
    physical,
    portfolio,
    provider,
    seated_figure,
    study_plan,
)
from .paths import write_json
from .render import render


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


def pairs(report, indices):
    return {
        tuple(sorted((indices[i - 1], indices[j - 1])))
        for i, j in report["intersections_before_joint_review"]
    }


def instances(lines):
    return [
        ldraw.Instance(name.removesuffix(".dat"), color, xyz, matrix)
        for color, xyz, matrix, name in map(ldraw.read1, lines)
    ]


def build(out, source, style):
    """Screen the serialized candidate against the exact same donor mates."""
    if source != seated_figure.SOURCE:
        raise ValueError("No rig for selected section")
    row = portfolio.catalog()[source]
    model = instances(portfolio.placements(row))
    baseline = import_review.diagnose(model)
    original_pairs = pairs(baseline, range(len(model)))
    indexed = seated_figure.assemble(model, style)
    lines = [p.line() for p in indexed.values()]
    if len({line.split(" ", 2)[2] for line in lines}) != len(lines):
        raise ValueError("Duplicate reference placement")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "study.ldr"
    content = (
        f"0 Seated study adapted from {source} by {row['author']} | Assembly unverified\n"
        + "\n".join(lines)
        + "\n"
    )
    # Parse the rounded export before publishing it as evidence.
    actual = instances(lines)
    report = import_review.diagnose(actual)
    extra = pairs(report, list(indexed)) - original_pairs
    if (
        extra
        or report["screened_parts"] != len(actual)
        or any(i[1] != "isolated_input" for i in report["issues"])
    ):
        raise ValueError("Unscreened pieces, stock issues or new surface intersections")
    # The whole model can resolve compound joints that isolated part checks cannot.
    # This supplementary diagnostic never authorizes a production export.
    try:
        assembly = physical.analyze(actual, planning=False)[0]
        report["assembly_errors"] = assembly["errors"]
    except ValueError as exc:
        report["assembly_errors"] = [[str(exc)]]
    report.update(
        source=source,
        style=asdict(style),
        rectangular=sum(p.part in figure.BASIC for p in actual),
        curves=sum(p.part in figure.CURVES for p in actual),
        new_intersections=sorted(extra),
    )
    render(actual, (-55, 12), size=950).save(out / "study.png")
    path.write_text(content)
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
                "It is seated and assembly is unverified. Honor the requested pose, features and scale. "
                "Change or discard incompatible details. Use supported connections and verify your own build."
            ),
            provider.image_block(out / "study.png", 640),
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
    print(build(args.output, source, style)["parts"], "parts, assembly unverified")
