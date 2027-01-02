"""Rank descriptions by meaning, literal terms, physical fit and a small verified-use prior."""

import math
import re
from collections import Counter, defaultdict

import numpy as np

from .search_queries import describe
from .techniques import words

_COMMON = (
    "a above across all an and are as assembly at avoid be "
    "below both build by can car current detail each feature first fix "
    "for from get in instead into is it keep lego like look "
    "make model more my need of on only or out over overall "
    "part piece same section should side so still surface than that the "
    "then there they thing this to too use using vehicle where with "
    "without small large "
)
STOP = frozenset(_COMMON.split())


def terms(s):
    return {t for t in words(s) if t not in STOP and len(t) > 1 and not t.isdigit()}


def part_numbers(text):
    return set(re.findall(r"(?i)\b\d{4,7}(?:[a-z][a-z0-9]*)?\b", text.lower()))


def compatible(item, mounts, config):
    """Never infer a missing measurement or coerce a Boolean to a numeric dimension."""
    requires = item.get("requires", {})
    if not isinstance(item.get("mounts"), list) or not isinstance(requires, dict):
        return False
    return any(mount in item["mounts"] for mount in mounts) and all(
        key in config
        and isinstance(valid, list)
        and any(
            config[key] == value and isinstance(config[key], bool) == isinstance(value, bool)
            for value in valid
        )
        for key, valid in requires.items()
    )


def bonus(count):
    # Proven on comparable accepted builds. Bounded even for a popular reference.
    return 0.035 * count / (count + 3)


def blend(original, expanded):
    """Let paraphrases clarify the original request while retaining its priority."""
    mixed = 0.6 * original + 0.4 * expanded
    return mixed / np.linalg.norm(mixed)


class Ranker:
    def __init__(self, rows, vectors=None, *, semantic_only=False):
        self.rows = list(rows)
        self.semantic_only = semantic_only
        self.postings = defaultdict(list)
        self.parts = defaultdict(list)
        self.features = []
        self.tokens = []
        freq = Counter()
        for i, row in enumerate(self.rows):
            tags = terms(row.feature)
            vocab = terms(row.details) | tags
            self.features.append(tags)
            self.tokens.append(vocab)
            freq.update(vocab)
            for word in vocab:
                self.postings[word].append(i)
            numbers = {part.lower() for part in row.parts}
            if row.kind in ("body", "section"):
                # Names often include the model year. Only construction notes
                # can supply implicit design numbers for these examples.
                numbers |= part_numbers(row.details)
            for part in numbers:
                self.parts[part].append(i)
        # Weight rare terms more, without allowing a single rare adjective to win.
        self.idf = {k: 1 + math.log((len(self.rows) + 1) / (n + 1)) for k, n in freq.items()}
        self.norm = [
            math.sqrt(
                sum(self.idf[t] * (2 if t in self.features[i] else 1) ** 2 for t in sorted(vocab))
            )
            or 1
            for i, vocab in enumerate(self.tokens)
        ]
        self.matrix = None
        if vectors and self.rows:
            self.matrix = np.stack([vectors[r.text] for r in self.rows])

    def query(self, feature, issue=None, *, vector=None, expansion=()):
        """Lexical and dense paths search independently before physical eligibility."""
        scores = defaultdict(float)
        issue = issue or {}
        for text, weight in [
            (feature["section"], 1.7),
            (feature["detail"], 1.0),
            (issue.get("observed", ""), 1.2),
            (issue.get("action", ""), 1.5),
            *[(phrase, 0.75) for phrase in expansion],
        ]:
            for term in terms(text) & self.idf.keys():
                scores[term] = max(scores[term], weight)
        norm = math.sqrt(sum(self.idf[t] * scores[t] ** 2 for t in sorted(scores))) or 1
        lexical = defaultdict(float)
        exact = defaultdict(list)
        if not self.semantic_only:
            for t in sorted(scores):
                for i in self.postings[t]:
                    factor = 2 if t in self.features[i] else 1
                    lexical[i] += self.idf[t] * factor * scores[t] / (self.norm[i] * norm)
            for p in sorted(part_numbers(describe(feature, issue))):
                for i in self.parts[p]:
                    exact[i].append(p)
        dense = self.matrix @ vector if self.matrix is not None and vector is not None else None
        candidates = set(lexical) | set(exact)
        if dense is not None:
            # Search the entire relevant pool, including entries that share no
            # literal term. Never truncate before checking hardware compatibility.
            candidates.update(np.flatnonzero(dense >= 0.40).tolist())
        hits = {}
        for i in sorted(candidates):
            row = self.rows[i]
            lex = lexical.get(i, 0.0)
            sim = float(dense[i]) if dense is not None else None
            if self.semantic_only:
                score = sim or 0.0
            elif sim is not None:
                score = 0.70 * sim + 0.30 * lex
            else:
                score = lex
            if i in exact:
                score += 0.45
            hits[row.id] = {
                "lexical": round(lex, 5),
                "score": round(score, 5),
                "matches": sorted(self.tokens[i] & scores.keys()),
            }
            if sim is not None:
                hits[row.id]["similarity"] = round(sim, 5)
            if i in exact:
                hits[row.id]["parts"] = exact[i]
        return hits


