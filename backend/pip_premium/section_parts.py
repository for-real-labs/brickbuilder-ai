"""Small inverted index over the actual elements in the trusted reference archive.

A joint or surface treatment is often invisible in an assembly's title. Build
once per installed library. This is an advisory shortlist. Geometry, mating
sites and current stock are still measured from the original MPD per request.
"""

import re
from collections import Counter, defaultdict
from functools import cache, lru_cache
from math import log
from zipfile import ZipFile

from pip_agent.examples.premium_library import ARCHIVE


def labels(title):
    terms = {t.removesuffix("s") for t in re.findall("[a-z]+", title.lower())}
    return terms - {
        "plate",
        "brick",
        "and",
        "without",
        "with",
        "the",
        "stud",
        "part",
        "pattern",
        "on",
        "for",
        "or",
        "to",
        "a",
        "x",
    }


def index_model(text, terms, transparent):
    contents = defaultdict(list)
    name = "main.ldr"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("0 FILE "):
            name = line[7:].strip().lower().replace("\\", "/")
        if line.startswith(("1 ", "1\t")):
            fields = line.split(maxsplit=14)
            if len(fields) == 15:
                contents[name].append((fields[14].lower().replace("\\", "/"), fields[1]))
    memo = {}

    def summary(section, path=()):
        if section in memo:
            return memo[section]
        if section in path or len(path) > 48:
            return 1601, Counter()
        size = 0
        features = Counter()
        for child, color in contents[section]:
            if child in contents:
                n, nested = summary(child, (*path, section))
                size += n
                features.update(nested)
            else:
                size += 1
                features.update(terms(child))
                if color in transparent:
                    features["transparent"] += 1
            if size > 1600:
                break
        memo[section] = (size, features)
        return size, features

    for section in contents:
        n, features = summary(section)
        if 3 <= n <= 1600:
            yield section, n, features


@lru_cache(maxsize=1)
def build(library):
    @cache
    def terms(name):
        return labels(library.titles.get(name, ""))

    transparent = {str(code) for code, (name, _) in library.colors.items() if name.startswith("Trans_")}
    by_element = defaultdict(dict)
    from pip_agent.examples.premium_library import SetShelf

    shelf = SetShelf(None)
    with ZipFile(ARCHIVE) as archive:
        for key in shelf.paths:
            for section, n, features in index_model(archive.read(key).decode(), terms, transparent):
                if f"{key}#{section}" not in shelf.assemblies:
                    continue
                for token, count in features.items():
                    by_element[token][key, section] = (n, count)
    return dict(by_element)


def related(index, cues):
    """Favor multiple distinct matching parts with a high local concentration."""
    scores = Counter()
    diversity = Counter()
    for token in sorted(cues):
        postings = index.get(token, {})
        weight = min(5, log(1 + 10000 / max(1, len(postings))))
        for ref, (n, count) in postings.items():
            scores[ref] += weight * min(count, 4) ** 0.5 / (1 + n / 70) ** 0.5
            diversity[ref] += 1
    return {k: v for k, v in scores.items() if diversity[k] >= 2}
