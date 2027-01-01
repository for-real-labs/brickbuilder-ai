"""Rank registered geometry using measurements and the existing feature search."""

import json
import math
import re

from . import portfolio
from .hybrid import terms

POSES = [
    set(s.split())
    for s in (
        "seated sitting",
        "standing upright walking running striding",
        "perched perching",
        "flying flight soaring",
        "lying prone",
        "kneeling",
    )
]
SHAPE = {
    "tall",
    "slender",
    "broad",
    "compact",
    "round",
    "short",
    "long",
    "narrow",
    "curved",
    "steep",
    "flat",
    "low",
    "wide",
    "small",
    "large",
    "folded",
    "spread",
    "straight",
    "angular",
    "tapered",
    "open",
    "high",
    "triangular",
}
MOTION = {
    "hinge",
    "hinged",
    "pivot",
    "swivel",
    "rotating",
    "articulated",
    "articulation",
    "moving",
    "movable",
    "folding",
    "joint",
    "socket",
    "ball",
    "swinging",
    "opening",
}


def pose(words):
    return {i for i, group in enumerate(POSES) if group & words}


def outline_fit(dims, outlines):
    """Compare projected width and height in the same units as target traces."""
    width, height, depth = dims
    scores = []
    for trace in outlines:
        if not trace.get("points") or trace.get("confidence") == "low":
            continue
        x, y = zip(*trace["points"], strict=True)
        yaw = math.radians(trace.get("yaw", 0))
        el = math.radians(trace.get("elevation", 0))
        w = width * abs(math.cos(yaw)) + depth * abs(math.sin(yaw))
        h = height * abs(math.cos(el)) + abs(math.sin(el)) * (
            depth * abs(math.cos(yaw)) + width * abs(math.sin(yaw))
        )
        if min(w, h, max(x) - min(x), max(y) - min(y)) <= 0:
            continue
        ratio = (max(x) - min(x)) / (max(y) - min(y))
        scores.append(math.exp(-abs(math.log(w / h / ratio))))
    return sum(scores) / max(len(scores), 1)


def proportion_fit(sections, scale, targets):
    """Compare named features to the size of the subject, excluding scenery."""
    spans = {}
    total = max(scale["dimensions_ldu"])
    for r in sections:
        if r is scale or not total or not r.get("dimensions_ldu"):
            continue
        spans[r["section"]] = round(max(r["dimensions_ldu"]) / total, 3)
    scores = []
    for feature in targets:
        cues = terms(feature["section"])
        detail = terms(feature.get("detail", ""))
        for label, fraction in spans.items():
            if not (terms(label.replace("-", " ")) & cues):
                continue
            if detail & {"long", "oversized", "large", "elongated"}:
                scores.append(min(1, fraction))
            elif detail & {"short", "small", "stubby", "tiny"}:
                scores.append(1 - min(1, fraction))
    return spans, sum(scores) / max(1, len(scores))


