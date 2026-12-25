"""Find real subassemblies before construction and measure small, connected neighborhoods."""

import json
import re
from collections import Counter
from math import log
from time import monotonic

import numpy as np

from . import omr
from .assembly.fit import contacts
from .assembly.order import components
from .geometry import expand, sections


def _words(text):
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {word.removesuffix("s") for word in tokens if len(word) > 2} - {
        "and", "the", "with", "for", "from", "set", "model", "assembly", "built", "small", "large",
    }


def select(shelf, features):
    """Rank set subject and local component separately. Prefer specific section hits."""
    titles = {key: _words(title) for key, title in shelf.descriptions.items()}
    rows = []
    frequency = Counter()
    for ref, description in shelf.assemblies.items():
        key, _, section = ref.partition("#")
        name = _words(section.rsplit(".", 1)[0])
        terms = _words(description) | name
        rows.append((key, section, terms, name))
        frequency.update(terms | titles[key])
    weights = {word: log(1 + len(rows) / count) for word, count in frequency.items()}
    cutoff = min(6, 1.4 * log(1 + len(rows)))

    def score(query, terms):
        return sum(weights[word] for word in sorted(query & terms))

    used = set()
    for feature in features:
        subject = _words(feature["set"])
        target = _words(feature["feature"])
        shapes = _words(feature["parts"])
        ranked = []
        for key, section, terms, name in rows:
            if (key, section) in used:
                continue
            context = titles[key] | terms
            if not (subject & context or target & terms):
                continue
            relevance = (
                1.5 * score(subject, context) + score(subject, terms) * 0.5
                + 2 * score(target, terms) + score(target, name) + 0.6 * score(shapes, terms)
            )
            # A loose common word alone isn't a useful match.
            if relevance >= cutoff and (subject & context or target and target <= terms):
                ranked.append((-relevance, len(terms), key, section))
        if ranked:
            _, _, key, section = min(ranked)
            used.add((key, section))
            yield feature, key, section


def _neighborhood(studio, parts, feature, stock):
    """Focus on measured joints near a likely feature, keeping context bounded even for large sets."""
    target = _words(feature["feature"] + " " + feature["parts"])
    choices = []
    for part in parts:
        if not stock.get(part.name.removesuffix(".dat")) or part.name not in studio.lib.titles:
            continue
        title = studio.lib.titles[part.name]
        weight = len(target & _words(title)) * 3 + len(target & _words(part.section))
        choices.append((part, weight))
    if not choices:
        return []
    focus = max(choices, key=lambda pair: pair[1])[0].xyz
    closest = sorted(choices, key=lambda pair: np.linalg.norm(pair[0].xyz - focus))[:64]
    usable, scores = [], []
    for part, score in closest:
        try:
            if not studio.profiles.get(part.name).ports:
                continue
        except (KeyError, ValueError):
            continue
        usable.append(part)
        scores.append(score)
    links = contacts(usable, studio.profiles)
    groups = [group for group in components(links) if len(group) >= 2]
    if not groups:
        return []
    group = max(groups, key=lambda g: (max(scores[i] for i in g), len(g)))
    anchor = max(group, key=lambda i: (scores[i], len(links[i])))
    order = [anchor]
    for i in order:
        order.extend(j for j in sorted(links[i]) if j not in order)
        if len(order) >= 24:
            break
    order = order[:24]
    result = []
    for i in order:
        part = usable[i]
        part_id = part.name.removesuffix(".dat")
        colors = stock[part_id]
        result.append({
            "part": part_id,
            "name": studio.lib.titles[part.name][:80],
            "color": part.color if part.color in colors else colors[0],
            "xyz": (part.xyz - usable[anchor].xyz).round(5).tolist(),
            "rotation": part.rotation.round(6).ravel().tolist(),
            "joins": [n for n, j in enumerate(order) if j in links[i]],
        })
    return result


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
            parts = expand(sections(data), section)
            rows = _neighborhood(studio, parts, feature, stock)
        except (ValueError, KeyError):
            continue
        links = getattr(shelf, "presented", {}).get(key, {})
        examples[str(n)] = {
            "feature": feature["feature"], "path": key, "section": section,
            "source": links.get("source_url"), "download": url,
            "set": shelf.descriptions[key].split()[0], "title": shelf.assemblies[f"{key}#{section}"][:180],
            "parts": rows,
        }
    return examples
