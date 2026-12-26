"""Find real subassemblies before construction and measure full assemblies."""

import json
import re
from collections import Counter
from itertools import pairwise
from math import log
from time import monotonic

import numpy as np

from . import omr
from .assembly.fit import contacts
from .catalog import concepts
from .geometry import expand, sections


def _words(text):
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {word.removesuffix("s") for word in tokens if len(word) > 2} - {
        "and", "the", "with", "for", "from", "set", "model", "assembly", "built", "small", "large",
    }


def _archive_sections(shelf):
    """The packaged index has the root first. Alternative models share one set number."""
    roots, families = set(), {}
    for path, entry in getattr(shelf, "paths", {}).items():
        if not isinstance(entry, dict):
            continue
        if names := entry.get("sections"):
            roots.add((path, next(iter(names))))
        if number := re.match(r"^(\d+)-\d+", entry.get("file", "")):
            families[path] = number[1]
    return roots, families


def _local_pairs(text):
    words = [w.removesuffix("s") for w in re.findall(r"[a-z]+", text.lower())[:10]]
    return set(pairwise(words))


def _heading(description):
    """Focus on the object being described before lists of incidental components."""
    heading = re.split(
        r"[,.:;]|\b(?:with|including|featuring|using|built|mounted|assembled|containing)\b",
        description.lower(),
        maxsplit=1,
    )[0]
    heading = " ".join(heading.split()[:7])
    return _words(heading) | concepts(heading)


def select(shelf, features, *, per_feature=1, require_technique=False):
    """Rank set subject and local component separately. Prefer specific section hits."""
    titles = {key: _words(title) | concepts(title) for key, title in shelf.descriptions.items()}
    roots, families = _archive_sections(shelf) if require_technique else (set(), {})
    rows = []
    frequency = Counter()
    for ref, description in shelf.assemblies.items():
        key, _, section = ref.partition("#")
        if (key, section) in roots:
            continue
        name = _words(section.rsplit(".", 1)[0])
        terms = _words(description) | name
        if require_technique:
            name |= concepts(section)
            terms |= name | concepts(description)
        heading = (
            _heading(description) if require_technique and description != shelf.descriptions[key] else set()
        )
        pairs = _local_pairs(description) | _local_pairs(section) if require_technique else set()
        rows.append((key, section, terms, name, heading, pairs))
        frequency.update(terms | titles[key])
    weights = {word: log(1 + len(rows) / count) for word, count in frequency.items()}
    cutoff = min(6, 1.4 * log(1 + len(rows)))

    def score(query, terms):
        return sum(weights[word] for word in sorted(query & terms))

    used = set()
    for feature in features:
        subject = _words(feature["set"]) | concepts(feature["set"])
        target = _words(feature["feature"]) | concepts(feature["feature"])
        specific = target - {"left", "right", "mid", "mounted", "front", "rear", "side", "back", "top", "lower",
                             "upper", "bottom", "two", "outer", "inner", "low", "high", "base", "red", "black"}
        if specific:
            target = specific
        shapes = _words(feature["parts"]) | concepts(feature["parts"])
        ranked = []
        phrases = (
            {(a, b) for a in subject - target for b in (target & shapes or target)}
            if require_technique
            else set()
        )
        for key, section, terms, name, heading, pairs in rows:
            if (key, section) in used:
                continue
            if require_technique:
                # Incidental vocabulary inherited from the set name is not evidence.
                evidence = (terms - titles[key]) | name
                if not (target & evidence or len(shapes & evidence) >= 2):
                    continue
                if "minifig" in terms and "minifig" not in target:
                    continue
            context = titles[key] | terms
            if not (subject & context or target & terms):
                continue
            relevance = (
                1.5 * score(subject, context) + score(subject, terms) * 0.5
                + 2 * score(target, terms) + 2 * score(target, name) + 0.6 * score(shapes, terms)
            )
            # A specific named subassembly can beat a weak title match (e.g.
            # a boxer engine inside a set titled only with its make and year).
            named = target & name
            technique = (target & terms) and (shapes & terms)
            if relevance >= cutoff and (
                subject & context or named or technique or target and target <= terms
            ):
                if subject & titles[key]:
                    relevance += cutoff
                if subject and subject <= titles[key]:
                    relevance += cutoff
                if require_technique:
                    # A separate seat or cockpit carries more useful evidence than
                    # a full vehicle that mentions a bucket and a seat in passing.
                    focus = heading | name
                    relevance += 2 * score(target, evidence) + 2 * score(shapes, evidence)
                    relevance += 3 * score(target, focus) + 2 * score(target & shapes, focus)
                    if focus & target:
                        if phrases & pairs:
                            relevance += 6 * cutoff
                        relevance += 2 * score(subject - target, focus)
                        relevance += score(subject - target, context)
                ranked.append((-relevance, len(terms), key, section))
        parents = set()
        for _, _, key, section in sorted(ranked):
            family = families.get(key, key)
            if family in parents:
                continue
            used.add((key, section))
            parents.add(family)
            yield feature, key, section
            if len(parents) >= per_feature:
                break