def rank(domain, prompt, targets, search):
    """Keep all scores for the report, including rejected candidates."""
    library = portfolio.catalog()
    intent = terms(prompt)
    subject = terms(getattr(search, "subject", ""))
    relevant = [t for t in targets if t.get("source") not in ("set", "inference")]
    photo_pose = pose(
        terms(
            " ".join(
                t.get("detail", "")
                for t in relevant
                if t.get("source") == "photo"
                and terms(t["section"]) & {"overall", "pose", "posture", "silhouette"}
            )
        )
    )
    features = [terms(t["section"] + " " + t.get("detail", "")) for t in relevant]
    cues = intent.union(subject, *features)
    request = intent | subject
    limit = re.search(
        r"(?:at most|max(?:imum)?|under|up to)\s+(\d+)\s+(?:physical )?(?:pieces|parts)",
        prompt,
        re.IGNORECASE,
    )
    outlines = getattr(getattr(search, "design", None), "outlines", []) or []
    rows = []
    for key, row in library.items():
        if not (
            row["kind"] == "model"
            and row.get("replay_verified")
            and row.get("book") == key + ".zip"
            and key.startswith("reviewed-")
            and domain in row["domains"]
            and not row.get("visual_only")
        ):
            continue
        sections = [s for s in library.values() if s.get("parent") == key]
        section_keys = {s["id"] for s in sections}
        lessons = [
            lesson
            for lesson in library.values()
            if lesson["kind"] == "lesson" and lesson.get("source") in section_keys
        ]
        scale = next(
            (
                s
                for s in sections
                if domain == "figure" and "figure" in s.get("section", "").split("-")
            ),
            row,
        )
        title = terms(
            row["feature"] + " " + key.removeprefix("reviewed-").replace("-", " ")
        )
        labels = title | terms(row["shape"])
        methods = terms(" ".join(l["feature"] + " " + l["shape"] for l in lessons))
        geometry = [terms(s["feature"]) for s in sections]
        stock = labels.union(methods, *geometry)
        hit = getattr(search, "hits", {}).get(0, {}).get(portfolio.document(row), {})
        matches = sorted(labels & request)
        coverage = sum(any(f & g for g in geometry) for f in features)
        dims = [round(x / 20, 2) for x in scale["dimensions_ldu"]]
        width, height, depth = dims
        silhouette = labels & SHAPE
        if height > 1.35 * max(width, depth):
            silhouette |= {"tall", "slender"}
        if height < 0.65 * max(width, depth):
            silhouette |= {"low", "wide"}
        action = cues & MOTION
        requested = pose(intent) or photo_pose or pose(subject)
        poses = pose(labels)
        required = pose(intent) or photo_pose
        conflict = bool(required and poses and not required & poses)
        size = scale["count"]
        scale_score = 0
        if limit:
            scale_score = -min(4, max(0, size / max(1, int(limit[1])) - 1))
        elif intent & {"small", "tiny", "mini", "compact"}:
            scale_score = -math.log1p(size) / 3
        elif intent & {"large", "big", "giant"}:
            scale_score = math.log1p(size) / 3
        construction = row.get("construction", {})
        joints = construction.get("joint_pairs", 0)
        spans, proportions = proportion_fit(sections, scale, relevant)
        factors = {
            "outline": outline_fit(dims, outlines),
            "proportions": proportions,
            "verified_build": construction.get("shaped_fraction", 0) * 0.25,
            "verified_joints": (0.45 if joints else -0.3) if action else 0,
            "subject": 2 * len(title & intent)
            + len(labels & intent)
            + 0.35 * len(labels & subject),
            "semantic": 2 * hit.get("similarity", 0),
            "retrieval": min(1, hit.get("score", 0)),
            "sections": 3 * coverage / max(1, len(features)),
            "techniques": min(1.5, len(methods & cues) * 0.12),
            "silhouette": 0.35 * len(cues & silhouette),
            "pose": 1.5 if requested & poses else -1 if requested and poses else 0,
            "articulation": 0.5 * len(action & stock) - 0.25 * len(action - stock),
            "scale": scale_score,
        }
        reasons = []
        if (
            not subject - {domain}
            and not intent - {domain}
            and not any(t.get("source") == "request" for t in relevant)
        ):
            reasons.append("generic family alone")
        if conflict:
            reasons.append("incompatible requested pose")
        if limit and size > int(limit[1]) * 2:
            reasons.append("well above requested part budget")
        rows.append(
            {
                "relative_spans": spans,
                "construction": construction,
                "id": key,
                "title": row["feature"],
                "search": hit,
                "keywords": matches,
                "section_matches": coverage,
                "technique_matches": sorted(methods & cues),
                "dimensions_studs": dims,
                "pieces": size,
                "pose_matches": sorted(labels & cues & set.union(*POSES)),
                "score": round(sum(factors.values()), 4),
                "rejected": reasons,
                "factors": {k: round(v, 4) for k, v in factors.items()},
            }
        )
    return sorted(rows, key=lambda r: (bool(r["rejected"]), -r["score"], r["id"]))


def contributions(studies, final):
    """Separate demonstrated transfers from studies seen by the designer."""
    from .paths import REF

    study = final.get("study_adaptation", {})
    figure = final.get("figure_adaptation", {})
    source = study.get("source")
    result = {
        "consulted": [
            {"source": r["parent"], "section": r["section"], "targets": r["targets"]}
            for r in studies.get("sections", [])
        ],
        "retained": [],
        "installed": [],
    }
    if source:
        result["start"] = source
        for section, count in study.get("retained_by_section", {}).items():
            result["retained"].append(
                {"source": source, "section": section, "count": count}
            )
        result["new_geometry"] = study.get("added_by_section", {})
    if figure:
        row = portfolio.catalog().get(figure["source"], {})
        parent = row.get("parent")
        if parent:
            brief = json.loads((REF / "portfolio" / (parent + ".json")).read_text())
            sections = brief["sections"]
            selected = next(s for s in sections if s["id"] == row["section"])
            used = {
                n
                for i, n in enumerate(selected["placements"])
                if i not in figure["removed"]
            }
            result["start"] = figure["source"]
            for s in sections:
                if s is selected:
                    continue
                n = len(used.intersection(s["placements"]))
                if n:
                    result["retained"].append(
                        {"source": parent, "section": s["id"], "count": n}
                    )
    result["mechanisms"] = [
        {k: m[k] for k in ("section", "parts", "donor", "angles", "samples") if k in m}
        for m in final.get("retrofits", [])
    ]
    for transfer in final.get("assembly_transfers", []):
        if transfer.get("installed"):
            result["installed"].append(
                {
                    k: transfer[k]
                    for k in (
                        "resolved",
                        "donor",
                        "donor_section",
                        "target",
                        "source_indices",
                    )
                    if k in transfer
                }
            )
    return result
