"""Find fitted alternatives before filling visible shapes with rectangular stock."""

from collections import Counter
from functools import lru_cache

from . import techniques
from .figure import BASIC
from .parts import BALLS, HINGES, NAMED, SIDE, TILTS
from .paths import write_json

# Plain ramps and wedges do not count as advanced shaping here.
RAMPS = {v for k, v in NAMED.items() if k.startswith(("slope", "ramp", "cheese"))}
JOINTS = set(BALLS) | HINGES | TILTS | {"14418", "14704", "60470a", "48336"}
HARDWARE = SIDE | JOINTS
GUIDANCE = """Design from the outside in. For each focal feature compare at least two fits before choosing:
1. A repurposed element with the right outline, such as an inverted bow for a jaw, fairing for a feather or shoulder, recessed light for an eye, grille for a pocket.
2. A complete angled or sideways subassembly on a bracket, clip, hinge, ball socket or turntable. Compare a second mounting direction. Decide the seat, grip and clearance before sizing its support.
3. A single manufactured compound curve or shell. Prefer these options to standard ramps and rectangular stacking on visible surfaces. Keep plain stock for internal bonds and genuinely flat areas.
Choose the cleanest silhouette and a physically buildable sequence. Preserve critical colors, scale, proportions and requested moving joints. No gratuitous joints or extra pieces for a score. Customize even a verified study where exposed anatomy is thin, stepped or boxy. Leave a short Lua comment on each major changed mount and its visible purpose. Return runnable code."""
HINTS = {
    "figure": "Scale the torso, limbs and head together. Prefer paired side-mounted curved upper sleeve shells over exposed posts. Use a substantial cuff and bend the forearms independently. Round the head and shoulders, taper the thighs, and consider sideways detailing at the belt.",
    "bird": "Check the species' toe count and neck length before adopting a walking frame. Choose folded fairing wings, an inverted belly, a shaped breast and a recessed eye. Consider a separately angled feather fan or hinge for the tail. Use round shins and staggered narrow neck sections for long-legged birds. Preserve empty space below the belly.",
}


@lru_cache(maxsize=1)
def native_index():
    return techniques.Index(techniques.library())


def options(domain, system, brief):
    mounts = {
        k
        for k, token in (
            ("plumage", "walkingFeet("),
            ("nature", "grip("),
            ("architecture", "gable("),
            ("woodland", "woodland("),
            ("passenger", "passengerFrame("),
            ("coupe", "coupePanels("),
        )
        if token in system
    }
    if domain == "figure" and "jointArm(" in system:
        mounts.update({"figure", "study-figure"})
    hits = native_index().rank(
        {"section": "feature", "detail": brief}, mounts, {}, limit=24
    )
    rows = []
    for hit in hits:
        item = techniques.library()[hit["id"]]
        parts = set(item.get("parts", ()))
        shaped = parts - BASIC - RAMPS
        # Prefer a fitted mount within the same relevance band.
        bonus = 2 if parts & HARDWARE else 1 if shaped else 0
        rows.append((hit["score"] + bonus, hit["id"], sorted(shaped), item["how"]))
    return sorted(rows, reverse=True)[:6]


# Only studio piece() stamps. Face decorations and helper-only hardware
# require a different mounting API and must not be proposed as loose parts.
FEATURES = [
    (
        "wing feather tail fin flipper",
        "fairingLeft fairingRight shell sweep airfoil point",
    ),
    ("leg ankle neck foot toe", "cone drum post tooth bow2 arc4"),
    (
        "head face cheek chin eye beak jaw",
        "undercurve1 bevelLeft bevelRight scoop dome point",
    ),
    ("arm shoulder sleeve hand forearm", "shell bow2 undercurve ridge hood"),
    ("body belly torso chest", "keel quadrant ridge undercurve sweep"),
    ("belt uniform jacket badge hat cap helmet", "ingot grille quarter bow hood"),
    ("roof eave window trim", "scoop ridge bow2 arc4"),
    ("hood fender bumper", "bevelLeft bevelRight sweep hood"),
]


def stock(text, system):
    from . import materials, parts
    from .paths import LIB

    if not (LIB / "LDConfig.ldr").is_file():
        return []
    words = {w.removesuffix("s") for w in materials.words(text)}
    colors = materials.requested_colors(text)
    result = []
    seen = set()
    for tags, names in FEATURES:
        matched = words & set(tags.split())
        if not matched:
            continue
        choices = []
        for name in names.split():
            if name in seen or f'"{name}"' not in system:
                continue
            number = NAMED[name]
            available = parts.colors(number)
            palette = sorted(available & colors)
            if not available or (colors and not palette):
                continue
            spec = parts.profile(number)
            size = f"{spec.width}x{spec.depth}x{spec.height}"
            finishes = f" colors {','.join(map(str, palette[:6]))}" if colors else ""
            choices.append(f"{name} #{number} {size}{finishes}")
            seen.add(name)
        if choices:
            result.append("/".join(sorted(matched)) + " — " + ", ".join(choices))
    return result


def brief(design):
    domain = (getattr(design, "feature_plan", None) or {}).get("domain", "")
    text = " ".join(
        [
            design.o.prompt,
            *[f["detail"] for f in design.target if f.get("source") == "photo"],
        ]
    )
    rows = options(domain, design.sys, text)
    pieces = stock(text, design.sys)
    write_json(
        design.path / "specialty-options.json", {"methods": rows, "parts": pieces}
    )
    lines = [GUIDANCE]
    if pieces:
        lines.append(
            "Stock matches in studs x studs x plates facing F. Use piece names and respect "
            "attachment faces. Prioritize these over stacks. Try a paired or inverted contour "
            "and a new mounting direction on a second focal area. Change at least two distinct "
            "regions of a supplied study when they can benefit. Preserve real joints."
        )
        lines.extend(pieces)
    if domain in HINTS:
        lines.append(HINTS[domain])
    lines.extend(f"{key} {', '.join(ids)} — {how}" for _, key, ids, how in rows)
    return "\n".join(lines)


def measure(parts, report):
    """Count physical placements, independently of model-authored section names."""
    counts = Counter(p.part for p in parts)
    shaped = counts.keys() - BASIC - RAMPS
    mounted = sum(1 for p in parts if abs(p.matrix[1, 1] - 1) > 0.001)
    verified = bool(
        report.get("exportable")
        and (report.get("assembly") or {}).get("replay_verified")
    )
    n = max(1, len(parts))
    share = sum(counts[k] for k in shaped) / n
    mounts = sum(counts[k] for k in HARDWARE)
    mechanisms = [
        k
        for k in (
            "ball_joints",
            "tilt_hinges",
            "locking_hinges",
            "clip_hinges",
            "pivots",
        )
        if report.get(k)
    ]
    # Diminishing returns for additional mounts. No incentive to repeat a hinge.
    score = (
        0.65 * share
        + 0.25 * min(1, mounted * 3 / n)
        + 0.10 * bool(mechanisms or (mounts and mounted))
    )
    return {
        "specialty_pct": round(share * 100, 1),
        "distinct_specialty": len(shaped),
        "off_axis": mounted,
        "hardware": mounts,
        "mechanisms": mechanisms,
        "verified": verified,
        "score": round(score, 4) if verified else 0,
    }