def _measure(studio, parts, feature, stock):
    """Use one shared origin for the usable rows and the rest of the reference."""
    target = _words(feature["feature"] + " " + feature["parts"])
    usable, scores, skipped = [], [], []
    for part in parts:
        if part.name not in studio.lib.titles:
            skipped.append((part, "unknown part"))
            continue
        if not stock.get(part.name.removesuffix(".dat")):
            skipped.append((part, "outside inventory"))
            continue
        try:
            if not studio.profiles.get(part.name).ports and part.name not in studio.profiles.wheels.names:
                skipped.append((part, "no known connector"))
                continue
        except (KeyError, ValueError):
            skipped.append((part, "unreadable geometry"))
            continue
        title = studio.lib.titles[part.name]
        usable.append(part)
        scores.append(3 * len(target & _words(title)) + len(target & _words(part.section)))
    if not parts:
        return [], []
    links = contacts(usable, studio.profiles)
    anchor = max(range(len(usable)), key=lambda i: (scores[i], len(links[i])), default=None)
    origin = usable[anchor].xyz if usable else parts[0].xyz
    shapes = [
        {"part": p.name, "color": p.color, "xyz": (p.xyz - origin).round(5).tolist(),
         "rotation": p.rotation.round(6).ravel().tolist(), "reason": reason}
        for p, reason in skipped
    ]
    order = sorted(range(len(usable)), key=lambda i: (
        i != anchor, np.linalg.norm(usable[i].xyz - origin), i
    ))
    index = {i: n for n, i in enumerate(order)}
    result = []
    for i in order:
        part = usable[i]
        part_id = part.name.removesuffix(".dat")
        colors = stock[part_id]
        result.append({
            "part": part_id,
            "name": studio.lib.titles[part.name][:80],
            "color": part.color if part.color in colors else 0 if part.color == 256 and 0 in colors else colors[0],
            "xyz": (part.xyz - origin).round(5).tolist(),
            "rotation": part.rotation.round(6).ravel().tolist(),
            "joins": sorted(index[j] for j in links[i]),
        })
    return result, shapes


def collect(studio, features):
    stock = json.loads(studio.ws.read("refs/stock.json"))
    shelf = studio.shelf
    sources, examples = {}, {}
    deadline = monotonic() + 9
    for n, (feature, key, section) in enumerate(select(shelf, features), 1):
        if key not in sources:
            try:
                text = studio.load_reference(key)
            except (OSError, ValueError, KeyError):
                continue
            data, url = omr.fetch(shelf, key, text, deadline)
            sources[key] = data, url
        data, url = sources[key]
        try:
            parts = list(studio.profiles.wheels.resolve(expand(sections(data), section)))
            rows, shapes = _measure(studio, parts, feature, stock)
        except (ValueError, KeyError):
            continue
        links = getattr(shelf, "presented", {}).get(key, {})
        examples[str(n)] = {
            "feature": feature["feature"], "path": key, "section": section,
            "source": links.get("source_url"), "download": url,
            "set": shelf.descriptions[key].split()[0], "title": shelf.assemblies[f"{key}#{section}"][:180],
            "parts": rows, "shape_only": shapes,
        }
    return examples
