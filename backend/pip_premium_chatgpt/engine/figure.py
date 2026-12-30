"""Construction evidence for figure review. A technique comment is never a joint."""

import json
import re
from collections import Counter

from .continuous import TALL
from .parts import RECT

REGIONS = {
    "head": r"head|face|facial|hair|hat|helmet|beard|jaw|nose|eyes?|crown|chin|visor",
    "body": r"body|torso|chest|jacket|vest|waist|hips?|pelvis|belly|shirt",
    "arm": r"arms?|forearms?|elbows?|wrists?|hands?|sleeves?|biceps?|gloves?|shoulders?",
    "leg": r"legs?|thighs?|knees?|shins?|ankles?|feet|foot|boots?|shoes?|calves|trousers|pants",
}
BASIC = frozenset().union(*RECT.values(), TALL)
# A conservative set of molded bows, rounds and inverted curves. A curve in a
# region is evidence for review, not proof of a smooth silhouette.
CURVES = frozenset(
    [
        "15068",
        "61678",
        "11477",
        "29119",
        "29120",
        "24201",
        "24309",
        "32803",
        "37352",
        "13547",
        "6091",
        "30367c",
        "3941",
        "4032a",
        "25269",
        "3062b",
        "35480",
        "50950",
        "93606",
        "98100",
    ]
)
ELBOW_METHODS = {"lesson-waters-edge-bent-arms", "ball-elbow", "wrapped-wrist"}


def regions(label):
    words = label.lower().replace("_", " ")
    return {key for key, pattern in REGIONS.items() if re.search(rf"\b({pattern})\b", words)}


def elbow_evidence(parts, report, source, verified):
    if not verified:
        return "unverified", [], ""
    pairs = []
    for child, host in report.get("joint_pairs", []):
        a, b = parts[host], parts[child]
        label = (a.section + " " + b.section).lower().replace("_", " ")
        if re.search(r"\belbows?\b", label):
            pairs.append([a.part, b.part])
    intent = re.search(r"(?m)^\s*--\s*@rigid-arms[ \t]+([^\r\n]{1,180})", source)
    reason = intent[1].strip() if intent and any("arm" in regions(p.section) for p in parts) else ""
    if pairs:
        ball = any("14418" in pair or "14704" in pair for pair in pairs)
        return "ball alternative" if ball else "hinge", pairs, reason
    if reason:
        return "declared rigid", [], reason
    return "no verified elbow", [], ""


def inspect(parts, report, source, selected):
    """Count coverage across anatomical regions, never reward repeating a part."""
    shaped, curved, seen = Counter(), Counter(), Counter()
    labels = {label: regions(label) for label in {p.section for p in parts}}
    for p in parts:
        where = labels[p.section]
        seen.update(where)
        if p.part not in BASIC:
            shaped.update(where)
        if p.part in CURVES:
            curved.update(where)

    verified = (report.get("assembly") or {}).get("replay_verified") and report.get("exportable")
    status, elbows, reason = elbow_evidence(parts, report, source, verified)
    # A small tie-break only. The jury assesses actual anatomy and suitability.
    # Saturate once there is one specialty piece per five parts, or one
    # molded curve per ten. A token curve on a large box earns little.
    score = sum(
        min(1, 5 * shaped[key] / count) + min(1, 10 * curved[key] / count)
        for key, count in seen.items()
    ) / (2 * len(REGIONS))
    if selected:
        score = 0.8 * score + (0.2 if elbows else 0.1 if reason else 0)
    return {
        "bent_arms_selected": selected,
        "elbow_status": status,
        "elbow_pairs": elbows,
        "rigid_reason": reason,
        "shaped_regions": sorted(shaped),
        "curved_regions": sorted(curved),
        "rectangular_only": sorted(seen.keys() - shaped.keys()),
        "rectangular_percent": round(
            100 * sum(p.part in BASIC for p in parts) / max(1, len(parts))
        ),
        "score": round(score, 3) if verified else 0,
    }


def evidence(path, draft, source):
    plan = path / "feature-studies.json"
    if not plan.is_file() or json.loads(plan.read_text()).get("domain") != "figure":
        return {}
    selected = any(
        ELBOW_METHODS.intersection(json.loads(f.read_text()).get("shown", {}))
        for f in (path / "techniques").glob("*.json")
    )
    return inspect(draft.parts, draft.report, source, selected)
