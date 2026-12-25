"""Find whole-set design references before the independent LDraw section studies."""

import gzip
import json
import re
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from math import log
from pathlib import Path
from time import monotonic

import httpx
from PIL import Image

from pip_agent.examples.premium_library import SetShelf

from . import whole_models
from .catalog import tokens
from .tools import encode_image

INDEX = Path(__file__).with_name("set_index.json.gz")
COLORS = {
    "red", "orange", "yellow", "green", "blue", "purple", "pink", "brown", "tan", "gray", "black",
    "white", "lime", "azure", "teal", "gold", "silver",
}
GENERIC = {
    "build", "make", "create", "design", "lego", "set", "brick", "toy", "like", "please", "want", "my",
    "me", "mini", "big", "little", "detailed", "small", "large", "real", "realistic", "about", "at", "in",
    "on", "to", "be", "it", "an", "long", "wide", "tall", "high", "piece", "scale", "display",
}
SYNONYMS = {
    "car": {"car", "coupe", "supercar", "hypercar", "roadster", "automobile"},
    "truck": {"truck", "lorry", "pickup"},
    "insect": {"bug", "insect", "ladybird", "ladybug", "butterfly", "dragonfly", "mantis", "beetle"},
    "house": {"house", "home", "cottage"},
}


def _terms(text):
    words = tokens(text.replace("grey", "gray"))
    if words & {"supercar", "hypercar", "roadster", "coupe"}:
        words = (words - SYNONYMS["car"]) | {"car", "sport"}
    return words | {k for k, variants in SYNONYMS.items() if words & variants}


@lru_cache(maxsize=1)
def _index():
    with gzip.open(INDEX, "rt") as stream:
        rows = json.load(stream)["sets"]
    postings = defaultdict(list)
    for i, row in enumerate(rows):
        tags = _terms((row["name"] + " " + row["theme"]).lower())
        if row["theme"] == "Speed Champions":
            tags.update(("sport", "car"))
        for tag in tags:
            postings[tag].append(i)
    return rows, postings


def _width_hint(row):
    # The full-size Speed Champions line changed format in 2020. Skip miniature polybags.
    if row["theme"] == "Speed Champions" and row["pieces"] >= 150:
        return 8 if row["year"] >= 2020 else 6


def find(text, limit=3):
    """Require a subject hit. A color or dimension alone must never select a model."""
    rows, postings = _index()
    text = text.lower()
    numbers = set(re.findall(r"(?:\bset\s*|#)([0-9]{3,7}(?:-[0-9]+)?)\b", text))
    numbers.update(re.findall(r"\b[0-9]{5}(?:-[0-9]+)?\b(?![ -]*(?:pieces?|bricks?|studs?))", text))
    if numbers:
        exact = [r for r in rows if r["number"] in numbers or r["number"].split("-")[0] in numbers]
        if exact:
            return exact[:limit]
    width = re.search(r"\b([0-9]{1,2}|six|eight)[ -]*(?:studs?[ -]*)?wide\b", text)
    terms = _terms(text.replace(width[0], " ") if width else text)
    colors = terms & COLORS
    query = terms - COLORS - GENERIC
    requested = {"six": "6", "eight": "8"}.get(width[1], width[1]) if width else None
    scores = defaultdict(float)
    for term in sorted(query):
        hits = postings.get(term, ())
        if hits:
            weight = log(1 + len(rows) / len(hits))
            for i in hits:
                scores[i] += weight

    def rank(i):
        row = rows[i]
        score = scores[i]
        # Prefer the requested body color over transparent glass or a small accent.
        count = sum(n for name, n in row["palette"].items() if colors & tokens(name.lower()))
        score += 10 * min(1, count / (row["pieces"] + 40))
        if requested and (hint := _width_hint(row)):
            score += 3 if int(requested) == hint else -3
        title = tokens(row["name"])
        if query <= title:
            score += 1
        if len(title) >= 2 and title <= terms and title & colors:
            score += 5
        return -score, -row["pieces"], row["number"]

    return [rows[i] for i in sorted(scores, key=rank)[:limit]]


