"""Local, isolated job entry point. One job per process."""

import argparse
import json
import os
from pathlib import Path

from pip_premium_chatgpt.engine import provider
from pip_premium_chatgpt.engine.paths import RUNS, write_json

from .design import design, predictions
from .revision import extract, revise
from .vision import compare, study
from .workshop import Workshop


def generate(photos, cap, rounds, run="engineer"):
    if not 0 < cap <= 1.99 or not 0 <= rounds <= 20:
        raise ValueError("Use a budget through $1.99 and 0–20 revisions.")
    root = RUNS / run
    root.mkdir(parents=True, exist_ok=False)
    workshop = Workshop()
    data = {"agent": "pip-engineer", "budget": cap, "attempts": [], "accepted": None}
    try:
        brief = study(run, photos, min(0.09, cap))
        (root / "study.txt").write_text(brief)
        data["predicted_ids"] = predictions(brief)
        draft = design(run, photos, brief, min(0.65, cap * 0.72))
        (root / "draft.txt").write_text(draft)
        iterate(workshop, root, photos, run, cap, rounds, extract(draft), data)
    except (provider.BudgetError, provider.ProviderError) as exc:
        data["stopped"] = str(exc)
    finally:
        data["cost_usd"] = provider.spend(run) / provider.USD
        data["calls"] = [
            {
                "phase": row["phase"],
                "model": row["model"],
                "status": row["status"],
                "cost_usd": row["charged"] / provider.USD,
            }
            for row in provider.calls(run)
        ]
        write_json(root / "report.json", data)
    return data


def iterate(workshop, root, photos, run, cap, rounds, code, data):
    qualified = []
    previous = None
    for version in range(rounds + 1):
        folder = root / f"v{version}"
        review = workshop.review(code, folder)
        (folder / "feedback.txt").write_text(review.feedback)
        record = {
            "version": version,
            "parts": review.count,
            "steps": review.steps,
            "faults": review.faults,
            "cost_usd": provider.spend(run) / provider.USD,
        }
        if (folder / "parts.json").is_file():
            counts = json.loads((folder / "parts.json").read_text())["counts"]
            record["used_predictions"] = {
                pid: counts[pid]
                for pid in data.get("predicted_ids", [])
                if pid in counts
            }
        data["attempts"].append(record)
        print(record, flush=True)
        if review.guide:
            (folder / "model.ldr").write_text(review.guide)
            qualified.append(version)
            if len(qualified) == 1:
                data["accepted"] = version
                (root / "model.ldr").write_text(review.guide)
            else:
                break
        if version >= rounds or (qualified and version > qualified[0]):
            break
        if previous and review.faults > previous[0].faults:
            review, code, folder = previous
        else:
            previous = review, code, folder
        try:
            code = revise(
                run,
                photos,
                code,
                review.feedback,
                folder,
                cap - 0.045 if qualified else cap,
                version,
            )
        except ValueError as exc:
            data["stopped"] = str(exc)
            break

    if qualified:
        folders = [root / f"v{i}" for i in qualified]
        verdict = compare(run, photos, folders, cap)
        data["comparison"] = verdict
        lines = verdict.strip().splitlines()
        if len(lines) >= 2 and lines[0] in {str(n + 1) for n in range(len(folders))}:
            selection = int(lines[0]) - 1
            data["accepted"] = qualified[selection]
            data["near_replica"] = lines[1].strip() == "NEAR"
            (root / "model.ldr").write_bytes(
                (folders[selection] / "model.ldr").read_bytes()
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", nargs="+", type=Path)
    parser.add_argument("--budget", type=float, default=0.99)
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    if not os.getenv("PIP_STUDWORK_JOB") or not os.getenv("ANTHROPIC_API_KEY"):
        parser.error("Set PIP_STUDWORK_JOB to a fresh directory and ANTHROPIC_API_KEY.")
    provider.api_key = os.environ["ANTHROPIC_API_KEY"]
    data = generate(args.photos, args.budget, args.rounds)
    print(data)
    if data["accepted"] is None:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
