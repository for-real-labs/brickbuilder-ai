"""Local, explainable retrieval over shapes, functions and parts seen in real assemblies."""

import re
from collections import Counter, defaultdict
from math import log

from .set_parts import SetParts

# Normalize both the designer's query and the LDraw terminology. Phrase matches
# have priority over incidental matches (e.g. a steering wheel versus a tyre).
CONCEPTS = {
    "tyre": ("tire", "rubber tire", "tyre", "tread rubber"),
    "rim": ("rim", "wheel hub", "alloy wheel", "spoked wheel"),
    "windscreen": ("windscreen", "windshield", "front glass", "front window", "wind screen"),
    "chassis": ("chassis", "car base", "vehicle base", "automobile base"),
    "mudguard": ("mudguard", "fender", "wheel arch", "wheel well", "haunch", "over the wheel"),
    "grille": ("grill", "grille", "air intake", "vent", "louvre", "louver", "slat"),
    "spoiler": ("spoiler", "rear wing", "ducktail"),
    "gear": ("cog", "gear", "teeth"),
    "tile": ("tile", "smooth top", "studless finish", "smooth"),
    "wedge": ("wedge", "wing plate", "tapered plate", "triangular plate"),
    "slope": ("slope", "ramp", "inclined", "bevel"),
    "curved": ("curved", "curve", "bowed", "bow"),
    "round": ("round", "disc", "circular", "disk"),
    "bracket": ("bracket", "sideways studs", "studs on side", "snot", "side stud"),
    "hinge": ("hinge", "pivot", "folding"),
    "axle": ("axle", "shaft", "cross axle"),
    "pin": ("pin", "peg"),
    "headlight": ("headlight", "headlamp", "front lamp"),
    "leaf": ("leaf", "leaves", "foliage", "frond"),
    "branch": ("branch", "bough", "limb"),
    "claw": ("claw", "talon"),
    "wing": ("wing", "feather"),
    "car": ("car", "supercar", "coupe", "roadster", "automobile"),
    "glass": ("glass", "glazing", "pane"),
}

STOP = {
    "the", "with", "for", "and", "from", "over", "onto", "under", "without", "having", "this", "that",
    "part", "brickbuilder", "model", "stud", "studs",
}


def tokens(text):
    return {w.removesuffix("s") for w in re.findall(r"[a-z][a-z0-9]+", text.lower()) if w not in STOP}


def concepts(text):
    phrase = " " + " ".join(re.findall(r"[a-z0-9]+", text.lower())) + " "
    return {k for k, variants in CONCEPTS.items() if any(
        f" {v} " in phrase or f" {v}s " in phrase or f" {v}es " in phrase for v in variants
    )}


def dimensions(text):
    # Keep the requested footprint intact. LDraw uses both 2x4 and 2 x 4.
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\b", text.lower())
    return sorted(match.groups()) if match else None


class Catalog:
    def __init__(self, library):
        self.titles = library.titles
        self.set_parts = SetParts()
        self.colors = {v[0].lower().replace("_", " "): k for k, v in library.colors.items()}
        self.index = defaultdict(set)
        self.labels = {}
        self.dimensions = {}
        for name, title in self.titles.items():
            labels = tokens(title) | concepts(title)
            self.labels[name] = labels
            self.dimensions[name] = dimensions(title)
            for token in labels:
                self.index[token].add(name)
        self.weight = {term: log(1 + len(self.labels) / len(ids)) for term, ids in self.index.items()}

    def search(self, query, limit, stock=None, example=(), *, in_sets=False, study=""):
        text = query.lower()
        plain = tokens(text)
        intent = concepts(text)
        size = dimensions(text)
        tone = next((self.colors[word] for word in sorted(self.colors, key=len, reverse=True)
                     if " " + word + " " in " " + text + " "), None)
        numbers = set(re.findall(r"\b[0-9]+\b", text))
        seen = Counter(p["part"] + ".dat" for p in example)
        pool = set(seen)
        for word in plain | intent:
            pool.update(self.index.get(word, ()))
        if size:
            pool.update(name for name, match in self.dimensions.items() if match == size)
        explicit = {s.removesuffix(".dat") + ".dat" for s in text.split()}
        pool.update(explicit & self.titles.keys())
        ranked = []
        for name in pool:
            if name not in self.labels:
                continue
            sources = self.set_parts.matches(name, study)
            if in_sets and not sources:
                continue
            part = name.removesuffix(".dat")
            if stock is not None and not stock.get(part):
                continue
            if tone is not None and stock is not None and tone not in stock[part]:
                continue
            terms = self.labels[name]
            matched = terms & (plain | intent)
            score = sum(self.weight[t] for t in sorted(matched))
            score += 9 * len(intent & terms)
            if "windscreen" in intent and self.titles[name].startswith("Windscreen"):
                score += 12
            if name in seen:
                score += 3 + log(1 + seen[name])
            if size:
                score += 18 if self.dimensions[name] == size else -6
            if numbers and not size:
                score += 12 * len(numbers.intersection(re.findall(r"\b[0-9]+\b", self.titles[name])))
            # Break close matches using real set evidence. Never add unrelated inventory
            # rows to the candidate pool or override explicit IDs and stock constraints.
            if sources and (matched or (size and self.dimensions[name] == size)):
                score += 2 + log(1 + len(sources))
                if self.set_parts.primary.intersection(sources):
                    score += 2
            if name in explicit:
                score += 100
            if re.search(r"\d+p[a-z0-9]+\.dat", name) or "pattern" in terms:
                score -= 4
            if score > 0:
                ranked.append((-score, len(self.titles[name]), name))
        return {name: self.titles[name] + self.set_parts.describe(name, study)
                for _, _, name in sorted(ranked)[:min(40, max(1, limit))]}


def blueprint_score(words, local, text, context):
    """Prioritize a named component over incidental words in the parent title."""
    focus = words - {"car", "sport", "truck", "side", "rear", "front", "left", "right", "back", "top"}
    focus = focus or words
    direct = focus & local
    relevant = focus & text
    if words and not (direct or relevant):
        return 0
    score = 10 * len(direct) + 4 * len(relevant) + 2 * len(words & (local | text | context))
    if direct == focus:
        score += 5
    score += 5 * len((words - local - text) & context)
    if words <= (local | text | context):
        score += 7
    if "car" in words and "car" in context:
        score += 4
        if "wheel" in focus and {"rim", "tyre"} <= text:
            score += 7
        if {"race", "sport", "speed"} & context:
            score += 3
    # Prefer a descriptive section with build evidence over empty wrapper submodels.
    evidence = text & {"pin", "clip", "axle", "plate", "bar", "tile", "bracket", "slope", "brick"}
    score += min(3, len(evidence))
    if "wheel" in focus and "steering" not in words and "steering" in text:
        score -= 8
    return score
