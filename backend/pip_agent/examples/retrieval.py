"""Finding the examples closest to a request.

Every example has a plain-English description of what it is. A request is matched against them
in two steps: a keyword search shortlists the
descriptions that share words with the request, and Jev, a semantic reranker, scores how well
each of those matches what was asked. The best few that fit the prompt are returned, at most two
from one set, so a request for a fire station gets fire stations and not whichever buildings
come first.

Jev is a paid service and needs ``TYPESAFE_API_KEY``. Local installs can use the API directly.
When the key or the service is missing, the keyword ranking is used on its own and
the result says so. Retrieval never stops a build: any failure yields no examples and a note.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
from contextlib import closing
import time
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import httpx

from src.utils.prompt_parts_limit import without_piece_budgets

from . import LIBRARY, MOST_SHOWN, PROMPT_BUDGET, Entry, Example, entries, load

JEV_MODEL = "jev-1.13.0"
JEV_USD_PER_MILLION_INPUT_TOKENS = Decimal("0.042")  # output tokens are free (docs.typesafe.ai/models, 2026-11)
POOL = 40  # ranked results asked for, enough to fill the prompt after leaving out what does not fit
PER_SET = 2
TIMEOUT_SECONDS = 45
QUERY_CHARS = 2000
STOP_WORDS = frozenset("a an the with for of and to in on from that this is it as at by be me my i please build "
                       "make create lego model set".split())
NON_SUBJECT_WORDS = frozenset("can could would you should want use using looks like "
                              "small smaller large larger tiny compact miniature big little detailed simple".split())


@dataclass(frozen=True)
class Retrieval:
    """What was found for one request, and what finding it cost."""

    examples: tuple[Example, ...] = ()
    engine: str = "none"  # "jev", "keywords" or "none"
    note: str = ""  # why Jev was not used, or why nothing was found
    seconds: float = 0.0
    input_tokens: int = 0
    cost_usd: Decimal = Decimal(0)

    def record(self) -> dict:
        """For the build's own record: which examples, found how, at what cost."""
        return {"engine": self.engine, "note": self.note, "seconds": round(self.seconds, 2),
                "input_tokens": self.input_tokens, "estimated_cost_usd": str(self.cost_usd),
                "examples": [example.entry.id for example in self.examples]}


class JevUnavailable(RuntimeError):
    """Jev could not rank this request; the keyword ranking stands in."""


def jev_scores(query: str, questions: dict, api_key: str, *, timeout: float) -> tuple[list[float], int]:
    """Score each question in insertion order using one System One request."""
    try:
        response = httpx.post("https://api.typesafe.ai/v1/systemone",
                              headers={"Authorization": f"Bearer {api_key}"},
                              json={"model": JEV_MODEL, "state": query, "questions": questions},
                              timeout=timeout)
        response.raise_for_status()
        packet = response.json()
        scores = [float(packet["answers"][name]["noul"]) for name in questions]
        tokens = int(packet["usage"]["input_tokens"])
        if tokens < 0 or any(not math.isfinite(score) or not 0 <= score <= 1 for score in scores):
            raise ValueError("Invalid ranking")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
        raise JevUnavailable("the reranking API did not return usable results") from None
    return scores, tokens


