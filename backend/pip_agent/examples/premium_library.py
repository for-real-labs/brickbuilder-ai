"""Local Premium reference search. Read only selected scripts. Never execute or unpack them."""

from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from urllib.parse import quote
from zipfile import ZipFile

from src.utils.prompt_parts_limit import without_piece_budgets

from . import LIBRARY, Entry, Example, entries, load, parse_example
from .retrieval import (
    NON_SUBJECT_WORDS,
    QUERY_CHARS,
    STOP_WORDS,
    ExampleFinder,
    Retrieval,
)
from .selection import REPOSITORY, prompt_reference
from .vocabulary import aircraft_query, expanded, words

REFERENCES = LIBRARY.parent / "premium"
ARCHIVE = LIBRARY.parent / "archive" / "models.zip"
# Construction analogues can share a body plan even when the named subject is rare.
FAMILIES = (
    words("bird owl hedwig parrot macaw eagle hawk woodpecker"),
    words("dragon wyvern drake"),
    words("dog puppy hound pug retriever bulldog"),
    words("cat kitten tiger lion leopard panther"),
    words("ship boat yacht sailboat schooner frigate"),
)
REVISION = "37e3a31ec2b62734bbb9e15fcd1fdf74a172af46"
# Color and scale alone often match an unrelated section (e.g. a green car for a green dragon).
GENERIC = (
    STOP_WORDS
    | NON_SUBJECT_WORDS
    | words(
        "display realistic collectible replica scale brick bricks white black red green blue yellow orange brown "
        "vintage custom classic highly emerald bright taking style size version featuring "
        "dark light grey gray gold silver pink purple tan one two three four five six seven eight nine ten"
    )
)


@lru_cache(maxsize=1)
def _archive() -> ZipFile:
    return ZipFile(ARCHIVE)


@lru_cache(maxsize=1)
def _curated() -> dict[str, Entry]:
    return {e.id: e for e in entries(REFERENCES)}


@lru_cache(maxsize=1)
def catalog() -> dict[str, Entry]:
    """Keep current descriptions and aliases when the same ID occurs in both collections."""
    result = _curated().copy()
    for line in _archive().read("index.jsonl").splitlines():
        row = json.loads(line)
        if row["id"] in result:
            continue
        row.pop("atlas")
        # Historical approvals used a different connector database.
        row["checked"] = False
        # Preserve the subject from the file name even on a generically titled section.
        row["keywords"] = " ".join(re.findall(r"[a-z]+", row["set"].replace("dragon-fly", "dragonfly")))
        entry = Entry(**row)
        result[entry.id] = entry
    return result


def read_reference(identity: str) -> Example:
    """Resolve an indexed ID before reading any bytes, including for agent requests."""
    if identity in _curated():
        return load(identity, REFERENCES)
    entry = catalog()[identity]
    return parse_example(entry, _archive().read(entry.id + ".py").decode("utf-8"))


@lru_cache(maxsize=1)
def _links() -> dict:
    return json.loads(_archive().read("omr-links.json"))


def reference(example: Example) -> dict:
    """Link to the original set or the exact historical script for an atlas section."""
    if example.entry.id in _curated():
        return prompt_reference(example, directory="premium")
    entry = example.entry
    record = prompt_reference(example, directory="archive")
    source = REPOSITORY.replace("/main/", f"/{REVISION}/") + f"examples/library/{quote(entry.id)}.py"
    number = re.match(r"^\d+-\d+", entry.set)
    links = _links().get(number[0], {}) if number else {}
    return {
        **record,
        "source_url": source,
        **links,
        **({"preview_label": "Set preview"} if links.get("preview_url") else {}),
    }


