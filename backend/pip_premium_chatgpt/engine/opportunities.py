"""Section-level construction choices. No subject names or required style quotas."""

import logging
from itertools import islice

from . import assemblies, mechanical, stock_choices, study_edits, study_tools
from .paths import write_json

PLAN = """
Separately evaluate every feature for opportunities to improve shape, structure,
negative space or function, even if no motion was requested. Ask how the real
section attaches, flexes or moves. Compare specialized construction to rigid
structure. Add "construction": {"method": one of "tilt", "locking", "clip",
"ball", "side", "spin", "wheel", "axle", "pin", "bar", "shape", "rigid",
"reason": a short physical benefit or reason for keeping it fixed}.
These are optional design hypotheses, never change the visible target or
claim a part was requested. Select shape for sculpted surfaces and rigid
for structure where a mechanism or profile would make it worse.
"""

QUERIES = {
    "tilt": "tilt hinge angled opening",
    "locking": "locking hinge articulated",
    "clip": "clip bar hinge folding",
    "bar": "bar rod clip branching",
    "ball": "ball socket articulated joint",
    "side": "bracket stud side",
    "spin": "turntable pivot",
    "wheel": "wheel rim tire",
    "axle": "technic axle bush",
    "pin": "technic pin",
    "shape": "curved wedge slope",
    "rigid": "structural support",
}
CUES = {
    "spin": "rotate rotating spin swivel",
    "tilt": "fold folds folding folded hinge hinged open opening pitch lift tilting",
    "ball": "movable poseable bend articulated joint",
    "bar": "branching veins slender rod gripping",
    "side": "sideways inset flush relief perpendicular",
    "wheel": "rolling tire rim",
    "axle": "axle shaft",
    "pin": "pin friction",
    "shape": "taper curve curved rounded organic smooth",
}


def construction(row):
    option = row.get("construction")
    if isinstance(option, dict):
        method, reason = option.get("method"), option.get("reason")
        if (
            isinstance(method, str)
            and method in QUERIES
            and isinstance(reason, str)
            and reason.strip()
        ):
            return {"method": method, "reason": " ".join(reason.split())[:120]}
    terms = assemblies.words(
        " ".join(str(row.get(k, "")) for k in ("section", "action", "detail"))
    )
    for method, cues in CUES.items():
        if common := terms & assemblies.words(cues):
            return {"method": method, "reason": "Check " + ", ".join(sorted(common))}
    return {"method": "rigid", "reason": "No clear advantage to changing the support"}


def library():
    """Only replayed editable studies. Private review candidates are never indexed."""
    for name in study_edits.sources():
        try:
            yield from assemblies.extract(name).values()
        except (OSError, ValueError, KeyError, IndexError):
            logging.getLogger(__name__).warning(
                "Skipping unreadable assembly source %s", name
            )


# Rank the interface before the name. A compatible axle or socket is
# useful even when donor and target share no vocabulary.
HOSTS = {
    "tilt": "3937",
    "locking": "60471",
    "clip": "48336",
    "spin": "3680",
    "side": "11211",
    "ball": "14417",
    "wheel": "3700",
}


def candidates(row, option, rows):
    method = option["method"]
    if method == "rigid":
        return []
    terms = assemblies.words(row["section"] + " " + row.get("action", ""))

    def score(item):
        ids = item["ids"]
        root = ids[0]
        exact = root == HOSTS.get(method) or (method == "ball" and root == "22890")
        if method in ("bar", "pin", "axle"):
            exact = any(
                mechanical.registry().get(n, {}).get("kind", "").startswith(method)
                for n in ids
            )
        return (
            int(exact),
            len(terms & assemblies.words(item["section"])),
            item["key"].startswith("review-"),
            -abs(len(ids) - 6),
        )

    found = []
    used = set()
    for item in sorted(rows, key=score, reverse=True):
        if not any(score(item)[:2]):
            break
        signature = (item["key"].split(":")[0], item["ids"][0])
        if signature in used:
            continue
        used.add(signature)
        found.append(item["key"])
        if len(found) == 3:
            break
    return found