class ExampleFinder:
    def __init__(self, cache_dir: Path | str, *, library: Path = LIBRARY, api_key: str | None = None,
                 budget: int = PROMPT_BUDGET,
                 piece_limit: int | None = None):
        self._cache = Path(cache_dir) / "examples"
        self._library = library
        self._key = os.environ.get("TYPESAFE_API_KEY", "") if api_key is None else api_key
        self._budget = budget
        self._piece_limit = piece_limit

    def find(self, request: str) -> Retrieval:
        started = time.monotonic()
        try:
            return self._find(request, started)
        except Exception as exc:  # an example is a help, never a reason to fail a build
            return Retrieval(note=f"examples could not be searched ({type(exc).__name__})",
                             seconds=time.monotonic() - started)

    def _find(self, request: str, started: float) -> Retrieval:
        listed = entries(self._library)
        if self._piece_limit is not None:
            request = without_piece_budgets(request)
        query = " ".join(request.split())[:QUERY_CHARS]
        if not listed or not query:
            return Retrieval(note="the example library is empty" if not listed else "the request has no words")
        known = {entry.id: entry for entry in listed}
        if self._piece_limit is not None:
            chosen = self._fitting(self._within_piece_limit(listed, query, self._piece_limit), known)
            if chosen:
                return Retrieval(tuple(load(entry.id, self._library) for entry in chosen), "keywords",
                                 "found relevant examples within the piece limit", time.monotonic() - started)
        database = self._index(listed)
        engine, note, tokens = "jev", "", 0
        try:
            ranked, tokens = self._jev(database, query)
        except JevUnavailable as exc:
            engine, note = "keywords", f"Jev was not used ({exc}); examples were ranked by shared words"
            ranked = self._keywords(database, query)
        chosen = self._fitting(ranked, known)
        cost = (Decimal(tokens) * JEV_USD_PER_MILLION_INPUT_TOKENS / Decimal(1_000_000)).quantize(Decimal("0.000001"))
        if not chosen:
            note = (note + "; " if note else "") + "no example matched the request"
        return Retrieval(tuple(load(entry.id, self._library) for entry in chosen), engine if chosen else "none", note,
                         time.monotonic() - started, tokens, cost)

    # ----- the search index ----------------------------------------------

    def _index(self, listed: tuple[Entry, ...]) -> Path:
        """A SQLite file of the descriptions, rebuilt when the library changes."""
        descriptions = [(entry.id, entry.search_description) for entry in listed]
        signature = hashlib.sha256("\n".join(f"{identity}\t{description}" for identity, description in descriptions)
                                   .encode()).hexdigest()
        path = self._cache / f"descriptions-{signature[:16]}.sqlite"
        if path.is_file():
            return path
        self._cache.mkdir(parents=True, exist_ok=True)
        # Several builds can populate the same index in one worker.
        with tempfile.TemporaryDirectory(dir=self._cache) as scratch:
            temporary = Path(scratch) / path.name
            with closing(sqlite3.connect(temporary)) as database, database:
                database.execute("CREATE TABLE candidates(id TEXT PRIMARY KEY, full_description TEXT NOT NULL)")
                database.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, body)")
                database.executemany("INSERT INTO candidates VALUES(?,?)", descriptions)
                database.executemany("INSERT INTO search VALUES(?,?)", descriptions)
            os.replace(temporary, path)
        return path

    # ----- ranking -------------------------------------------------------

    @staticmethod
    def _within_piece_limit(listed: tuple[Entry, ...], query: str, limit: int) -> list[str]:
        """Require one subject word for short requests and at least two and half for longer ones."""
        terms = set(re.findall(r"\w+", query.casefold())) - STOP_WORDS
        subject = terms - NON_SUBJECT_WORDS
        if not subject:
            return []
        minimum = 1 if len(subject) == 1 else max(2, math.ceil(len(subject) / 2))
        ranked = []
        for entry in listed:
            if entry.parts > limit:
                continue
            words = set(re.findall(r"\w+", entry.search_description.casefold()))
            overlap = len(subject & words)
            if overlap >= minimum:
                ranked.append((-overlap, -len(terms & words), not entry.checked, entry.id))
        return [identity for _, _, _, identity in sorted(ranked)]

    def _jev(self, database: Path, query: str) -> tuple[list[str], int]:
        if not self._key:
            raise JevUnavailable("TYPESAFE_API_KEY is not set")
        candidates = self._keywords(database, query)[:POOL]
        if not candidates:
            return [], 0
        with sqlite3.connect(database) as db:
            descriptions = dict(db.execute("SELECT id, full_description FROM candidates"))
        questions = {str(index): {"type": "noul", "instructions": [
            "Would this LEGO model or part of it help build the requested design?", descriptions[entry_id],
        ]} for index, entry_id in enumerate(candidates)}
        scores, tokens = jev_scores(query, questions, self._key, timeout=TIMEOUT_SECONDS)
        return [candidates[index] for index in sorted(range(len(scores)), key=scores.__getitem__, reverse=True)], tokens

    @staticmethod
    def _keywords(database: Path, query: str) -> list[str]:
        words = [word for word in re.findall(r"\w+", query.casefold()) if word not in STOP_WORDS]
        if not words:
            return []
        expression = " OR ".join(f'"{word}"' for word in dict.fromkeys(words))
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
            return [row[0] for row in connection.execute(
                "SELECT id FROM search WHERE search MATCH ? ORDER BY rank, id LIMIT ?", (expression, POOL))]

    def _fitting(self, ranked: list[str], known: dict[str, Entry]) -> list[Entry]:
        """The best-ranked examples that fit the prompt together, a few per set."""
        chosen: list[Entry] = []
        used, per_set = 0, Counter()
        for identity in ranked:
            entry = known.get(identity)
            if entry is None or entry in chosen or per_set[entry.set] >= PER_SET or used + entry.chars > self._budget:
                continue
            chosen.append(entry)
            used += entry.chars
            per_set[entry.set] += 1
            if len(chosen) == MOST_SHOWN:
                break
        return chosen
