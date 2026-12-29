"""Search hints describe possible uses. Only the physical registry decides fit."""

import json
import re
from collections import defaultdict
from functools import cache

from . import backfill
from .paths import REF
from .part_roles import ROLES, family

# Curated uses where the catalog label describes the mold, not its design role.
USES = {
    "15462":"cross shaft drivetrain transmission stopped retaining shoulder 5l",
    "32073":"straight shaft drive drivetrain cross transmission gear spindle 5l",
    "87083":"cross shaft drivetrain spindle retained stop shoulder 4l",
    "32123":"spacer retaining collar shaft bearing sleeve axle stop bushing",
    "3749":"hybrid connector shaft smooth free spinning pivot axle pin",
    "design8b7ead9c74e9":"technic beam joint slotted friction connector long 3l crossbar",
    "designcf9bba95f047":"technic receiver linkage articulation towball ball joint connector",
    "designccd9ef5e9bd1":"technic short friction peg beam connector half width",
    "design43ff3605d864":"technic air piston pressure compressor actuator pneumatic cylinder",
    "design37cfe5fe2499":"technic wedge tool removal disassembly pry lever",
    "designd8b42f8ac058":"technic pliers removal tool puller grip disassembly",
    "11269":"helmet mask visor face armour shield costume robotic head",
    "87747": "fang tusk talon spike tapered",
    "983": "human figure palm fingers grasp grip holding wrist",
    "3626b": "human figure face skull neck cylindrical",
    "30375": "humanoid chest abdomen body shoulders robot",
    "30377": "humanoid elbow shoulder forearm robot",
    "30362a": "humanoid knee ankle foot robot",
    "27261": "foot feet shoes toes claws talons",
    "93222": "angler fisherman casting pole fishing tackle",
    "64648": "angler fisherman catch seafood trout aquatic animal",
    "98138p07": "printed iris pupil eye face animal character creature cartoon gaze sight round dot",
    "98138": "pupil iris eye button spot rivet round",
    "4073": "button spacer eye cylindrical",
    "54200": "eyebrow beak tooth wedge triangular",
    "30374": "shaft pole railing handle thin cylindrical",
    "3062b": "pillar column post cylindrical hollow stud",
    "15712": "grip handle holder horizontal clamp",
}

GROUPS = (
    (r"^plate\b", "base layer foundation platform"),
    (r"^brick\b", "wall block structural"),
    (r"^tile\b", "surface finish trim"),
    (r"^panel\b", "wall divider side"),
    (r"^(?:pane|glass|window)\b", "window glazing opening"),
    (r"^(?:bar|hose)\b", "rod rail pipe"),
    (r"^technical\b", "mechanism technic"),
    (r"^bracket\b", "sideways offset support"),
    (r"^cone\b", "taper nose tip"),
    (r"^cat\b", "pet feline animal"),
    (r"^container\b", "storage cargo"),
    (r"^turntable\b", "rotate swivel pivot"),
    (r"^wheel cover\b", "hubcap vehicle"),
    (r"^figure\b", "minifig character"),
    (r"^accessories\b", "ornament decoration"),
    (r"^vehicle\b", "automotive transport"),
    (r"^fence\b", "rail barrier"),
    (r"^antenna\b", "aerial mast"),
    (r"^flag\b", "banner pennant"),
    (r"^arm\b", "limb shoulder elbow"),
    (r"^figure, hair\b", "hairstyle wig scalp human head"),
    (r"^figure, (?:headgear|helmet)", "hat head wearable human"),
    (r"^figure, utensil", "accessory handheld"),
    (r"\b(?:tyre|tire)\b", "rubber tread vehicle wheel"),
    (r"^wheel (?!cover)", "hub rim vehicle"),
    (r"\b(?:windscreen|windshield)\b", "canopy cockpit windshield glazing window"),
    (r"^plant\b", "foliage botanical vegetation"),
    (r"\bclip\b", "clamp grip holder"),
    (r"\bhinge\b", "pivot fold articulation"),
    (r"\b(?:round|cylinder)\b", "circular"),
    (r"\b(?:slope|wedge)\b", "angled incline taper"),
    (r"\b(?:curved|arch)\b", "arc rounded"),
    (r"\bdish\b", "bowl concave saucer"),
    (r"\bgear\b", "cog drivetrain"),
)


@cache
def study_tags():
    """Import only explicit per-ID phrases from local example briefs."""
    result = defaultdict(set)
    for path in sorted((REF / "portfolio").glob("*.json")):
        brief = json.loads(path.read_text())
        for section in brief.get("sections", []):
            if not isinstance(section, dict):
                continue
            for item in [section, *section.get("techniques", [])]:
                if not isinstance(item, dict):
                    continue
                for number, phrases in item.get("part_keywords", {}).items():
                    result[number].update(phrases)
    return result


def keywords(number, name):
    hints = [USES.get(number, "")]
    hints.extend(
        tags for pattern, tags in GROUPS if re.search(pattern, name, re.IGNORECASE)
    )
    hints.extend(sorted(study_tags().get(number, ())))
    row = backfill.measurements().get(number, {})
    hints.extend(sorted({p[0].replace("_", " ") for p in row.get("ports", ())}))
    if row.get("bounds"):
        low, high = row["bounds"]
        short, middle, long = sorted(b - a for a, b in zip(low, high, strict=True))
        if long >= 3 * middle:
            hints.append("long narrow")
        elif middle >= 3 * short:
            hints.append("flat thin")
        elif long < 1.5 * short:
            hints.append("compact")
        else:
            hints.append("elongated")
    if row.get("studs"):
        hints.append("studded")
    return " ".join(" ".join(hints).split()) or ROLES.get(family(name), "")
