"""Index replayed car programs and rank target-specific construction regions."""

import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from .ldraw import Instance, bounds
from .paths import CACHE, LIB, ROOT, write_json
from .render import render

# Each region is a crop in car coordinates (back to front, bottom to top).
# Landmarks and ratios are scored in the subject's own camera frame.
REGIONS = {
    "hood": (
        "hood bonnet cowl fender wing",
        (0.62, 0.98, 0.39, 0.79),
        (46, 23),
        ("cowl", "front_axle"),
        ("height", "wheelbase"),
    ),
    "nose": (
        "face bumper grille headlight headlamp fascia splitter nose intake",
        (0.84, 1, 0.18, 0.71),
        (12, 7),
        ("front_axle", "cowl"),
        ("height",),
    ),
    "roof": (
        "roof glass canopy pillar windshield windscreen roofline glazing",
        (0.21, 0.74, 0.65, 1),
        (114, 9),
        ("peak", "header", "deck"),
        ("rake", "height"),
    ),
    "wheels": (
        "wheel wheels tire tires rim rims spoke spokes arches arch",
        (0.65, 0.91, 0, 0.54),
        (78, 5),
        ("front_axle",),
        ("tire", "wheelbase"),
    ),
    "side": (
        "side door doors sill beltline shoulder mirror mirrors flank waist",
        (0.17, 0.71, 0.23, 0.72),
        (88, 5),
        ("rear_axle", "front_axle"),
        ("wheelbase", "height"),
    ),
    "tail": (
        "tail rear trunk deck exhaust taillight spoiler hatch",
        (0, 0.32, 0.2, 0.76),
        (148, 12),
        ("rear_axle", "deck"),
        ("height", "wheelbase"),
    ),
    "cabin": (
        "seat seats interior console cabin steering",
        (0.27, 0.62, 0.32, 0.77),
        (42, 26),
        ("cowl", "header"),
        ("rake", "wheelbase"),
    ),
}


# Distinct descriptions keep an unrelated detail on a good body from ranking as
# the right section. These labels describe inspected programs, never target cars.
DESCRIPTIONS = {
    "classic-turbo.lua": {
        "profile": "Short low rear engine sports car, raised wings, flared rear track, sloping cabin.",
        "sections": {
            "hood": "Hinged sloping front luggage lid between high wheel housings.",
            "nose": "Raised rounded front fenders with individual upright circular lamps and a low center.",
            "roof": "Arched roof falls into the sloping rear window and quarter lights.",
            "wheels": "Broad rear wheel arches on a wider track than the front.",
            "side": "Short doors with turned lower edges between arched fenders.",
            "tail": "Whale tail wing on top of the wide rear engine lid with horizontal lamps.",
            "cabin": "Tan bucket seats with low instrument panel and raked screen.",
        },
    },
    "mustang-2020.lua": {
        "profile": "Long hood American muscle fastback with front engine, short deck and two front seats.",
        "sections": {
            "hood": "Two clips hinge a broad level lid. Long 42918 bows continue onto both stationary fenders.",
            "nose": "Slanted headlamp mounts beneath bevelled corners flank an inset grille with a centered badge.",
            "roof": "Sloping fastback behind an angled windshield with a short high rear deck.",
            "wheels": "Molded projecting lips over four wheels supported by paired axle bearings.",
            "side": "Side-facing plates hold the long door skins and returned sills between flared arches.",
            "tail": "Three separate vertical stop lights on each side above the rear bumper.",
            "cabin": "Two separate seat backs with headrests, steering column and dark dashboard.",
        },
    },
}


def registered(defaults):
    """Only explicitly registered local examples are eligible."""
    items = {
        name: {"title": label, "technique": note, "layout": "coupe", **DESCRIPTIONS.get(name, {})}
        for name, (label, note) in defaults.items()
    }
    for src in sorted((ROOT / "examples/cars").glob("*.lua")):
        spec = src.with_suffix(".json")
        if not spec.is_file():
            continue
        try:
            meta = json.loads(spec.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict) or meta.get("layout") not in ("coupe", "passenger"):
            continue
        if not isinstance(meta.get("sections", {}), dict) or not isinstance(
            meta.get("section_fit", {}), dict
        ):
            continue
        if not all(isinstance(v, dict) for v in meta.get("section_fit", {}).values()):
            continue
        if not all(isinstance(v, str) and v.strip() for v in meta.get("sections", {}).values()):
            continue
        if all(isinstance(meta.get(k), str) and meta[k].strip() for k in ("title", "technique")):
            items["cars/" + src.name] = meta
    return items


def library_version():
    from src.utils.supplier_catalog import catalog_path

    digest = hashlib.sha256(catalog_path().read_bytes())
    engine = Path(__file__).parent
    for suffix in ("*.lua", "*.py", "*.cpp"):
        for file in sorted(engine.glob(suffix)):
            digest.update(file.read_bytes())
    for path in (LIB, LIB / "parts", LIB / "p"):
        if path.exists():
            digest.update(str((path, path.stat().st_mtime_ns)).encode())
    return digest