class PremiumFinder(ExampleFinder):
    """Reuse Pip's FTS index, set diversity and prompt budget. Expand queries at search time."""

    def shortlist(self, request: str) -> list[Entry]:
        return self._shortlist(aircraft_query(without_piece_budgets(request)))

    def _shortlist(self, request: str) -> list[Entry]:
        query = " ".join(request.split())[:QUERY_CHARS]
        terms = [w for w in dict.fromkeys(re.findall(r"\w+", query.lower())) if len(w) > 1 and w not in GENERIC]
        if not terms:
            return []
        known = catalog()
        numbers = {t for t in terms if t.isdecimal() and len(t) >= 3}

        def fits(e):
            return self._piece_limit is None or e.parts <= self._piece_limit

        if numbers:
            explicit = [e for e in known.values() if e.set.split("-")[0] in numbers]
            if explicit:
                subject = set(terms) - numbers
                return sorted(
                    (e for e in explicit if fits(e)),
                    key=lambda e: (-len(subject & words(e.search_description)), e.kind != "model"),
                )
        db = self._index(tuple(known.values()))
        direct = self._keywords(db, " ".join(terms))
        # Repeated generic words (wing, wings) can push the actual subject out
        # of the FTS pool. Give the leading subject a separate chance to match.
        if len(terms) > 1:
            direct.extend(self._keywords(db, terms[0])[:12])
        # Expand every query into alternate names without diluting the scores of literal hits.
        synonyms = expanded(set(terms)) - set(terms)
        related = self._keywords(db, " ".join(sorted(synonyms))) if synonyms else []
        ranked = [known[i] for i in dict.fromkeys(direct + related) if fits(known[i])]
        matches = {e.id: words(e.search_description) & set(terms) for e in ranked}
        # Prefer the first word that also matches a second detail of the brief.
        subject = next(
            (t for t in terms if any(t in matches[e.id] and len(matches[e.id]) > 1 for e in ranked)), None
        )

        def score(e):
            overlap = matches[e.id]
            return (subject in overlap and len(overlap) > 1, len(overlap), e.id in _curated())

        return sorted(ranked, key=score, reverse=True)

    def _analogues(self, terms, candidates):
        """Favor a matching subject and substantial relatives over incidental color/detail hits."""
        family = next((group for group in FAMILIES if group & terms), None)
        if not family:
            return []
        subject = family & terms
        related = self._shortlist(" ".join(sorted(family)))
        pool = dict.fromkeys([*candidates, *related])

        def score(entry):
            # Mentions deep in a scene description often refer to small accessories.
            title = words(" ".join(entry.title.split()[:7]))
            return (bool(subject & title), entry.kind == "model", len(terms & words(entry.title)), entry.parts)

        relevant = [e for e in pool if family & words(" ".join(e.title.split()[:7])) and e.parts >= 20]
        if not relevant:
            return []
        ranked = sorted(relevant, key=score, reverse=True)
        independent = {}
        for entry in ranked:
            independent.setdefault(entry.set, entry)
        return list(dict.fromkeys([*independent.values(), *ranked]))

    def _find(self, request: str, started: float) -> Retrieval:
        request = aircraft_query(without_piece_budgets(request))
        candidates = self._shortlist(request)
        # A precise curated alias ("cabin") disambiguates short briefs from truck cabs.
        terms = words(request) - GENERIC
        exact = [
            e
            for e in _curated().values()
            if terms and terms <= words(e.keywords) and (self._piece_limit is None or e.parts <= self._piece_limit)
        ]
        if exact:
            candidates = exact
        elif not any(t.isdecimal() and len(t) >= 3 for t in terms) and (family := self._analogues(terms, candidates)):
            candidates = family
        elif candidates:
            # Require a direct subject match before adding examples automatically.
            explicit = {t for t in terms if t.isdecimal() and len(t) >= 3}

            def description(entry):
                return words(entry.search_description) | ({entry.set.split("-")[0]} & explicit)

            anchor = terms & description(candidates[0])
            if not anchor:
                anchor = expanded(terms) & description(candidates[0])
            # Don't load a staircase for a "phoenix taking flight".
            if len(terms) >= 2 and len(anchor) == 1 and not explicit:
                first = next((w for w in re.findall(r"[a-z0-9]+", request.lower()) if w in terms), "")
                if not expanded({first}) & anchor:
                    return Retrieval(note="No strong subject match", seconds=time.monotonic() - started)
            candidates = [e for e in candidates if anchor & description(e)]
        ranked = [e.id for e in candidates]
        known = catalog()
        chosen = self._fitting(ranked, known)
        if (
            chosen
            and chosen[0].kind == "submodel"
            and not any(e.kind == "model" for e in chosen[:3])
            and self._piece_limit is None
        ):
            parent = next((e for e in known.values() if e.set == chosen[0].set and e.kind == "model"), None)
            if parent and parent.chars + chosen[0].chars <= self._budget:
                chosen = self._fitting([parent.id, *ranked], known)
        return Retrieval(
            tuple(read_reference(e.id) for e in chosen[:3]),
            "keywords" if chosen else "none",
            "Local Premium reference search",
            time.monotonic() - started,
        )