def evaluate(features, rows):
    for f in features:
        option = construction(f)
        query = " ".join((f["section"], f.get("action", ""), QUERIES[option["method"]]))
        choices = stock_choices.search(query, limit=8)
        special = [
            n
            for n in choices
            if n not in stock_choices.PLAIN and stock_choices.specialty_mount(n)
        ]
        yield dict(
            id=f["id"],
            section=f["section"],
            **option,
            parts=special[:3],
            assemblies=candidates(f, option, rows),
        )


def stock(method):
    if method == "wheel":
        yield from ("18977", "15413", "41897")
    if method in ("pin", "axle", "bar"):
        for number, entry in mechanical.registry().items():
            if entry["kind"].startswith(method) and study_tools.receiver(number):
                yield number


def guidance(design, index, *, figure=False):
    import json

    modules = {m.key: m for m in library()} if design.target else {}
    if index.is_file():
        # Index text alone cannot authorize a new source. Resolve every key
        # against the current job's snapshot or trusted local drawing.
        for item in json.loads(index.read_text()):
            try:
                module = assemblies.resolve(item["key"])
            except (ValueError, KeyError, OSError):
                continue
            modules[module.key] = module
    for method in dict.fromkeys(construction(f)["method"] for f in design.target or []):
        for number in islice(stock(method), 6):
            if module := assemblies.compose(number):
                modules[module.key] = module
    rows = [m.describe() for m in modules.values()]
    plans = list(evaluate(design.target or [], rows))
    write_json(design.path / "opportunities.json", plans)
    # Check only shortlisted source assemblies on a stand. Grafts are rechecked
    # on the actual model. Round-robin across features to avoid one dominant donor.
    by_key = {r["key"]: r for r in rows}
    selected = []
    seen = set()
    for rank in range(3):
        for plan in sorted(plans, key=lambda p: p["method"] == "shape"):
            for key in plan["assemblies"][rank : rank + 1]:
                if len(selected) >= 6 or key in seen or len(seen) >= 18:
                    continue
                seen.add(key)
                if assemblies.preflight(modules[key]):
                    selected.append(by_key[key])
    message = assemblies.guidance(design, index, selected=selected)
    lines = [
        (
            "Evaluate EVERY section before drawing. Search for shaped stock, sideways "
            "studs, rods and mechanical receivers before filling exposed surfaces with "
            "plain plates, tiles or bricks. Combine unrelated references or invent a new "
            "connection using supported geometry. Choose rigid where clearer or stronger. "
            "Borrow the smallest useful interface. Compare the target outline to the "
            "donor and change mismatched proportions, pose and surface detail. Leave "
            "out unrelated scenery. For branching details explore connected openwork "
            "or a bar with a compatible clip before a solid sheet. "
            "Free standing is optional. Only claim mechanisms that actually carry the load."
        )
    ]
    if not figure:
        lines.append(
            'Use section("short feature name") to group each complete new load, '
            "including all its trim, separately from the support. Give opposite sides "
            "different names. The fitter independently tries the following options "
            "on rigid sections with a clear two-stud base and room to move. "
            'Only when a feature MUST stay fixed use section("fixed: name"). Build a valid fallback '
            "first. Keep existing working joints. Do not place unused hinges. "
            "A sideways panel with four receiving sockets can automatically swivel. "
            "A ball socket 14418 requires local +Y aligned WITH the ball stem, "
            "not against it. Equal pivot centers alone do not make a joint."
        )
    for p in plans:
        if p["method"] == "rigid":
            lines.append(f"{p['section']} — rigid ({p['reason']}).")
            continue
        lines.append(
            f"{p['section']} — {p['method']} ({p['reason']}). Explore {','.join(p['parts']) or 'stock shapes'}."
        )
    return "\n".join(lines) + "\n" + message