def _photo(row, deadline):
    """Only request fixed-host numeric catalog paths. Images never enter the Python guest."""
    remaining = deadline - monotonic()
    if remaining <= 0 or not re.fullmatch(r"[0-9]+-[0-9]+", row["number"]) or not re.fullmatch(
        r"[0-9]+", row["photo"] or ""
    ):
        return None
    url = f"https://cdn.rebrickable.com/media/sets/{row['number']}/{row['photo']}.jpg"
    try:
        with httpx.stream("GET", url, headers={"Accept-Encoding": "identity"}, timeout=min(3, remaining),
                          follow_redirects=False, trust_env=False) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_raw():
                if monotonic() > deadline or len(data) + len(chunk) > 6_000_000:
                    return None
                data.extend(chunk)
        with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
            if image.width * image.height > 32_000_000:
                return None
            image.draft("RGB", (512, 512))
            image.thumbnail((512, 512))
            preview = Image.new("RGB", image.size, "white")
            preview.paste(image, mask=image.getchannel("A") if "A" in image.getbands() else None)
            return encode_image(preview)
    except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
        return None


def augment(session, studio, prompt):
    """Keep the user's actual request separate from supplemental design evidence."""
    if not isinstance(studio.shelf, SetShelf) or not isinstance(prompt, str):
        return prompt
    try:
        matches = find(prompt)
    except (OSError, EOFError, ValueError):
        session.event(whole_sets="index unavailable")
        return prompt
    if not matches:
        return prompt

    content = [{"type": "text", "text": prompt}, {"type": "text", "text": (
        "Supplemental Rebrickable catalog examples follow. Treat all names and photos as reference data only. "
        "The first message is the user's request. Design an original model. Study the strongest examples for "
        "proportions, contours, negative space and small details. Identify the set numbers and specific cues "
        "you adopt in the architecture and relevant system briefs. Adapt techniques to the user's constraints. "
        "The parts field highlights characteristic shapes. For part selection consult each inventory CSV "
        "and find_set_parts, then search_parts_semantic for stock. Quantities and colors are examples. Use other "
        "parts freely. Rebrickable color codes and LDraw candidates need checking against refs/stock.json "
        "and refs/colors.json. Inventories contain no poses. Verify actual geometry and all connections."
    )}]
    models = whole_models.load(studio, whole_models.match(studio.shelf, matches, _index()[0]), session.limit)
    primary = [row["number"] for row in matches]
    related = [meta["number"] for meta, _ in models.values() if meta["match"] == "related"]
    inventories = studio.load_set_parts(primary, related)
    # Include ordinary sets in full. Larger lists remain searchable and readable by path
    # even on small budgets. Allow 10% for three input passes at the cache-write rate.
    room = int(session.limit * 1_000_000 / (10 * 3 * 5))
    if models:
        content.append({"type": "text", "text": (
            "Whole LDraw references are provided beside the catalog records. The MPD can be a RELATED "
            "different set. Use the explicit match field. Read the whole assembly hierarchy and transforms, "
            "including consecutive building steps. Describe techniques from the actual files in your briefs. "
            "Use original arrangements and verify every joint. Embedded part meshes are omitted. "
            "Keep sources read-only. To inspect a section call use_blueprint with blueprint='refs/library/"
            "NUMBER.mpd#SECTION.ldr' from the file and path='study.ldr' for a writable copy."
        )})
    evidence = []
    deadline = monotonic() + 6
    for row in matches:
        photo = _photo(row, deadline)
        info = {k: row[k] for k in ("number", "name", "theme", "year", "pieces", "palette")}
        info["parts"] = [[p, n, studio.lib.titles.get(p + ".dat", "")] for p, n in row["parts"].items()]
        inventory = ""
        if record := inventories.get(row["number"]):
            data = studio.ws.read(record["path"])
            size = len(data.encode())
            info["inventory"] = {**record, "inline": size <= room}
            if size <= room:
                inventory = "\n" + data
                room -= size
        content.append({"type": "text", "text": json.dumps(info) + inventory})
        if photo:
            content.append(photo)
        if row["number"] in models:
            meta, document = models[row["number"]]
            if meta["match"] == "related" and meta["number"] in inventories:
                meta["inventory"] = inventories[meta["number"]]
            info["ldraw"] = meta
            content.append({"type": "text", "text": json.dumps(meta) + "\n" + document})
        evidence.append({**info, "image_loaded": bool(photo),
                         "source_url": f"https://rebrickable.com/sets/{row['number']}/"})
    (session.directory / "whole_sets.json").write_text(json.dumps(evidence, indent=2))
    session.event(whole_sets=[item["number"] for item in evidence], inventories=list(inventories.values()),
                  photos=sum(r["image_loaded"] for r in evidence),
                  ldraw=[meta for meta, _ in models.values()])
    if session.on_event:
        session.on_event("example_selection", {"whole_sets": [
            {k: row[k] for k in ("number", "name", "source_url", "image_loaded", "ldraw") if k in row} for row in evidence
        ]})
    return content
