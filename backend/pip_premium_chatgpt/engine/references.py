"""Search licensed OMR assemblies and verified excerpts. No benchmark input."""

import json
from functools import lru_cache

from .catalog import tokens
from .paths import REF


@lru_cache(maxsize=1)
def index():
    rows = json.loads((REF / "index.json").read_text())
    studies = REF / "studies.json"
    return rows + (json.loads(studies.read_text()) if studies.is_file() else [])


NOISE = tokens(
    "front rear left right top bottom upper lower side center back main middle end view "
    "small large background overall shape colour color big photo setting section "
    "realistic match reference part detail silhouette visible wide tall architecture"
)


def keywords(text):
    return tokens(text) - NOISE


def find_references(query, n=6, unique=False, *, road_car=False):
    hits = []
    terms = keywords(query)
    if road_car:
        terms |= {"car", "chassis", "windshield", "wheel", "seat", "bumper"}
        if "interior" in terms:
            terms.add("steering")
    for rec in index():
        if rec["id"] == query:
            return [rec]
        title = tokens(rec["section"] + " " + rec["title"] + " " + rec["set"])
        tag = tokens(rec["techniques"])
        if road_car:
            # Match a technique within the right object family. A helicopter
            # door can otherwise outrank an entire car on "door" and "window".
            if "car" not in tag and not {"steering", "axle"} <= tag:
                continue
            section = tokens(rec["section"])
            if section & {"fan", "cone", "piston"} and not section & terms:
                continue
        score = 4 * len(terms & title) + 2 * len(terms & tag)
        if score and rec.get("fragment") and terms & tag:
            score += 4
        if road_car:
            score += 4 * len(terms & section)
        if score:
            hits.append((score, min(rec["parts"], 60), rec))
    results = []
    for _, __, rec in sorted(hits, key=lambda t: t[:2], reverse=True):
        if not unique or all(r["set"] != rec["set"] for r in results):
            results.append(rec)
        if len(results) == n:
            break
    return results


def inspect_assembly(key):
    row = next((x for x in index() if x["id"] == key), None)
    if row is None:
        raise ValueError("Unknown assembly ID")
    return json.loads((REF / row["details"]).read_text())
