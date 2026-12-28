"""Look up existing Pip examples, sections and techniques locally without saving or model calls."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from pip_premium_chatgpt.engine import (
    features,
    hybrid,
    portfolio,
    references,
    search_catalog,
    techniques,
)


def compare(subject, queries=(), *, domain=None, digest=None):
    """Return evidence for comparison. Matching words alone do not establish mechanical fit."""
    if not subject.strip():
        raise ValueError("Describe the build first")
    domain = domain or features.subject(subject)
    studies = portfolio.catalog()
    methods = techniques.choices()
    excerpts = {row["id"]: row for row in references.index()}
    rows = {row.id: row for row in search_catalog.registered_records()}
    ranker = hybrid.Ranker(rows.values())

    # The engine's lexical matching omits years. Keep them for model identity
    # when comparing a known source, before considering related donors.
    def title(text):
        return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))

    named = {
        row.key
        for row in rows.values()
        if row.kind == "body" and title(row.feature) == title(subject)
    }

    def from_named_body(row):
        if row.kind == "body":
            return row.key in named
        if row.kind != "section":
            return False
        if row.key.startswith("study/"):
            parent = studies[row.key.removeprefix("study/")].get("parent")
            return f"study/{parent}" in named
        return row.key.partition("/")[0] in named

    mounts = {"study-" + domain, domain}
    if domain == "car":
        mounts.update(("coupe", "passenger"))
    if domain == "bird":
        mounts.update(("nature", "plumage"))

    def candidates(query, kinds):
        feature = {"section": query, "detail": ""}
        primary, detail = features.feature_terms(feature)
        hits = ranker.query(feature)
        results = []
        for key in sorted(
            hits, key=lambda k: (not from_named_body(rows[k]), -hits[k]["score"], k)
        ):
            row, hit = rows[key], hits[key]
            if row.kind not in kinds:
                continue
            info = {}
            anchors = hybrid.terms(row.feature)
            if row.kind == "technique":
                item = methods[row.key]
                if domain and not mounts.intersection(item["mounts"]):
                    continue
                info = {"mounts": item["mounts"], "requires": item.get("requires", {})}
            elif row.kind == "catalog":
                if domain and not features.relevant(
                    excerpts[row.key], domain, primary, detail, hit
                ):
                    continue
            elif row.key.startswith("study/"):
                item = studies[row.key.removeprefix("study/")]
                if domain and domain not in item["domains"]:
                    continue
                if row.kind == "body":
                    # Model aliases live in shape so the credited title stays intact.
                    anchors.update(hybrid.terms(item["shape"]))
                info = {
                    "source": item["source"],
                    "pieces": item.get("count", item.get("source_count")),
                    "visual_only": item.get("visual_only", False),
                }
            elif domain and domain != "car":
                continue  # The other replayable programs are car bodies and regions.
            if not hit.get("parts") and not anchors.intersection(hit["matches"]):
                continue
            results.append(
                {
                    "id": key,
                    "feature": row.feature,
                    "evidence": row.details[:320],
                    "matched": hit["matches"],
                    "parts": hit.get("parts", []),
                    "exact_model_name": from_named_body(row),
                    **info,
                }
            )
            if len(results) == 3:
                break
        return results

    return {
        "domain": domain or "all",
        "matching_reviewed_placements": [
            key
            for key, row in studies.items()
            if digest and row["kind"] == "model" and row.get("placement_sha256") == digest
        ],
        "examples": candidates(subject, {"body"}),
        "features": {
            q: {
                "sections": candidates(q, {"section", "catalog"}),
                "techniques": candidates(q, {"technique"}),
            }
            for q in queries or [subject]
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("subject")
    parser.add_argument("--feature", action="append", default=[])
    parser.add_argument("--domain", choices=sorted(features.DOMAINS))
    parser.add_argument(
        "--review", type=Path, help="Checked review.json for exact placement matching"
    )
    args = parser.parse_args()
    digest = None
    if args.review:
        review = json.loads(args.review.read_text())
        digest = review.get("placement_sha256")
        if not review.get("export_verified") or not re.fullmatch("[0-9a-f]{64}", digest or ""):
            parser.error("Expected a verified review with a placement digest")
    print(
        json.dumps(
            compare(args.subject, args.feature, domain=args.domain, digest=digest), indent=2
        )
    )


if __name__ == "__main__":
    main()
