"""Shared construction vocabulary for set descriptions, parts of sets and worked recipes."""

import re

# Keep groups narrow: a station, for example, could belong to a railway or a fire brigade.
GROUPS = (
    "wing wings wingtip membrane airfoil flapping",
    "dragon wyvern drake",
    "rib ribs spar strut",
    "articulated hinged hinge folding swinging swivel pivot moving movable",
    "attach attachment connector mount mounting joint linkage bracket",
    "claw talon toenail foot feet toes paw",
    "jaw jaws mouth teeth tooth fang fangs snout",
    "tail curled curling curved segmented",
    "head skull face",
    "horn horns tusk tusks",
    "bridge span crossing viaduct",
    "suspension suspender hanger cable cables catenary suspended",
    "wire string rope cable",
    "splice join coupling coupler connector",
    "tower pylon pier support",
    "bracing brace diagonal triangulated truss",
    "road roadway deck roadbed",
    "steam locomotive train railway railroad loco",
    "wagon coach carriage railcar",
    "drive piston connecting linkage rod",
    "gear gearing transmission gearbox",
    "vehicle automobile car auto",
    "truck lorry pickup",
    "windshield windscreen",
    "fender mudguard wheelarch",
    "tire tyre wheel",
    "engine motor powerplant",
    "hood bonnet",
    "ship boat vessel hull marine",
    "bow prow foredeck",
    "airplane aeroplane aircraft plane",
    "seaplane floatplane pontoons pontoon floats",
    "propeller prop airscrew",
    "fuselage airframe",
    "helicopter chopper rotor",
    "spaceship spacecraft starship",
    "robot mech android",
    "lighthouse beacon lightstation",
    "lantern light lamp lighting",
    "castle fortress fort citadel",
    "cottage house home cabin dwelling",
    "stair stairs staircase steps",
    "roof roofing gable",
    "round circular cylinder cylindrical drum",
    "figure character figurine minifigure",
    "vegetation foliage plant tree",
    "rock rocks cliff boulder terrain",
    "water ocean sea waves",
    "diorama vignette scene",
)
_SYNONYMS: dict[str, set[str]] = {}
for _group in GROUPS:
    for _word in _group.split():
        _SYNONYMS.setdefault(_word, set()).update(_group.split())


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def aircraft_query(text: str) -> str:
    """Resolve compound names before the keyword search picks its first subject."""
    # A standalone "bush" in the catalog almost always denotes a Technic bushing.
    text = re.sub(
        r"\bbush[ -]?(?:aircraft|(?:aero|air)?planes?)\b",
        "propeller aircraft",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b(?:float|sea)[ -]?planes?\b", "seaplane", text, flags=re.IGNORECASE
    )
    terms = words(text)
    if (
        "seaplane" not in terms
        and terms & {"plane", "airplane", "aeroplane", "aircraft"}
        and terms & {"pontoons", "pontoon", "floats"}
    ):
        return "seaplane " + text
    return text


def expanded(terms: set[str]) -> set[str]:
    result = terms.copy()
    for word in terms:
        if len(word) > 3 and word.isalpha():
            other = word[:-1] if word.endswith("s") else word + "s"
            result.add(other)
            result.update(_SYNONYMS.get(other, ()))
        result.update(_SYNONYMS.get(word, ()))
    return result
