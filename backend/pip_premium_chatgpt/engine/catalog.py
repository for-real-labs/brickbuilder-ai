"""Read the saved set search index and evidence for the supported part palette."""

import gzip
import json
import re
from functools import lru_cache

from .paths import DATA


@lru_cache(maxsize=4)
def db(key):
    if key == "available":
        from src.utils.parts_catalog import PartsCatalog
        from src.utils.supplier_catalog import catalog_path

        # Match Pip Standard's canonical LDraw inventory. Studio aliases and
        # inherited/edge colors are not valid kit placements.
        catalog = PartsCatalog.load(catalog_path(), id_column="part_id")
        stock = {}
        for part, color in catalog.parts:
            if color not in (16, 24):
                stock.setdefault(part, {})[str(color)] = 1
        return stock
    if key not in ("sets", "pictures", "evidence"):
        raise ValueError("Unknown catalog")
    with gzip.open(DATA / (key + ".json.gz"), "rt", encoding="utf-8") as source:
        return json.load(source)


def tokens(query):
    return {
        w.removesuffix("s")
        for w in re.findall(r"[a-z\d]+", query.lower())
        if len(w) > 1
        and w
        not in {
            "with",
            "the",
            "and",
            "display",
            "model",
            "give",
            "from",
            "into",
            "lego",
            "set",
            "detailed",
            "build",
            "make",
            "this",
            "that",
            "for",
            "its",
            "it",
            "to",
            "of",
            "on",
            "at",
            "in",
            "an",
            "by",
            "as",
            "up",
            "or",
            "like",
            "stud",
            "studs",
        }
    }


def find_sets(query, limit=6, *, road_car=False):
    from .references import keywords

    terms = keywords(query)
    if "lakehouse" in terms:
        terms |= {"house", "cabin", "lakeside"}
    # A multiword vehicle brief should retrieve the subject rather than a
    # literal match on "front end", "door" or "wheels". Keep catalog search
    # unrestricted when invoked outside generation.
    motors = {"car", "coupe", "roadster", "sedan", "fastback", "supercar", "suv", "hatchback"}
    brands = {"porsche", "bmw", "ford", "ferrari", "tesla", "mclaren", "lamborghini"}
    exclude = {
        "loader",
        "motorcycle",
        "motorbike",
        "motorrad",
        "plane",
        "railway",
        "train",
        "truck",
        "tractor",
        "carriage",
        "helicopter",
        "bike",
        "kart",
        "transporter",
        "wagon",
    }
    rows = []
    for k, r in db("sets").items():
        title = tokens(r["name"] + " " + k)
        if road_car:
            if brands & terms and not title & brands & terms:
                continue
            if "bmw" in title and "r" in r["name"].lower().split():
                continue
            if not (title & motors or title & brands & terms) or title & (exclude - terms):
                continue
            if title & {"police", "fire", "race", "racing", "rally"} and not title & (
                terms - motors
            ) & (brands | {"police", "fire", "race", "racing", "rally"}):
                continue
            n = 5 * len(terms & title & brands) + len(terms & title & motors)
            if n and any(x in terms for x in title - brands - motors):
                n += 1
        else:
            n = len(terms & title)
            if terms & {"cabin", "lakehouse", "cottage", "chalet"}:
                if not title & {"house", "cabin", "lodge", "cottage", "chalet", "lakehouse"}:
                    continue
                n += 3 * len(
                    terms & title & {"cabin", "lakeside", "cottage", "chalet", "lakehouse"}
                )
        if n and r["size"] > 10:
            rows.append((-n, -min(r["size"], 1500), k, r))
    return [dict(number=k, **r) for _, __, k, r in sorted(rows)[:limit]]
