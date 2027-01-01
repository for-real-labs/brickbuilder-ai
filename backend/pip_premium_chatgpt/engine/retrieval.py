"""One retrieval session per workshop job. No client data in the reference cache."""

import json
import sqlite3

from . import embeddings, experience, hybrid, provider, search_catalog, search_queries
from .paths import CACHE, write_json

MODES = ("auto", "keywords", "sonnet", "opus", "hybrid", "hybrid+sonnet", "hybrid+opus")
UNAVAILABLE = (provider.BudgetError, provider.ProviderError, ValueError, sqlite3.Error, OSError)


def begin(design, domain, *, resume=False):
    """Use local keyword search on the original brief if planning failed."""
    if (
        not design.lookup
        or not hasattr(design.o, "retrieval")
        or not design.o.workshop
        or design.o.strategy != "G"
        or not design.target
        or getattr(design, "retrieval", None) is not None
    ):
        return
    path = design.path / "target.json"
    if not path.is_file():
        return
    record = json.loads(path.read_text())
    if "fallback" in record:
        brief = record.get("brief", "").strip()
        if not brief:
            return
        session = Search(design, domain, brief, mode="keywords")
    else:
        layout = (record.get("vehicle") or {}).get("layout")
        scope = layout if layout in ("passenger", "coupe") else domain
        session = Search(design, scope, record.get("subject", ""))
    design.retrieval = session
    if not resume:
        session.prepare("draft")


