"""Reviewed technique notes and mounting examples. Never index customer sessions."""

from pathlib import Path

from ...examples.vocabulary import aircraft_query, expanded, words
from .. import CATALOG

KEYWORDS = {
    "attached diorama details": "seat scenery landscape props accessory stud mount attachment",
    "bird driver": "bird pilot driver cockpit parrot duck figure seated",
    "cable splice": "join cable extension segment string rope coupling axle connector",
    "engine compartment": "motor powerplant engine car hood bay cylinder piston",
    "hinged plane": "wing adjustable angled sloped hinge panel canopy ramp solar sign roof",
    "light aircraft": "airplane aeroplane bush plane floatplane seaplane floats pontoons wing strut airfoil propeller prop radial engine cowling nacelle",
    "molded skull": "skull head bone pirate skeleton ornament",
    "open cockpit": "car convertible roadster supercar driver seat steering dashboard windshield",
    "pinned hanger": "hanger hanging vertical pin cable suspension rod",
    "pinned pylon": "stadium roof pylon mast diagonal brace rigid stay cable stayed support",
    "polar class cutter": "icebreaker polar star sea coast guard ship cutter wagb",
    "sculpted diorama figures": "small people figures human statue sculpture diorama miniature",
    "suspension span": "bridge cables suspended deck suspension span crossing towers vertical hangers mainlines catenary",
    "swept wings": "dragon bat wyvern hinged wings ribbed membrane spread web shoulder fantasy drake",
    "waterline bow": "ship hull boat prow curved waterline bow stem marine",
    "wheel arch": "tire fender mudguard wheel arch well clearance vehicle car truck",
}
# A generic part or an expanded synonym alone is weak evidence for a specialist
# recipe. Require a topic in the actual query before scoring its broader tags.
_TOPICS = {
    "attached diorama details": "diorama scene scenery landscape props prop accessory accessories",
    "bird driver": "driver driving pilot cockpit wheel seated car vehicle",
    "cable splice": "cable cables rope ropes wire wires string splice coupling coupler",
    "engine compartment": "engine engines motor motors powerplant hood bonnet piston pistons",
    "molded skull": "skull skulls skeleton skeletons bone bones",
    "pinned hanger": "hanger hangers hanging suspension suspended cable cables",
}

# A worked application supplements each callable's exact contract and frozen source.
APPLICATIONS = {
    "light aircraft recipe": (
        (
            "Independent mounting examples. For a floatplane use float_gear(0,0,0), belly at y=19, "
            "a cabin roof ending at y=41, and high_wing(0,41,9) above a floor tie "
            "place('3460',14,-4,19,12). Wing shown with braces=False, roundels=True. "
            "Seat radial_motor(0,24,1) on a four-wide shelf. "
            "Adapt the stations and colors to the subject."
        ),
        ("radial.png", "pontoons.png", "airfoil.png"),
    ),
    "swept wings recipe": (
        (
            "Emerald dragon, 2,046 pieces. Beam and both wings shown first, then the full application. "
            "Test on fixture place('3020',2,8,0,0) with skywings(10,1,0)."
        ),
        ("yoke.png", "dragon.png"),
    ),
    "hinged plane recipe": (
        (
            "Angled dragon wing. On fixture place('3020',2,0,0,0) use "
            "f=hinged_plane(0,1,0) then f('3710',2,1.5,1,2). Extend on the returned local grid."
        ),
        ("panel.png",),
    ),
    "suspension span recipe": (
        (
            "5,380-piece Golden Gate application, mainlines(D,70,4). Render then subject photograph. "
            "Use your own deck, towers and surroundings. A shorter black run uses mainlines(D,56,0)."
        ),
        ("bridge.png", "GoldenGateBridge.jpg"),
    ),
}


def _aircraft_component(terms: set[str], limit: int | None) -> bool:
    # The motor is the smallest independent assembly at 24 parts.
    if (limit is not None and limit < 24) or terms & {"jet", "rocket", "boat", "helicopter", "dragon", "bird"}:
        return False
    specific = {"airplane", "aeroplane", "aircraft", "seaplane", "propeller", "airfoil",
                "cowling", "pontoon", "pontoons", "airscrew"}
    return bool(terms & specific or {"radial", "engine"} <= terms or {"high", "wing"} <= terms)


def matching_recipes(query: str, limit: int | None) -> list[str]:
    """Match concepts without requiring the caller to know a recipe name."""
    terms = words(aircraft_query(query))
    aliases = expanded(terms)
    scores = {}
    for name, recipe in CATALOG.items():
        key = name.removesuffix(" recipe")
        if key in _TOPICS and not terms.intersection(_TOPICS[key].split()):
            continue
        tags = words(key + " " + KEYWORDS.get(key, ""))
        if name == "light aircraft recipe" and not _aircraft_component(terms, limit):
            continue
        if (name == "hinged plane recipe" and "airplane" in aliases
                and not terms & {"hinge", "hinged", "adjustable", "folding", "panel", "ramp", "canopy"}):
            continue
        if name == "suspension span recipe" and (
            limit is not None
            or not aliases.intersection({"bridge", "cable"})
            or terms.intersection({"arch", "beam", "drawbridge", "stayed", "footbridge", "micro"})
        ):
            continue
        if name == "swept wings recipe" and (
            (limit is not None and limit <= 291)
            or not aliases.intersection({"dragon", "bat", "wing"})
            or "airplane" in aliases
            or terms.intersection({"seaplane", "jet", "bird", "insect", "folded", "wingless"})
        ):
            continue
        if (
            name == "swept wings recipe"
            and not aliases.intersection({"wing", "shoulder"})
            and terms.intersection(
                {"head", "jaw", "teeth", "horns", "foot", "feet", "leg", "legs", "tail", "claw", "claws"}
            )
        ):
            continue
        # Keep context words such as "small", "open" and "curved" from independently
        # suggesting figures, cockpits and hulls for unrelated components.
        focus = tags - {
            "small",
            "open",
            "curved",
            "sculpted",
            "angled",
            "sloped",
            "well",
            "vertical",
            "support",
            "details",
            "miniature",
            "attached",
            "hanging",
            "class",
            "driver",
        }
        if aliases & focus:
            scores[name] = (len(terms & tags), len(aliases & tags), len(terms & words(recipe.description)))
    return sorted(scores, key=scores.get, reverse=True)[:2]


def application(name: str) -> tuple[str, list[Path]]:
    from ...examples.premium_library import REFERENCES

    note, files = APPLICATIONS.get(name, ("", ()))
    return note, [((REFERENCES if f == "GoldenGateBridge.jpg" else Path(__file__).parent) / f) for f in files]
