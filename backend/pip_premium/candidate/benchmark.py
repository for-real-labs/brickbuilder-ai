"""Freeze customer inputs for paired trials. Only the offline evaluator sees reference exports."""

import argparse
import csv
import json
from pathlib import Path
from secrets import SystemRandom

from .jobs import photo, run_job

SUBJECTS = tuple(f"Q{i:02}" for i in range(1, 13))
HOLDOUT = frozenset({"Q05", "Q06", "Q07", "Q08", "Q10", "Q11", "Q12"})
TRIALS = tuple(f"{q}-{i}" for q in SUBJECTS for i in range(1, 4))
ARMS = ("candidate", "baseline")


def prepare(root, briefs, photograph):
    with briefs.open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    prompts = {row["id"]: row["prompt"] for row in rows if row["id"] in SUBJECTS}
    if set(prompts) != set(SUBJECTS) or not all(p.strip() for p in prompts.values()):
        raise ValueError("Expected exactly Q01 through Q12 with prompts.")
    if [r["id"] for r in rows if r["id"] in SUBJECTS and r["attachment"]] != ["Q11"]:
        raise ValueError("Check input photograph mapping before freezing the trials.")
    image = photo(photograph)
    root.mkdir(mode=0o700, parents=True)
    (root / "Q11.jpg").write_bytes(image)
    # Do not copy comparison links, target MPDs, review notes, or example queries.
    order = list(TRIALS)
    rng = SystemRandom()
    rng.shuffle(order)
    jobs = [(trial, arm) for trial in order for arm in rng.sample(ARMS, 2)]
    (root / "manifest.json").write_text(
        json.dumps({"prompts": prompts, "jobs": jobs, "holdout": sorted(HOLDOUT)}, indent=2)
    )


def run(root, limit):
    from anthropic import Anthropic

    manifest = json.loads((root / "manifest.json").read_text())
    if sorted(map(tuple, manifest["jobs"])) != sorted((key, arm) for key in TRIALS for arm in ARMS):
        raise ValueError("Invalid paired schedule")
    with Anthropic(max_retries=0, timeout=1200, base_url="https://api.anthropic.com") as client:
        losses = 0
        for trial, arm in manifest["jobs"]:
            job = root / trial / arm
            if job.exists():
                result = json.loads((job / "result.json").read_text())
            else:
                if limit <= 0:
                    break
                q = trial.split("-")[0]
                photos = [(root / "Q11.jpg").read_bytes()] if q == "Q11" else []
                result = run_job(client, job, arm, manifest["prompts"][q], photos=photos)
                limit -= 1
            if not result["settled"]:
                raise ValueError("Reconcile uncertain charges before another trial.")
            if arm == "candidate" and not result["approved"]:
                losses += 1
            if losses > 3:
                raise ValueError("Four failed trials rule out 33/36. Stop paid work and investigate.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    setup = commands.add_parser("prepare")
    setup.add_argument("briefs", type=Path)
    setup.add_argument("photograph", type=Path)
    batch = commands.add_parser("run")
    batch.add_argument("--limit", type=int, default=1, help="Maximum additional paid jobs")
    blind = commands.add_parser("blind")
    blind.add_argument("sources", type=Path, help="Private JSON mapping of prompt IDs to local MPD paths")
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.root, args.briefs, args.photograph)
    elif args.action == "run":
        run(args.root, args.limit)
    else:
        from .evaluation import packets, report

        if args.action == "blind":
            packets(args.root, json.loads(args.sources.read_text()))
        else:
            print(json.dumps(report(args.root), indent=2))


if __name__ == "__main__":
    main()
