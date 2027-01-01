"""Consider construction by function, independently of the subject or donor."""

import json
from collections import defaultdict
from functools import lru_cache

from . import assemblies, study_edits
from .paths import DATA, LIB, write_json

INDEX = DATA / "mounts.json"
# Functional vocabulary, also used for imported builds without a target pass.
FUNCTIONS = {
    "pivot": (
        "fold fan swing pitch spread tilt opening raise lift hinge hinged stretched flapping adjustable",
        ("60471", "3937", "48336"),
        "isolated hinge with clearance for the entire load",
    ),
    "swivel": (
        "spin rotating rotate turning steer tracking turn swivel",
        ("3680",),
        "3680 + 3679 turntable, clear its swept radius",
    ),
    "pose": (
        "pose joint bending bent bend reaching socket articulated flexible angle",
        ("14417", "22890"),
        "ball and socket near the edge, leave room for socket travel",
    ),
    "branch": (
        "thin slender trailing veins strands branching ribs wiry vein cables spokes",
        ("15712", "30374", "48336", "2417", "2423"),
        "clip and bar skeleton with branching ends, keep negative space",
    ),
    "roll": (
        "rolling rolls wheel wheels tire tyre axle hub driven",
        ("3700", "15462"),
        "matched bearing, axle, collars, rim and tyre with ground clearance",
    ),
    "grip": (
        "grip grips holding hold grasp carrying clamp hook handle bar",
        ("15712", "48336", "60470a"),
        "seat a handle in a matching clip, expose the grip",
    ),
    "offset": (
        "side sideways inset projecting offset curved relief staggered layered faceted",
        ("87087", "44728", "36841", "4070"),
        "side studs or a bracket carrying a shaped face",
    ),
}


GOALS = {
    "close": "Design the closed position flush against its mating rim first. Keep a free seam and swing open from it. Avoid baking the opening angle into the shell.",
    "revolve": "Leave radial clearance around the complete revolution, including the corners.",
    "fold": "Plan both a stowed pose against the support and an extended pose.",
    "lift": "Attach the real load and provide clearance for a change in height.",
    "travel": "Ensure the actual load moves between useful positions.",
}


def goal(row):
    if row.get("goal") in GOALS or row.get("goal") == "none":
        return row["goal"]
    words = assemblies.words(row.get("section", "") + " " + (row.get("action") or ""))
    if words & {"close", "closes", "closure", "shut"} or (
        words & {"lid", "cover", "hatch", "door"}
        and words & {"hinge", "hinged", "open", "opening", "working"}
    ):
        return "close"
    if row.get("mechanism") == "roll" or words & {
        "rolling",
        "wheel",
        "wheels",
        "revolve",
        "spinning",
    }:
        return "revolve"
    if words & {"fold", "folding", "stow"}:
        return "fold"
    if words & {"lift", "lifting", "hoist"}:
        return "lift"
    if row.get("mechanism") in ("pivot", "swivel", "pose"):
        return "travel"
    return "none"


def functions(row):
    explicit = row.get("mechanism")
    if explicit != "fixed" and explicit not in FUNCTIONS:
        explicit = {
            "close": "pivot",
            "fold": "pivot",
            "lift": "pivot",
            "revolve": "swivel",
        }.get(goal(row))
    if explicit == "fixed":
        return [explicit]
    terms = assemblies.words(row.get("section", "") + " " + (row.get("action") or ""))
    inferred = [k for k, (words, *_) in FUNCTIONS.items() if terms & set(words.split())]
    return list(
        dict.fromkeys(([explicit] if explicit in FUNCTIONS else []) + inferred)
    )[:2] or ["fixed"]


def section_roles(name, features):
    """Use the most specific target, avoiding transfer by a shared context word."""

    def terms(label):
        return {w.rstrip("s") for w in assemblies.words(label)}

    target = terms(name)
    best = 0
    roles = set()
    for feature in features:
        words = terms(feature["section"])
        overlap = len(target & words)
        score = 2 * overlap / max(1, len(target) + len(words))
        if score < 0.5 or score < best:
            continue
        if score > best:
            roles.clear()
            best = score
        roles.update(functions(feature))
    return roles or set(functions({"section": name}))


def refresh():
    """Regenerate from the checked-in portfolio, never from a job's private proposals."""
    from . import portfolio

    portfolio.catalog.cache_clear()
    assemblies.extract.cache_clear()
    rows = []
    for source in study_edits.sources():
        rows.extend(
            m.describe()
            for m in assemblies.extract(source).values()
            if assemblies.preflight(m)
        )
    publish(rows)
    return len(rows)


def publish(rows):
    # Keep the index declarative. Installation resolves the checksum against the live model.
    data = (
        "[\n"
        + ",\n".join(
            json.dumps(
                {k: r[k] for k in ("key", "section", "ids", "extent", "sockets")},
                separators=(",", ":"),
            )
            for r in rows
        )
        + "\n]\n"
    )

    temp = INDEX.with_suffix(".tmp")
    temp.write_text(data)
    temp.replace(INDEX)
    catalog.cache_clear()


