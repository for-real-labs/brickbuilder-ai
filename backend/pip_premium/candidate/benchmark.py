"""Freeze customer inputs for paired trials. Only the offline evaluator sees reference exports."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from secrets import SystemRandom

from pip_agent.examples.premium_library import ARCHIVE
from pip_agent.ldraw import default_library_dir
from src.utils.supplier_catalog import catalog_path

from .. import agent
from .jobs import photo, run_job

SUBJECTS = tuple(f"Q{i:02}" for i in range(1, 13))
HOLDOUT = frozenset({"Q05", "Q06", "Q07", "Q08", "Q10", "Q11", "Q12"})
TRIALS = tuple(f"{q}-{i}" for q in SUBJECTS for i in range(1, 4))
ARMS = ("candidate", "baseline")
STRATEGIES = ("candidate", "sculpt")


def _tree(root, paths):
    """Portable content identity, independent of location and modification time."""
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _snapshot(manifest, image):
    package = Path(__file__).resolve().parents[1]
    library = default_library_dir()
    geometry = [p for group in ("parts", "p") for p in (library / group).rglob("*.dat")]
    if (library / "LDConfig.ldr").is_file():
        geometry.append(library / "LDConfig.ldr")
    schedule = {k: v for k, v in manifest.items() if k != "snapshot"}
    return {
        "model": agent.MODEL,
        "engine": _tree(package, package.rglob("*.py")),
        "supplier": hashlib.sha256(catalog_path().read_bytes()).hexdigest(),
        "studies": hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        "geometry": _tree(library, geometry),
        "schedule": hashlib.sha256(json.dumps(schedule, sort_keys=True).encode()).hexdigest(),
        "photo": hashlib.sha256(image).hexdigest(),
    }


def frozen_manifest(root):
    manifest = json.loads((root / "manifest.json").read_text())
    current = _snapshot(manifest, (root / "Q11.jpg").read_bytes())
    changed = [k for k, v in current.items() if manifest.get("snapshot", {}).get(k) != v]
    if changed:
        raise ValueError("Frozen trial inputs changed: " + ", ".join(changed))
    check_workflows(root, manifest)
    return manifest


def workflow(manifest, arm):
    strategy = manifest.get("strategy", "candidate")
    if arm not in ARMS or strategy not in STRATEGIES:
        raise ValueError("Unknown trial workflow")
    return strategy if arm == "candidate" else arm


def check_workflows(root, manifest):
    """Reject mixed cohorts even if the mismatched result is last in the schedule."""
    for trial in TRIALS:
        for arm in ARMS:
            expected = workflow(manifest, arm)
            job = root / trial / arm
            if job.exists():
                path = job / "result.json"
                if not path.exists() or json.loads(path.read_text()).get("arm") != expected:
                    raise ValueError(f"{trial} {arm} is incomplete or belongs to another workflow.")


def prepare(root, briefs, photograph, *, strategy="candidate"):
    if strategy not in STRATEGIES:
        raise ValueError("Unknown trial workflow")
    with briefs.open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    prompts = {row["id"]: row["prompt"] for row in rows if row["id"] in SUBJECTS}
    if (
        sum(r["id"] in SUBJECTS for r in rows) != len(SUBJECTS)
        or set(prompts) != set(SUBJECTS)
        or not all(p.strip() for p in prompts.values())
    ):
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
    manifest = {"prompts": prompts, "jobs": jobs, "holdout": sorted(HOLDOUT), "strategy": strategy}
    manifest["snapshot"] = _snapshot(manifest, image)
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))


def run(root, limit):
    from anthropic import Anthropic

    manifest = frozen_manifest(root)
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
                result = run_job(client, job, workflow(manifest, arm), manifest["prompts"][q], photos=photos)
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
    setup.add_argument("--strategy", choices=STRATEGIES, default="candidate")
    setup.add_argument("briefs", type=Path)
    setup.add_argument("photograph", type=Path)
    batch = commands.add_parser("run")
    batch.add_argument("--limit", type=int, default=1, help="Maximum additional paid jobs")
    blind = commands.add_parser("blind")
    blind.add_argument("sources", type=Path, help="Private JSON mapping of prompt IDs to local MPD paths")
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.root, args.briefs, args.photograph, strategy=args.strategy)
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
