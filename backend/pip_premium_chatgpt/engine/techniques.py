"""Find construction methods by feature and fit, independently of example models."""

import json
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from .paths import write_json
from .provider import say

# Normalize terms on both sides of a search. Keep the physical context (mount)
# separate so a roof on a car cannot retrieve a pitched building roof.
ALIASES = {
    "bonnet": "hood",
    "windscreen": "windshield",
    "tyre": "wheel",
    "flank": "side",
    "hips": "haunch",
    "quarterpanel": "haunch",
    "greenhouse": "glass",
    "roofline": "roof",
    "rim": "wheel",
    "tire": "wheel",
    "canopy": "roof",
    "rocker": "sill",
    "fascia": "nose",
    "hip": "haunch",
    "fender": "wing",
    "wingmirror": "mirror",
    "backlight": "rearwindow",
    "post": "pillar",
    "cpost": "pillar",
    "cpillar": "pillar",
    "aft": "rear",
    "headlight": "headlamp",
    "glazing": "glass",
    "raked": "sloped",
    "cowl": "windshield",
    "leaves": "leaf",
    "fastback": "roof",
    "face": "nose",
}


def words(text):
    text = re.sub(r"\bc[ -](pillar|post)", r"c\1", text.lower())
    result = set()
    for w in re.findall("[a-z0-9]+", text):
        if w in ALIASES:
            result.add(ALIASES[w])
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
            w = w[:-1]
            if w.endswith(("che", "she")):
                w = w[:-1]
        result.add(ALIASES.get(w, w))
    return result


@lru_cache(maxsize=1)
def library():
    entries = {}
    for file in sorted(Path(__file__).with_name("techniques").glob("*.json")):
        for item in json.loads(file.read_text()):
            key = item["id"]
            if not re.fullmatch("[a-z][a-z0-9-]{1,48}", key) or key in entries:
                raise ValueError(f"Invalid or duplicate technique in {file.name}")
            if item.get("variant_of"):
                item["how"] = (
                    f"Alternative to {item['variant_of']}. Use when {item['use_when']}. {item['how']}"
                )
            entries[key] = item
    return entries


class Index:
    """Build once from a trusted library. Pre-filter by mount and anchor vocabulary."""

    def __init__(self, catalog):
        self.entries = catalog
        self.anchors = defaultdict(set)
        self.terms = {}
        freq = Counter()
        for key, entry in catalog.items():
            tags = words(entry["feature"])
            for mount in entry["mounts"]:
                for tag in tags:
                    self.anchors[mount, tag].add(key)
            self.terms[key] = tags, words(entry["shape"])
            freq.update(self.terms[key][1])
        self.weight = {w: 1 + math.log((1 + len(catalog)) / (1 + n)) for w, n in freq.items()}

    def rank(self, feature, mounts, config, issue=None, limit=3):
        label, detail = words(feature["section"]), words(feature["detail"])
        need = words(" ".join((issue or {}).get(k, "") for k in ("observed", "action")))
        # A door mirror is one object. A brief for doors AND mirrors needs both.
        combined = re.search(r"\b(and|with)\b|[&+,/]", feature["section"], re.IGNORECASE)
        if "mirror" in label and not combined:
            label = {"mirror"}
        if "rear" in label and "nose" in label:
            label = label - {"nose"} | {"tail"}
        if "arch" in label:
            label = label - {"wheel"}
        generic = not label - {
            "feature",
            "detail",
            "surface",
            "section",
            "front",
            "rear",
            "overall",
        }
        ids = set()
        for mount in mounts:
            for tag in detail | need if generic else label:
                ids.update(self.anchors[mount, tag])
        scored = []
        for key in ids:
            entry = self.entries[key]
            # Known mechanical requirements are hard constraints. Missing
            # measurements never qualify a dimension-specific method.
            if any(config.get(k) not in values for k, values in entry.get("requires", {}).items()):
                continue
            tags, shape = self.terms[key]
            primary = tags & label
            fallback = tags & (detail | need)
            if not primary and not fallback:
                continue
            match = shape & (detail | label | need)
            if entry.get("specific") and not match:
                continue
            score = (12 if primary else 0) + 2 * len(primary) + min(3, len(fallback))
            score += sum(
                self.weight[w] * (1.5 if w in need else 1) for w in sorted(match)
            ) / math.sqrt(max(1, len(shape)))
            scored.append(
                {
                    "id": key,
                    "score": round(score, 3),
                    "matches": sorted((primary or fallback) | match),
                }
            )
        return sorted(scored, key=lambda r: (-r["score"], r["id"]))[:limit]


@lru_cache(maxsize=1)
def choices():
    """Advisory cards participate in selection but cannot attest execution."""
    from .portfolio import methods

    result = library().copy()
    for key, item in methods():
        if key in result:
            raise ValueError(f"Duplicate method {key}")
        result[key] = item
    return result


@lru_cache(maxsize=1)
def index():
    return Index(library())