def methods(hits, catalog, mounts, config, history, limit=3, *, compare=False, sources=()):
    rows = []
    for doc, hit in hits.items():
        kind, _, key = doc.partition(":")
        if kind != "technique" or key not in catalog:
            continue
        item = catalog[key]
        if not compatible(item, mounts, config):
            continue
        support = set(hit["matches"])
        shape = support & terms(item["shape"])
        anchored = support & terms(item["feature"])
        if (
            item.get("advisory")
            and not anchored
            and not hit.get("parts")
            and hit.get("similarity", 0) < 0.55
        ):
            continue
        if not hit.get("parts") and hit.get("similarity", 0) < 0.43:
            if not (anchored or (shape and len(support) >= 2)):
                continue
            if item.get("specific") and not shape:
                continue
        record = {**hit, "id": key}
        wins = history.get(doc, 0)
        if wins:
            record["successes"] = wins
        # Prefer a documented mechanical fit when otherwise very close.
        fit = 0.015 if item.get("requires") else 0.0
        record["score"] = round(hit["score"] + fit + bonus(wins), 5)
        rows.append(record)
    # Ten variants of the same fix should not fill the entire shortlist.
    result, seen = [], set()
    primary = None
    paired = False
    # Keep an eligible lesson with its selected section when donors overlap.
    def priority(row):
        linked = catalog[row["id"]].get("source") in sources
        return (not linked, -row["score"], row["id"])

    for row in sorted(rows, key=priority):
        item = catalog[row["id"]]
        origin = item.get("variant_of", row["id"])
        base = catalog.get(origin, item)
        purpose = base.get("family") or base["benefit"].casefold().strip()
        if not result:
            primary = origin
        if purpose not in seen:
            seen.add(purpose)
            result.append(row)
        elif (
            compare
            and not paired
            and origin == primary
            and row["score"] >= 0.7 * result[0]["score"]
        ):
            # Only for an unresolved feature. Opus can pick either compatible
            # construction or decline both, within the usual shortlist.
            result.append(dict(row, alternative_to=result[0]["id"]))
            paired = True
        if len(result) >= limit:
            break
    return result


def references(candidates, hits, kind, history, *, region=None):
    """Combine geometry errors with text evidence solely inside the approved pool."""
    ranked = []
    for row in candidates:
        name = row["file"]
        doc = f"{kind}:{name}" + (f"/{region}" if region else "")
        match = hits.get(doc, {})
        wins = history.get(doc, 0)
        # Error units differ for whole cars and local landmarks. Keep measured
        # shape dominant. Similar descriptions can distinguish a close contest.
        scale = 0.25 if kind == "body" else 0.09
        fit = math.exp(-row["error"] / scale)
        score = 0.64 * fit + 0.36 * match.get("score", 0) + bonus(wins)
        ranked.append(
            {
                **row,
                "search": {
                    **match,
                    "fit": round(fit, 5),
                    "successes": wins,
                    "combined": round(score, 6),
                },
            }
        )
    return sorted(ranked, key=lambda r: (-r["search"]["combined"], r["error"], r["file"]))
