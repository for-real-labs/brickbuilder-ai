"""Connect catalog matches to complete, reviewed LDraw placement files."""

import re
from collections import Counter
from math import log
from time import monotonic

from . import omr
from .catalog import tokens
from .geometry import expand, sections


def match(shelf, targets, catalog):
    """Resolve exact main models first, then related sets in the same theme.

    Alternate builds of a set can describe a completely different object.
    Never turn a related model into an exact match or displace a later exact hit.
    """
    paths = {entry["file"][:-4]: key for key, entry in shelf.paths.items()
             if re.fullmatch(r"[0-9]+-[0-9]+\.mpd", entry["file"])}
    available = {row["number"]: row for row in catalog if row["number"] in paths}
    reserved = {row["number"] for row in targets}
    frequency = Counter(word for row in catalog for word in tokens(row["name"]))
    for target in targets:
        number = target["number"]
        if number in available:
            yield target, paths[number], available[number]
            continue
        # Another variant in this same result already supplied the model for this title.
        if any(n in available and available[n]["name"] == target["name"] for n in reserved):
            continue
        terms = tokens(target["name"]) - tokens(target["theme"])
        choices = []
        for other, row in available.items():
            if other in reserved or row["theme"] != target["theme"]:
                continue
            other_terms = tokens(row["name"]) - tokens(row["theme"])
            shared = terms & other_terms
            if not shared:
                continue
            overlap = target["parts"].keys() & row["parts"].keys()
            # One shared modifier can be misleading ("roller" skate vs
            # coaster). Keep the inventory, but require supporting evidence
            # for a substitute when both titles have unmatched terms.
            if len(shared) == 1 and terms != shared and other_terms != shared and not overlap:
                continue
            score = sum(log(1 + len(catalog) / frequency[w]) for w in sorted(shared))
            score += len(overlap) / 2 - abs(row["year"] - target["year"]) / 20
            choices.append((-score, other))
        if choices:
            _, related = min(choices)
            reserved.add(related)
            yield target, paths[related], available[related]


def load(studio, matches, budget):
    """Preserve whole documents. Large files stay available by path when input is expensive."""
    result = {}
    deadline = monotonic() + 6
    # Reserve at least 75% for construction and review. Allow for three input passes
    # at the cache-write rate, conservatively treating each source byte as a token.
    room = int(budget * 1_000_000 / (4 * 3 * 5))
    for target, path, row in matches:
        try:
            text = studio.load_reference(path)
            groups = sections(text)
            placements = len(expand(groups))
        except (OSError, ValueError, KeyError):
            continue
        _, url = omr.fetch(studio.shelf, path, text, deadline)
        # Only include the reviewed local file. Keep every submodel and transform.
        size = len(text.encode())
        inline = size <= room
        if inline:
            room -= size
        number = target["number"]
        meta = {
            "match": "exact" if row["number"] == number else "related",
            "number": row["number"], "name": row["name"], "path": path,
            "source_url": studio.shelf.presented[path]["source_url"], "download": url,
            "placements": placements, "sections": len(groups), "inline": inline,
        }
        result[number] = meta, text if inline else ""
        studio.whole_sources.append({"set": row["number"], "section": "whole model", "path": path,
                                     "source": meta["source_url"]})
    return result
