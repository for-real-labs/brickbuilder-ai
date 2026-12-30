"""Compose new silhouettes from the workshop's existing section mounts."""

import json
import re
from collections import Counter

from . import ldraw, portfolio
from .figure import BASIC

# These describe the construction lineage, not exact part transfers.
FAMILIES = {
    "bird": {
        "pigeon": r"pigeons?|rock dove|white dove",
    },
    "woodland": {
        "palm": r"palm(?:s| tree)?|coconut tree",
        "blossom": r"cherry blossom|sakura|flowering cherry|cherry tree",
        "winter-fir": r"(?:snow|winter|frost)\w*[^.\n]{0,50}(?:pine|spruce|fir|conifer)|(?:pine|spruce|fir|conifer)[^.\n]{0,50}(?:snow|winter|frost)\w*",
    },
    "figure": {
        "officer": r"police officer|policeman|policewoman|patrol officer|cop|officer"
    },
    "architecture": {
        "glass-house": r"carport|mid[- ]century|glass facade",
        "timber-house": r"clapboard|timber cottage|scandinavian|nordic|(?:two|2)[- ]stor(?:y|ey) (?:[a-z]+ ){0,2}(?:cottage|house)",
    },
}
BASES = {
    "pigeon": "ring-necked-pheasant",
    "palm": "fir-layered",
    "blossom": "maple-slender",
    "winter-fir": "fir-layered",
    "officer": "waters-edge-seated-figure",
    "glass-house": "mountain-a-frame",
    "timber-house": "autumn-lakehouse",
}


# Unnamed subjects can share a construction when multiple defining features agree.
# Keep explicit subject matches ahead of this fallback. A lone accessory is weak evidence.
FORMS = {
    "bird": {
        "pigeon": (
            r"short (?:legs|feet)",
            r"folded wings",
            r"(?:wing bars|barred|striped)",
        )
    },
    "figure": {"officer": (r"uniform", r"peaked cap", r"badge|duty belt")},
    "woodland": {
        "palm": (r"fronds", r"leaning|curved|arching", r"trunk"),
        "blossom": (r"pink", r"blooms|blossoms", r"branches|branching|canopy"),
        "winter-fir": (r"snow|frost", r"needles|evergreen", r"tiers|tiered|layered"),
    },
    "architecture": {
        "glass-house": (
            r"flat roof|low[- ]pitched",
            r"glass|glazed",
            r"parking bay|covered parking",
        ),
        "timber-house": (
            r"gable|gabled",
            r"siding|timber",
            r"paired windows|white trim",
        ),
    },
}


def by_form(text, domain):
    for name, cues in FORMS.get(domain, {}).items():
        if all(re.search(r"\b(?:" + cue + r")\b", text, re.IGNORECASE) for cue in cues):
            return name
    return None


def size(text, small, normal, large):
    if re.search(
        r"\b(?:taller|tall|large|larger|bigger|giant|towering|oversized)\b", text
    ):
        return large
    if re.search(r"\b(?:smaller|small|short|compact|miniature|dwarf)\b", text):
        return small
    return normal


def bird(text):
    pale = "white dove" in text or "white pigeon" in text
    wing, back, chest, neck, ring, band = (
        (15, 15, 15, 15, 15, 15) if pale else (71, 72, 71, 3, 85, 0)
    )
    tail = 14 if "long tail" in text else 10
    short = "false" if "long legs" in text else "true"
    bars = "false" if pale or "plain wings" in text else "true"
    compact = "false" if "upright" in text else "true"
    return f"""section("Feet")
local y=walkingFeet(0,2,0,4,4,{short})
section("Keel")
local neck=archedKeel(0,0,y,{chest},{chest},{back})
section("Chest")
ovalBreast(0,10,y+7,{chest},{neck})
section("Wings")
sweptWing(-1,7,y+7,"L",{back},{wing},{band},{bars})
sweptWing(0,7,y+7,"R",{back},{wing},{band},{bars})
section("Head")
roundedHead(0,9,neck,{wing},{wing},0,{ring},{15 if pale else 288},{compact})
section("Tail")
trailingTail(0,0,y+9,{back},{back},{band},{tail})
"""


