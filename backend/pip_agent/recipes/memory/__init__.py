"""Reviewed technique notes and mounting examples. Never index customer sessions."""

from pathlib import Path

from ...examples.vocabulary import expanded, words
from .. import CATALOG

KEYWORDS = {
    "attached diorama details": "seat scenery landscape props accessory stud mount attachment",
    "bird driver": "bird pilot driver cockpit parrot duck figure seated",
    "cable splice": "join cable extension segment string rope coupling axle connector",
    "engine compartment": "motor powerplant engine car hood bay cylinder piston",
    "hinged plane": "wing adjustable angled sloped hinge panel canopy ramp solar sign roof",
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
# A worked application supplements each callable's exact contract and frozen source.
APPLICATIONS = {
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


def matching_recipes(query: str, limit: int | None) -> list[str]:
    """Match concepts without requiring the caller to know a recipe name."""
    terms = words(query)
    aliases = expanded(terms)
    scores = {}
    for name, recipe in CATALOG.items():
        key = name.removesuffix(" recipe")
        tags = words(key + " " + KEYWORDS.get(key, ""))
        if name == "suspension span recipe" and (
            limit is not None
            or not aliases.intersection({"bridge", "cable"})
            or terms.intersection({"arch", "beam", "drawbridge", "stayed", "footbridge", "micro"})
        ):
            continue
        if name == "swept wings recipe" and (
            (limit is not None and limit <= 291)
            or not aliases.intersection({"dragon", "bat", "wing"})
            or terms.intersection({"aircraft", "jet", "bird", "airplane", "insect", "folded", "wingless"})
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
