"""Build editable alternatives from the ten curated Premium sources."""

import json
import logging
import re

from . import audit, export, portfolio, provider, techniques, variations
from .materials import ALIASES
from .paths import ROOT, write_json
from .repair import construct
from .reviewed_build import STYLES

CARS = ("classic-turbo", "mustang-2020")
TREES = ("fir-layered", "maple-slender")
# Specific names take priority over a generic search result within that family.
SUBJECTS = {
    "car": {"classic-turbo": r"911|porsche", "mustang-2020": r"mustang"},
    "bird": {
        "display-peacock": r"peacock|peafowl",
        "ring-necked-pheasant": r"pheasant",
        "toco-toucan": r"toco toucan",
        "perched-toucan": r"perched toucan|toucan on a perch",
    },
    "architecture": {
        "autumn-lakehouse": r"lake ?house|lakeside cabin",
        "mountain-a-frame": r"a[ -]frame",
    },
    "woodland": {"fir-layered": r"fir|spruce|pine|conifer", "maple-slender": r"maple"},
}
DETAILS = {
    "twin-flue": r"(?:twin|double|two) (?:flues?|chimneys?)",
    "tall-flue": r"(?:tall|raised|high|taller) (?:stone |round )?(?:chimney|flue)",
    "round-spots": r"(?:round|circular|dotted) (?:[a-z]+ )?(?:spots|eyespots|dots)",
    "ridged-bill": r"(?:ridged|angular) (?:[a-z]+ )?(?:bill|beak)",
    "rounded-bill": r"(?:round(?:ed)?|curved) (?:[a-z]+ )?(?:bill|beak)",
    "raised-bands": r"(?:banded|raised|striped) (?:[a-z]+ )?(?:bands|tail)",
}
PAINT = {
    **{name: ids[0] for name, ids in ALIASES.items()},
    "white": 15,
    "black": 0,
    "teal": 3,
    "purple": 85,
    "brown": 70,
    "dark green": 288,
    "dark red": 320,
    "dark gray": 72,
    "lime": 27,
}
REGIONS = {
    "bill": "bill|beak",
    "spots": "spots|eyespots|dots",
    "wing": "wings?",
    "wings": "wings?",
    "body": "body|breast",
    "walls": "walls?|siding",
    "roof": "roof|roofing",
    "tail": "tail|bands",
}


def select(text, domain=None, preferred=None):
    groups = SUBJECTS.values() if domain is None else [SUBJECTS.get(domain, {})]
    for family, options in variations.FAMILIES.items():
        if domain is None or domain == family:
            for key, pattern in options.items():
                if re.search(r"\b(?:" + pattern + r")\b", text, re.IGNORECASE):
                    return key
    for group in groups:
        for key, pattern in group.items():
            if re.search(r"\b(?:" + pattern + r")\b", text, re.IGNORECASE):
                return key
    if match := variations.by_form(text, domain):
        return match
    return preferred if any(preferred in group for group in groups) else None


def color(text, nouns, default=None):
    names = "|".join(sorted(PAINT, key=len, reverse=True))
    match = re.search(
        r"\b("
        + names
        + r")[- ](?:(?:2020|ford|racing|center|hood|round|curved|rounded|ridged|raised|banded|toco|perched|metal|tiled) ){0,3}(?:"
        + nouns
        + r")\b",
        text,
    )
    return PAINT[match[1]] if match else default


def car(name, text):
    # Edit checked-in helper arguments, never interpolate raw user text into Lua.
    code = (ROOT / "examples" / (name + ".lua")).read_text()
    stripe = color(text, "stripes?")
    if name == "classic-turbo":
        paint = color(text, "porsche|911|body|coupe", 15)
        edits = {
            "0,-22,15,0": f"0,-22,{paint},0",
            "25,nil,": f"25,{stripe if stripe is not None else 'nil'},",
            "z,19,28,black": f"z,{color(text, 'seats?|interior', 19)},28,black",
        }
    else:
        paint = color(text, "mustang|body|fastback", 4)
        vents = (
            "false"
            if re.search(r"\b(smooth hood|unvented|no vents)\b", text)
            else "true"
        )
        edits = {
            "4,0,72,80": f"{paint},0,72,80",
            "true,nil,graphite": f"{vents},{stripe if stripe is not None else 'nil'},graphite",
            "40,19,black": f"40,{color(text, 'seats?|interior', 19)},black",
        }
    for old, new in edits.items():
        if code.count(old) != 1:
            raise ValueError("Car template changed")
        code = code.replace(old, new)
    # Keep the original helper layout but remove stale color names from the source.
    code = code.partition("\n")[2].replace(
        'section("tan interior")', 'section("interior")'
    )
    return re.sub(r"\b(?:white|red)\b", "bodyPaint", code)


def tree(name, text):
    kind, style = name.split("-")
    height = re.search(r"\b(\d{1,3})[- ]plates?\b", text)
    h = (
        int(height[1])
        if height
        else 74
        if "tall" in text
        else 48
        if "short" in text
        else 60
    )
    if not 28 <= h <= 125:
        raise ValueError("Requested tree height is outside this canopy recipe")
    foliage = color(text, "canopy|leaves|foliage|needles")
    palette = "nil" if foliage is None else "{" + ",".join([str(foliage)] * 5) + "}"
    if foliage is None and kind == "maple" and "spring" in text:
        palette = "{2,288,2,27,2}"
    return (
        f'section("Root plate")\nplate(0,0,0,4,4,70)\nsection("Crown and branches")\n'
        f'woodland(1,1,1,{h},"{kind}",{palette},19,70,"{style}")\n'
    )