def suggestions(d, study=None, review=None, phase="draft"):
    if not d.lookup or not d.target or not d.o.workshop or d.o.strategy != "G":
        return []
    from . import hybrid, portfolio, retrieval

    root = d.path
    decision = (study or root / "body-study") / "decision.json"
    body = json.loads(decision.read_text()) if decision.exists() else {}
    config = body.get("config", {})
    record = root / "target.json"
    vehicle = json.loads(record.read_text()).get("vehicle") if record.exists() else {}
    layout = body.get("layout") or (vehicle or {}).get("layout")
    domain = (d.feature_plan or {}).get("domain", "")
    mounts = set()
    if layout in ("coupe", "passenger"):
        mounts.add(layout)
    elif domain == "car":
        if "passengerFrame(" in d.sys:
            mounts.add("passenger")
        if "coupePanels(" in d.sys:
            mounts.add("coupe")
    elif domain == "bird":
        if "walkingFeet(" in d.sys:
            mounts.add("plumage")
        if "grip(" in d.sys:
            mounts.add("nature")
    if "gable(" in d.sys:
        mounts.add("architecture")
    if "woodland(" in d.sys:
        mounts.add("woodland")
    if domain:
        mounts.add("study-" + domain)
    if "woodland" in mounts:
        mounts.add("study-woodland")
    # Nested objects can borrow measured examples, never native helper mounts.
    by_target = {
        f["id"]: {"study-" + f["family"]} if f.get("family", domain) != domain else mounts
        for f in d.target
    }
    if not any(by_target.values()):
        return []
    catalog = choices()
    file = root / "techniques" / (phase + ".json")
    if phase == "draft" and not review and file.is_file():
        # A reconstructed chat history must not pay for the draft shortlist twice.
        cached = json.loads(file.read_text())
        if cached.get("mounts") == sorted(mounts) and cached.get("dimensions") == config:
            return _prompt(
                {
                    key: ids
                    for key, ids in cached["shown"].items()
                    if key in catalog and all(
                        hybrid.compatible(catalog[key], by_target.get(i, set()), config)
                        for i in ids
                    )
                },
                d,
                (d.feature_plan or {}).get("studies", {}),
            )
    retrieval.begin(d, domain, resume=True)
    search = getattr(d, "retrieval", None)
    if search:
        search.prepare(phase, review)
    issues = {r["id"]: r for r in (review or {}).get("checks", [])}
    focus = set((review or {}).get("focus", []))
    studies = (d.feature_plan or {}).get("studies", {})
    if search and phase != "draft" and focus:
        targets = [f for f in d.target if f["id"] in focus]
        studies = portfolio.select(domain, targets, search, issues, excluded=getattr(d, "denied_references", ()))
        studies.pop("model", None)
    options = []
    for f in d.target:
        if f.get("source") in ("inference", "set") or (focus and f["id"] not in focus):
            continue
        local_mounts = by_target[f["id"]]
        if search:
            hits = search.hits.get(f["id"], {})
            if denied := getattr(d, "denied_references", None):
                hits = {key: hit for key, hit in hits.items()
                        if catalog.get(key.removeprefix("technique:"), {}).get("source") not in denied}
            ranked = hybrid.methods(
                hits,
                catalog,
                local_mounts,
                config,
                search.history,
                sources={s["id"] for s in studies.get("sections", []) if f["id"] in s["targets"]},
                compare=f["id"] in focus and bool(issues.get(f["id"])),
            )
        else:
            ranked = index().rank(f, local_mounts, config, issues.get(f["id"]))
        if ranked:
            options.append({"target": f["id"], "section": f["section"], "ranked": ranked})
    if not options and not studies:
        return []
    decisions = search.pick(phase, options, catalog) if search and options else {}
    # Only an explicit pick reaches the builder when the selector returned a
    # decision. Preserve round-robin coverage on a budget or provider fallback.
    shown = {}
    for n in range(3):
        for row in options:
            if row["target"] in decisions:
                key = decisions[row["target"]]["id"]
                if n or key is None:
                    continue
            else:
                if len(row["ranked"]) <= n:
                    continue
                key = row["ranked"][n]["id"]
            if key not in shown and len(shown) >= (10 if focus else 16):
                continue
            shown.setdefault(key, []).append(row["target"])
    write_json(
        file,
        {
            "mounts": sorted(mounts),
            "dimensions": config,
            "options": options,
            "shown": shown,
            "decisions": decisions,
            "studies": studies,
        },
    )
    return _prompt(shown, d, studies)


def _prompt(shown, design, studies):
    if not shown:
        return []
    lines = [
        "Construction choices matched to the current geometry and feature IDs. Use only methods that help this subject. Alternatives for one surface are exclusive. Keep the measured mounts. For each native choice you use add a brief Lua comment inside its section: -- @technique METHOD-ID | visible reason for choosing it here. Describe only a concrete design decision. Recheck your reasons when editing."
    ]
    if (design.feature_plan or {}).get("domain") == "figure":
        from .figure import ELBOW_METHODS

        if ELBOW_METHODS.intersection(shown):
            lines.append(
                "The selector chose an elbow connection. Start the design with jointArm "
                "or a fitted equivalent. Adapt dimensions and colors around it. If the brief "
                "conflicts with this choice, record the specific reason for changing it."
            )
    for key, ids in shown.items():
        row = choices()[key]
        kind = "Reference only, adapt using supported Lua" if row.get("advisory") else "Native"
        lines.append(f"{kind} {key} for {ids}: {row['how']} {row['benefit']}")
    from .portfolio import method_examples

    return [say("\n".join(lines)), *method_examples(design, shown, studies)]


CHOICE = re.compile(
    r"(?m)^[ \t]*--[ \t]*@technique[ \t]+([a-z0-9-]+)[ \t]*\|[ \t]*([^\r\n]{1,220})"
)


def applied(methods, source):
    """Record executed branches only. An annotation cannot invent a use."""
    reasons = dict(CHOICE.findall(source))
    return [
        {
            "id": k,
            "why": reasons.get(k) or library()[k]["benefit"],
            "basis": "designer" if reasons.get(k) else "method description",
        }
        for k in sorted(set(methods) & library().keys())
    ]