@lru_cache(maxsize=1)
def catalog():
    if not INDEX.is_file():
        return []
    sources = study_edits.sources()
    return [
        r
        for r in json.loads(INDEX.read_text())
        if r["key"].partition(":")[0] in sources
    ]


def plan(features, rows):
    plans = []
    selected = {}
    for f in features:
        roles = functions(f)
        choices = []
        words = assemblies.words(f["section"])
        for role in roles:
            if role == "fixed":
                continue
            ids = FUNCTIONS[role][1]
            valid = [r for r in rows if r["ids"][0] in ids and len(r["ids"]) >= 3]

            def score(r, words=words):
                return (
                    len(words & assemblies.words(r["section"])),
                    r["key"].startswith("review-"),
                    -abs(len(r["ids"]) - 6),
                )

            for r in sorted(valid, key=score, reverse=True)[:1]:
                choices.append(r["key"])
                if len(selected) < 5:
                    selected[r["key"]] = r
        plans.append(
            {
                "section": f["section"],
                "goal": goal(f),
                "functions": roles,
                "candidates": choices,
            }
        )
    for p in plans:
        p["shown"] = [key for key in p["candidates"] if key in selected]
    return plans, list(selected.values())


def guide(design, library):
    extras = json.loads(library.read_text()) if library.is_file() else []
    rows = extras + catalog()
    features = design.target or []
    if (LIB / "LDConfig.ldr").is_file() and any(
        "roll" in functions(f) for f in features
    ):
        from .connector_fit import rolling

        for n in ("3700", "15413", "41897"):
            module = rolling(n)
            if assemblies.preflight(module):
                rows.append(module.describe())
    plans, choices = plan(features, rows)
    # Local mechanical search has no token cost. Keep different bearing families
    # and sources available even when the prompt shortlist is full.
    from .donor_fit import shortlist

    write_json(design.path / "bearing-options.json", shortlist(plans, rows))
    # Preserve ordinary semantic retrieval for details outside the role vocabulary.
    seen = {r["key"] for r in choices}
    studies = (getattr(design, "feature_plan", None) or {}).get("studies", {})
    matched = {
        (s["parent"].removeprefix("reviewed-"), s["section"])
        for s in studies.get("sections", [])
    }
    primary = studies.get("model", {}).get("id", "").removeprefix("reviewed-")
    matches = [
        r
        for r in rows
        if (r["key"].partition(":")[0], r["section"]) in matched
        and r["key"].partition(":")[0] != primary
    ]
    from . import portfolio

    def priority(row):
        section = row["key"].partition(":")[0] + "-" + row["section"]
        count = portfolio.catalog().get("reviewed-" + section, {}).get("count")
        return (len(row["ids"]) != count, -len(row["ids"]))

    for r in sorted(matches, key=priority):
        if len(seen) >= 7:
            break
        if (
            r["key"] not in seen
            and (r["key"].partition(":")[0], r["section"]) in matched
        ):
            choices.append(r)
            seen.add(r["key"])
            matched.discard((r["key"].partition(":")[0], r["section"]))
    for r in assemblies.rank(design.o.prompt, extras):
        if len(choices) >= 6:
            break
        if r["key"] not in seen:
            choices.append(r)
    write_json(design.path / "section-plan.json", plans)
    groups = defaultdict(list)
    for i, p in enumerate(plans, 1):
        for role in p["functions"]:
            if role != "fixed":
                groups[role].append(str(i))
    directions = "\n".join(
        f"Features {','.join(ids)}: try {FUNCTIONS[role][2]}."
        for role, ids in groups.items()
    )
    for key, hint in GOALS.items():
        numbers = [str(i) for i, p in enumerate(plans, 1) if p["goal"] == key]
        if numbers:
            directions += "\nFeatures " + ",".join(numbers) + ": " + hint
    advice = """For EACH visible section, design the connection before filling its outline. Compare a shaped or articulated solution with a rigid one. Keep the best silhouette and preserve working donor joints. Try specialized profiles, offset brackets, clips, bars and open frames first. Plain rectangular plates, bricks and tiles are last resorts for necessary support or intentional smooth surfaces. Use section names matching the moving targets. For each moving load, choose a working joint or give the local fitter a real seat. A removable section can start rigid on a single 2x2 stud contact with clear space around it. Group the whole load under its own section name separate from the base. Avoid ties across the pivot. Design for the full requested travel, not a decorative moving tip. Keep each load connected only through its bearings. No decorative empty joints. A stable fixed design is fine where movement would spoil the shape. Suggestions by target number, never requirements:\n"""
    return (
        advice
        + directions
        + "\n"
        + assemblies.guidance(design, library, choices=choices)
    )