class Search:
    def __init__(self, design, scope, subject, *, directory=CACHE, mode=None):
        self.design = design
        self.scope = scope
        self.subject = subject
        self.history = experience.load(scope, directory)
        self.mode = mode or design.o.retrieval
        self.auto = self.mode == "auto"
        if self.mode == "auto":
            self.mode = "hybrid+sonnet" if embeddings.api_key else "keywords"
        self.model = self.mode.split("+")[-1]
        self.rows = search_catalog.registered_records()
        self.ranker = hybrid.Ranker(self.rows)
        self.hits, self.texts, self.rewrites, self.decisions = {}, {}, {}, {}
        self.trace = design.path / "retrieval.json"
        self.log = (
            json.loads(self.trace.read_text())
            if self.trace.is_file()
            else {
                "mode": self.mode,
                "automatic": self.auto,
                "scope": scope,
                "records": len(self.rows),
                "stages": {},
            }
        )
        self.encoder = None
        if self.mode.startswith("hybrid"):
            if embeddings.api_key:
                self.encoder = embeddings.Encoder(
                    design.o.run, design.o.cap, embeddings.api_key, directory
                )
                self.log["embedding_model"] = provider.EMBED_MODEL
            else:
                self.log["embedding_fallback"] = "missing key"

    def _cap(self, allowance):
        o = self.design.o
        spent = provider.spend(o.run) / provider.USD
        # Keep headroom for drafting, validation and the final visual decision.
        cap = min(o.cap - 0.35, spent + allowance)
        if cap <= spent:
            raise provider.BudgetError("Construction reserve")
        return cap

    def _save(self):
        if self.encoder:
            self.log["embeddings"] = self.encoder.stats
        write_json(self.trace, self.log)

    def _vectors(self, queries, stage):
        if not self.encoder:
            return {}
        try:
            self.encoder.cap = self._cap(0.015)
            if self.ranker.matrix is None:
                indexed = self.encoder.encode([r.text for r in self.rows], catalog=True)
                self.ranker = hybrid.Ranker(self.rows, indexed)
            extra = {q: ". ".join(self.rewrites[q]) for q in queries if q in self.rewrites}
            vectors = self.encoder.encode([*queries, *extra.values()])
            stage["semantic"] = True
            return {
                q: hybrid.blend(vectors[q], vectors[extra[q]]) if q in extra else vectors[q]
                for q in queries
            }
        except UNAVAILABLE as exc:
            self.log["embedding_fallback"] = type(exc).__name__
            self.log["embeddings"] = self.encoder.stats
            self.encoder = None
            return {}

    def prepare(self, phase, review=None):
        """Refresh only the focused problems, including visible defects and requested repairs."""
        review = review or {}
        issues = {r["id"]: r for r in review.get("checks", [])}
        focus = set(review.get("focus", []))
        tasks = {
            f["id"]: f
            for f in self.design.target
            if f.get("source") not in ("set", "inference") and (not focus or f["id"] in focus)
        }
        if phase == "draft" and self.scope in ("car", "passenger", "coupe"):
            shape = next(
                (r["detail"] for r in tasks.values() if "silhouette" in r["section"].lower()), ""
            )
            tasks[0] = {"section": "Car body", "detail": self.subject + " " + shape}
        elif phase == "draft" and self.subject and self.scope:
            tasks[0] = {"section": self.subject, "detail": self.scope}
        changed = {}
        for i, feature in tasks.items():
            text = search_queries.describe(feature, issues.get(i))
            if text and self.texts.get(i) != text:
                self.texts[i] = text
                changed[i] = feature
        if not changed:
            return
        stage = self.log["stages"][phase] = {"queries": len(changed)}
        queries = list(dict.fromkeys(self.texts[k] for k in changed))
        # Measured review findings are already specific. Expanding them again
        # can pull retrieval toward the wrong repair. Manual modes always honor
        # the requested strategy for controlled comparisons.
        explicit = {
            self.texts[i]
            for i in changed
            if self.auto and issues.get(i, {}).get("observed") and issues[i].get("action")
        }
        missing = [q for q in queries if q not in self.rewrites and q not in explicit]
        if self.model in ("sonnet", "opus") and missing:
            try:
                for start in range(0, len(missing), 16):
                    self.rewrites.update(
                        search_queries.expand(
                            self.design.o.run,
                            f"search-expand-{phase}-{start}",
                            missing[start : start + 16],
                            self.model,
                            self._cap(0.055),
                        )
                    )
            except UNAVAILABLE as exc:
                stage["expansion_fallback"] = type(exc).__name__
        stage["expanded"] = sum(q in self.rewrites for q in queries)
        vectors = self._vectors(queries, stage)
        for i, feature in changed.items():
            q = self.texts[i]
            hits = self.ranker.query(
                feature, issues.get(i), vector=vectors.get(q), expansion=self.rewrites.get(q, ())
            )
            # Search each assembly and task independently without extra provider calls.
            # A broad ancestor is fallback evidence, not a stronger match than the leaf.
            parents = feature.get("parents", [])
            levels = [(name, 0.55 / depth) for depth, name in enumerate(reversed(parents), 1)]
            if feature.get("action"):
                levels.append((feature["action"], 0.85))
            for level, (label, weight) in enumerate(levels):
                local = self.ranker.query({"section": label, "detail": ""})
                for key, match in local.items():
                    if not key.startswith(("section:", "technique:", "catalog:")):
                        continue
                    score = round(match["score"] * weight, 5)
                    original = hits.get(key, {})
                    if not original.get("parts") and score > original.get("score", 0):
                        hits[key] = dict(match, score=score, level=level)
            if levels:
                stage.setdefault("hierarchy", {})[str(i)] = len(levels)
            self.hits[i] = hits
        self._save()

    def combined(self, ids):
        strongest = {}
        for i in ids:
            for key, hit in self.hits.get(i, {}).items():
                if key not in strongest or hit["score"] > strongest[key]["score"]:
                    strongest[key] = hit
        return strongest

    def pick(self, phase, options, methods):
        """An explicit zero suppresses the whole shortlist. Failures leave the draft designer in charge."""
        if self.mode == "keywords":
            return {}
        stage = self.log["stages"].setdefault(phase, {})
        problems = {
            r["target"]: (self.texts[r["target"]], tuple(m["id"] for m in r["ranked"]))
            for r in options
        }
        pending = [k for k, value in problems.items() if value not in self.decisions]
        try:
            for start in range(0, len(pending), 12):
                group = {i: problems[i] for i in pending[start : start + 12]}
                chosen = search_queries.choose(
                    self.design.o.run,
                    f"search-pick-{phase}-{start}",
                    group,
                    methods,
                    self._cap(0.085),
                )
                for i, pick in chosen.items():
                    self.decisions[problems[i]] = pick
        except UNAVAILABLE as exc:
            stage["selection_fallback"] = type(exc).__name__
        selected = {i: self.decisions[v] for i, v in problems.items() if v in self.decisions}
        if selected:
            stage["opus"] = selected
        self._save()
        return selected
