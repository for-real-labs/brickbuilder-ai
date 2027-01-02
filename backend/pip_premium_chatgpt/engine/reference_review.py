"""Review the initial retrieval once, before any drafting or source adaptation."""
import time
from types import SimpleNamespace
from uuid import uuid4

from . import hybrid, portfolio, study_edits
from .paths import write_json


def exchange(folder, offer):
    import json

    token = uuid4().hex
    answer = folder / f"answer-{token}.json"
    write_json(folder / "reference-request.json", dict(offer, review_id=token))
    while not answer.exists():
        time.sleep(0.4)
    return json.loads(answer.read_text())


def alternatives(design, seen, selected):
    """Requery the local index using the brief and features, excluding earlier results."""
    search = design.retrieval
    if not search:
        return {}
    catalog = portfolio.catalog()
    domain = design.feature_plan["domain"]
    subjects = [catalog[key]["feature"] for key in sorted(selected) if catalog[key]["kind"] == "model"]
    subject = " ".join([search.subject, design.o.prompt, *subjects])
    hits = {}
    for target in [{"id": 0, "section": subject}, *design.target]:
        i = target["id"]
        query = {"section": target["section"], "detail": target.get("detail", "")}
        scored = search.ranker.query(query)
        scored.update(search.hits.get(i, {}))
        hits[i] = scored
    if not domain:
        domain = portfolio.subject_domain(subject)
    plan = portfolio.select(
        domain, design.target, SimpleNamespace(subject=subject, hits=hits, ranker=search.ranker),
        excluded=seen, inferred=design.o.persistent and domain != "car",
    )
    # A related example may share the build family but use different subject words.
    if not plan.get("model"):
        related = [row for key, row in catalog.items() if row["kind"] == "model"
                   and domain in row["domains"] and key not in seen]
        if related:
            cues = hybrid.terms(subject)
            for key in selected:
                cues.update(hybrid.terms(catalog[key]["shape"]))

            def score(row):
                terms = hybrid.terms(row["feature"] + " " + row["shape"])
                return len(terms & cues), row["id"]
            best = max(related, key=score)
            plan["model"] = {"id": best["id"], "title": best["feature"]}
    return plan


def review(design):
    if not getattr(design.o, "review_references", False) or hasattr(design, "approved_references"):
        return
    plan = design.feature_plan
    studies = plan.get("studies", {})
    catalog = portfolio.catalog()
    source = study_edits.candidate(design)
    models, sections = {}, {}

    def collect(batch):
        if model := batch.get("model"):
            models.setdefault(model["id"], model)
        for row in batch.get("sections", []):
            sections.setdefault(row["id"], row)

    if source and "reviewed-" + source in catalog:
        key = "reviewed-" + source
        models[key] = {"id": key, "title": catalog[key]["feature"]}
    collect(studies)
    selected = list(models) + list(sections)
    exhausted = False
    while True:
        keys = list(models) + list(sections)
        response = exchange(design.path, {"ids": keys, "selected": selected, "exhausted": exhausted})
        allowed = set(response["selected"])
        if not allowed.issubset(keys):
            raise ValueError("Unknown reference")
        if response["action"] == "build":
            break
        if response["action"] != "more" or exhausted:
            raise ValueError("Unexpected review action")
        collect(alternatives(design, set(keys), allowed))
        selected = [key for key in keys if key in allowed]
        exhausted = len(models) + len(sections) == len(keys) or len(models) + len(sections) >= 24

    design.approved_references = allowed
    design.denied_references = set(keys) - allowed
    approved = [item for key, item in models.items() if key in allowed]
    chosen = {"sections": [item for key, item in sections.items() if key in allowed]}
    if approved:
        if not plan["domain"]:
            plan["domain"] = catalog[approved[0]["id"]]["domains"][0]
        chosen["model"] = approved[0]
        chosen["additional"] = approved[1:]
    plan["studies"] = chosen
    write_json(design.path / "feature-studies.json", plan)