def uniform(text, color):
    rise = size(text, 20, 25, 30)
    if "extra tall" in text:
        rise = 35
    upper = rise // 5 - 1
    forearm = 4 if rise == 20 else 6
    angle = 95 if "raised" in text else 53
    shirt = color(text, "uniform|jacket|shirt", 272)
    skin = color(text, "skin", 19)
    return f"""local shirt,skin,gold={shirt},{skin},297
local waist=uniformLegs({rise},72)
local shoulder=serviceJacket(waist,shirt,gold)
section("Arms")
jointArm(-7,0,shoulder,"L",{upper},{forearm},21,shirt,shirt,skin,"cuff")
jointArm(5,0,shoulder,"R",{upper},{forearm},{angle},shirt,shirt,skin,"cuff")
local cap=portraitHead(shoulder,skin)
peakedCap(cap,shirt,gold)
"""


def house(name, text, color):
    text = text.replace("navy blue", "navy")
    door = color(text, "(?:front |entry )?door", 14 if name == "glass-house" else 272)
    if name == "glass-house":
        depth = 18 if "deep carport" in text else 14
        span = 18 if "double carport" in text else 14
        return f"glassPavilion({depth},{span},{color(text, 'walls?|stucco', 15)},{door},{color(text, 'roof', 72)})\n"
    levels = (
        3
        if re.search(r"\b(three|3)[- ]stor", text)
        else 1
        if re.search(r"\b(single|one|1)[- ]stor", text)
        else 2
    )
    width = 24 if "wide cottage" in text else 20
    roof = color(text, "(?:tiled |gable )?roof", 0)
    wall = color(text, "(?:horizontal |timber )?(?:siding|walls?|clapboard|cottage)", 4)
    pitch = (
        30
        if re.search(r"\b(?:shallow|low.pitch(?:ed)?) (?:gable |pitched )?roof", text)
        else 45
    )
    flue = (
        "true"
        if "chimney" in text and not re.search("no chimney|without a chimney", text)
        else "false"
    )
    return f"""local w,d={width},14
local top=timberStoreys(w,d,{levels},{wall},{door})
gable(0,0,top,w,d,{pitch},{roof},15,{wall},{{flue={flue},brickStack=70,rib=0}})
"""


def tree(name, text):
    if name == "palm":
        n = size(text, 4, 6, 8)
        return f"""section("Sand")
box(-4,-4,0,10,10,2,19)
palmTree(2,{n},18)
"""
    if name == "blossom":
        text = re.sub(r"\bsmall garden\b", "garden", text)
        h = size(text, 38, 46, 64)
        return f"""section("Garden")
box(-5,-5,0,12,12,2,330)
section("Blossoms")
woodland(0,0,2,{h},"maple",{{13,5,15,13,5}},19,70,"layered")
section("Garden plants")
understory(-5,-5,2,288,13)
understory(1,0,2,288,5)
"""
    h = size(text, 48, 74, 95)
    return f"""section("Snow bank")
box(-3,-3,0,8,8,2,15)
section("Spire")
woodland(0,0,2,{h},"fir",{{288,15,288,15,15}},21,70,"layered")
"""


def program(name, text, color):
    if name == "officer":
        return uniform(text, color)
    if name == "pigeon":
        return bird(text)
    if name in FAMILIES["architecture"]:
        return house(name, text, color)
    return tree(name, text)


def compare(row, model):
    """Measure reuse with quantities. Same design IDs need not mean identical placements."""
    original = Counter(portfolio.placement_ids(row))
    built = Counter(piece.part for piece in model)

    def shaped(counts):
        return round(
            100 * sum(n for k, n in counts.items() if k not in BASIC) / counts.total(),
            1,
        )

    low, high = ldraw.bounds(model)
    return {
        "reference_pieces": original.total(),
        "reference_shaped_percent": shaped(original),
        "shaped_percent": shaped(built),
        "reference_dimensions_ldu": row["dimensions_ldu"],
        "dimensions_ldu": (high - low).round(2).tolist(),
        "shared_parts": sum((original & built).values()),
        "shared_designs": sorted(original.keys() & built.keys()),
    }


def revision(path, draft):
    """Measure the actual revision separately from the optional study."""
    file = path / "premium-study/study.json"
    if not file.exists() or not draft.parts:
        return None
    study = json.loads(file.read_text())
    source = study.get("source")
    if "comparison" not in study or source not in {
        "reviewed-" + name for name in BASES.values()
    }:
        return None
    return {"source": source, **compare(portfolio.catalog()[source], draft.parts)}