def validated(source, compiler, version):
    """Cache geometry only after successful replay. Cache entries never enter an export."""
    data = source.read_text()
    if version is not None:
        stamp = version.copy()
        stamp.update(data.encode())
        cache = CACHE / "car-index" / stamp.hexdigest() / "geometry.json"
        if cache.is_file():
            try:
                rows = json.loads(cache.read_text())
                return [
                    Instance(p, c, np.array(x), np.array(m), s) for p, c, x, m, s in rows
                ], cache.parent
            except (OSError, TypeError, ValueError):
                pass
    draft = compiler(data, repair=False)
    if (
        not draft.ready()
        or draft.report["weak_links"]
        or not draft.report["assembly"]["replay_verified"]
    ):
        return None, None
    if version is None:
        return draft.parts, None
    write_json(
        cache,
        [[p.part, p.color, p.xyz.tolist(), p.matrix.tolist(), p.section] for p in draft.parts],
    )
    return draft.parts, cache.parent


def region_ids(plan, search=None):
    groups = {}
    for target in plan:
        if target.get("priority") == "optional" or target.get("source") in ("set", "inference"):
            continue
        words = set(re.findall("[a-z]+", target["section"].lower()))
        direct = False
        for region, (label, *_) in REGIONS.items():
            if words.intersection(label.split()):
                groups.setdefault(region, []).append(target["id"])
                direct = True
        if search and not direct:
            # A review may describe a surface without using a section name.
            matches = [
                (hit["score"], key.rsplit("/", 1)[-1])
                for key, hit in search.hits.get(target["id"], {}).items()
                if key.startswith("section:")
                and key.rsplit("/", 1)[-1] in REGIONS
                and (hit.get("similarity", 0) >= 0.48 or hit.get("parts"))
            ]
            if matches:
                groups.setdefault(max(matches)[1], []).append(target["id"])
    return groups


def regional_rank(obs, plan, rows, specs, search=None, config=None):
    """Re-score ALL measured cars per section, independent of the three body finalists."""
    from . import hybrid

    result = {}
    for name, ids in region_ids(plan, search).items():
        marks, ratios = REGIONS[name][-2:]
        ranked = []
        for row in rows:
            spec = specs[row["file"]]
            notes = spec.get("sections")
            if notes is not None and (not isinstance(notes, dict) or not notes.get(name)):
                continue
            if obs.get("layout"):
                rule = spec.get("section_fit", {}).get(name, {})
                if not hybrid.compatible(
                    {
                        "mounts": rule.get("mounts", [spec["layout"]]),
                        "requires": rule.get("requires", {}),
                    },
                    {obs["layout"]},
                    config or {},
                ):
                    continue
            marks_err = [
                math.dist(obs["marks"][k], row["marks"][k]) / 100
                for k in marks
                if k in obs["marks"] and k in row["marks"]
            ]
            dims = [
                abs(obs["ratios"][k] - row["ratios"][k]) / (120 if k == "rake" else 1)
                for k in ratios
                if k in obs["ratios"] and k in row["ratios"]
            ]
            if not marks_err and not dims:
                continue
            score = sum(marks_err) / max(1, len(marks_err)) + sum(dims) / max(1, len(dims))
            if score <= 0.18:
                ranked.append({"file": row["file"], "error": round(score, 5)})
        if ranked:
            ranked.sort(key=lambda v: (v["error"], v["file"]))
            if search:
                ranked = hybrid.references(
                    ranked, search.combined(ids), "section", search.history, region=name
                )
            result[name] = {
                "ids": ids,
                "ranked": ranked,
            }
    return result


def closeup(parts, region, path):
    (left, right, low, high), angle = REGIONS[region][1:3]
    minimum, maximum = bounds(parts)
    span = maximum - minimum
    focused = []
    for p in parts:
        x, y, z = (p.xyz - minimum) / span
        if region == "cabin":
            if re.search(r"seat|cockpit|interior|steer|console", p.section, re.IGNORECASE):
                focused.append(p)
        elif left <= z <= right and low <= 1 - y <= high and (region != "wheels" or x >= 0.65):
            focused.append(p)
    if len(focused) < 3:
        return False
    render(
        focused if region == "cabin" else parts, angle, framing=focused, size=500, aspect=1.6
    ).save(path)
    return True


def shortlist(rows, specs, layout, search=None, config=None):
    from . import hybrid

    eligible = []
    for row in rows:
        spec = specs[row["file"]]
        if spec["layout"] != layout or row["outline_iou"] < 0.70:
            continue
        if hybrid.compatible(
            {"mounts": [layout], "requires": spec.get("requires", {})}, {layout}, config or {}
        ):
            eligible.append(row)
    if search:
        eligible = hybrid.references(eligible, search.hits.get(0, {}), "body", search.history)
    return eligible[:3]
