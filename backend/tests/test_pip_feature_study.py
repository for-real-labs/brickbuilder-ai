"""The evaluator never shortens its denominators or treats absent receipts as a free run."""

import csv
from decimal import Decimal

import pytest

from pip_premium.job_cost import JobCost
from scripts import pip_feature_study as study


def test_search_prompt_does_not_include_labels_notes_or_private_output(tmp_path):
    study.write(
        tmp_path / "briefs.csv", [{"id": "T1", "prompt": "clock", "review_focus": "secret", "compare_to": "target"}]
    )
    study.write(
        tmp_path / "feature-queries.csv",
        [{"brief": "T1", "feature_query": "raised rim", "what_counts_as_useful": "secret"}],
    )
    assert list(study.search_inputs(tmp_path)) == [("T1", "raised rim", "clock")]


def test_retrieval_requires_two_distinct_useful_sections_and_all_ranks():
    rows = [
        {
            "brief": "A",
            "rank": str(i),
            "archive_key": "s",
            "section": "part",
            "relevant_geometry": "yes",
            "mount_understood": "yes",
            "scale_plausible": "yes",
            "useful": "yes" if i <= 2 else "no",
        }
        for i in range(1, 6)
    ]
    assert study.retrieval_score(rows)["passed"] == []
    rows[1]["section"] = "part 2"
    assert study.retrieval_score(rows)["passed"] == ["A"]
    rows[1]["mount_understood"] = "no"
    with pytest.raises(ValueError):
        study.retrieval_score(rows)


def test_cost_per_delivery_includes_all_retries_and_other_jobs(tmp_path):
    path = tmp_path / "cost"

    def attempt(job):
        cost = JobCost(path, job, Decimal(".00001"), Decimal(".05"))
        cost.record("design", {"usage": {"input_tokens": 1000, "output_tokens": 1000}})
        return cost

    attempt("a").finish(False)
    attempt("b").finish(False)
    attempt("a").finish(True)
    report = study.ledger(path)
    assert report["attempts"] == 3 and report["jobs"] == 2
    assert report["model_by_stage"]["design"] == Decimal(".072")
    assert report["per_delivery_usd"] >= Decimal(".122")
    attempt("c").finish(False, interrupted=True)
    assert study.ledger(path)["per_delivery_usd"] is None


def test_blind_40_30_30_three_reviewers_and_disagreement():
    a = {"A_finish": "4", "A_complexity": "3", "A_parts": "2", "B_finish": "3", "B_complexity": "3", "B_parts": "3"}
    b = {**a, "A_parts": "1"}
    assert study.compare([a, a, b], "B")[0] == "tie"
    assert study.compare([a, b, b], "B")[::2] == ("win", True)
    with pytest.raises(ValueError):
        study.compare([a, a], "A")
    with pytest.raises(ValueError):
        study.compare([a, b, {**b, "A_finish": "6"}], "A")


def test_full_denominator_pending_and_failed_approvals(tmp_path):
    kit = tmp_path / "kit"
    kit.mkdir()
    out = tmp_path / "log"
    study.write(kit / "briefs.csv", [{"id": "A", "compare_to": "historical"}])
    jobs = [
        dict(
            brief_id="A",
            variant=v,
            replicate=str(r),
            status="",
            parts="10",
            lots="3",
            shapes="3",
            verified_joins="10",
            collisions="0",
            blocked_steps="0",
            **dict.fromkeys(study.CHECKS, "yes"),
            **dict.fromkeys(study.COSTS, "0.01"),
        )
        for v in ("candidate", "PR642")
        for r in (1, 2, 3)
    ]
    study.write(kit / "jobs.csv", jobs)
    study.blind(kit, out)
    report = study.score(kit, out)
    assert report["candidate"]["per_delivery_usd"] is None
    assert report["PR642_comparison"]["outcomes"] == {"pending": 3}
    for row in jobs:
        row["status"] = "delivered"
    jobs[0]["status"] = "failed"
    jobs[1]["viewer_pdf_ok"] = "no"
    jobs[2]["model_usd"] = "1.51"
    jobs[3]["status"] = "failed"
    with (out / "jobs.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=jobs[0].keys())
        writer.writeheader()
        writer.writerows(jobs)
    report = study.score(kit, out)
    assert report["candidate"]["verified"] == 1
    assert report["candidate"]["invalid"] == report["candidate"]["over_budget"] == 1
    assert report["candidate"]["per_delivery_usd"] == Decimal("1.65")
    assert report["PR642_comparison"]["outcomes"] == {"double_failure": 1, "loss": 1, "unrated": 1}
    assert report["historical_comparison"]["outcomes"] == {"loss": 2, "unrated": 1}


def test_bootstrap_keeps_correlated_replicates_together_and_hides_incomplete_intervals():
    from collections import Counter

    paired = {"first": Counter(win=3), "second": Counter(loss=3)}
    assert study.clustered_interval(paired) == [0, 1]
    paired["third"] = Counter(unrated=3)
    assert study.clustered_interval(paired) is None