def program(name, text):
    text = text.lower()
    if name in variations.BASES:
        return variations.program(name, text, color)
    if name in CARS:
        return car(name, text)
    if name in TREES:
        return tree(name, text)
    detail, materials = STYLES[name]
    requested = r"\b(?:" + DETAILS[detail] + r")\b"
    if not re.search(requested, text) or re.search(
        r"\b(?:without|no|omit) (?:a )?" + requested, text
    ):
        detail = "original"
    args = [name, detail]
    for section in materials:
        paint = color(text, REGIONS.get(section, section))
        if paint is not None:
            args.extend([section, paint])
    return "reviewedModel(" + ", ".join(map(json.dumps, args)) + ")\n"


def build(folder, name, text):
    code = program(name, text)
    methods = []
    draft = construct(code, methods=methods)
    if not draft.ready():
        raise ValueError(f"Unverified {name} adaptation: {draft.report['errors'][:2]}")
    output = folder / "verified"
    export.export(
        draft,
        output,
        name.replace("-", " ").title() + " · Premium adaptation",
        size=850,
    )
    stats = audit.verify(output)
    (output / "design.lua").write_text(code)
    key = "reviewed-" + variations.BASES.get(name, name)
    library = portfolio.catalog()
    sections = sorted({p.section for p in draft.parts})
    # A lesson associated with a source is distinct from an executed Lua helper.
    lessons = [
        k
        for k, row in library.items()
        if k.startswith("lesson-" + variations.BASES.get(name, name) + "-")
        and row.get("studies")
    ]
    record = {
        "source": f"examples/{name}.lua" if name in CARS else key,
        "sections": sections,
        "operations": draft.changes,
        "related_lessons": lessons,
        "executed": techniques.applied(methods, code),
        "parts": stats["parts"],
        "guide_steps": stats["guide_steps"],
        "assembly_verified": stats["assembly"]["replay_verified"],
    }
    if name in variations.BASES:
        record["comparison"] = variations.compare(library[key], draft.parts)
    write_json(folder / "study.json", record)
    return record


def preferred_source(plan):
    """Use a selected whole model first, then a matching reviewed section parent."""
    studies = plan.get("studies", {})
    keys = [studies.get("model", {}).get("id")]
    keys.extend(row.get("parent") for row in studies.get("sections", []))
    for key in keys:
        if isinstance(key, str) and key.startswith("reviewed-"):
            name = key.removeprefix("reviewed-")
            if name in SUBJECTS.get(plan.get("domain"), {}):
                return name
    return None


def evidence(design):
    plan = getattr(design, "feature_plan", None) or {}
    domain = plan.get("domain")
    if not (
        design.o.workshop
        and design.o.strategy == "G"
        and (domain in SUBJECTS or domain in variations.FAMILIES)
    ):
        return []
    try:
        preferred = preferred_source(plan)
        manifest = design.path / "body-study/coupe-example.json"
        if domain == "car" and manifest.exists():
            source = json.loads(manifest.read_text()).get("source")
            preferred = next(
                (key for key in CARS if source == f"examples/{key}.lua"), None
            )
        text = "\n".join(
            [
                design.o.prompt,
                *[
                    r.get("section", "") + " " + r["detail"]
                    for r in design.target
                    if r.get("source") in ("request", "photo")
                ],
            ]
        )
        name = select(text, domain, preferred)
        if not name:
            return []
        folder = design.path / "premium-study"
        report = build(folder, name, text)
        output = folder / "verified"
        edits = ""
        if name in variations.BASES:
            edits = (
                "The following program is a fresh composition of compatible sections. "
                "Keep working joints and mounting heights. Use this as your first revision when "
                "it matches the subject, or change the dimensions, colors and sections as needed. "
            )
        if name in STYLES:
            shape, materials = STYLES[name]
            edits = (
                f"Use reviewedModel alone with detail original or {shape}, then optional section and "
                f"LDraw color pairs for {', '.join(materials)}. Existing trim and unavailable colors stay unchanged. "
            )
        return [
            provider.say(
                f"Editable Premium assembly from {name}, {report['parts']} pieces, passed instruction replay. "
                "Use this complete program when it fits the brief. Adapt features or replace it freely. "
                "Subject, scale and part limit take priority. Recheck every change. "
                + edits
                + "\n"
                + (output / "design.lua").read_text()
            ),
            provider.image_block(output / "angle.png", 640),
        ]
    except (ValueError, KeyError, RuntimeError, OSError):
        logging.getLogger(__name__).warning(
            "Skipping incompatible Premium assembly", exc_info=True
        )
        return []


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Adapt and replay one curated Premium build locally"
    )
    parser.add_argument("--prompt", required=True)
    parser.add_argument(
        "--example", choices=[*CARS, *TREES, *STYLES, *variations.BASES]
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    name = args.example or select(args.prompt)
    if name is None:
        parser.error("Name a supported subject in the prompt or choose --example")
    result = build(args.output, name, args.prompt)
    print(
        name, result["parts"], "pieces,", result["guide_steps"], "verified guide steps"
    )
