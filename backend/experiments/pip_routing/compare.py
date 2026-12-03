"""Compare Pip routes on local fixtures. Run with PYTHONPATH=. from backend.

Pass a JSON array of cases (name, prompt, script, source, max_parts) and a fresh
output directory. Script and LDraw paths are relative to the fixture file.
Each route gets one independent retry from the same source after a failed edit.
Example: python -m experiments.pip_routing.compare experiments/pip_routing/fixtures/cases.json /tmp/roof-runs
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path

from fable_agent.app import Options, start_build
from fable_agent.pip_routing import ROUTES, SOL


def run_case(case, route, fixtures, output):
    rows = []
    for attempt in (1, 2):
        folder = output / case["name"] / route / str(attempt)
        options = Options(model=SOL, method="lean-v2", max_parts=case["max_parts"], software_rendering=True,
                          verify_edit=True, pip_recovery=True, pip_routing=route, max_seconds=1800)
        result = start_build(case["prompt"], folder, options, script=(fixtures / case["script"]).read_text(),
                             edit_source=(fixtures / case["source"]).read_text())
        row = dict(case=case["name"], route=route, attempt=attempt, status=result.status, rounds=result.steps,
                   cost_usd=str(result.spent_usd), reason=result.reason)
        rows.append(row)
        (folder / "result.json").write_text(json.dumps(row, indent=2))
        print(json.dumps(row), flush=True)
        if result.status == "published":
            break
    return rows


def route_totals(rows):
    totals = {}
    for route in ROUTES:
        attempts = [row for row in rows if row["route"] == route]
        delivered = {row["case"] for row in attempts if row["status"] == "published"}
        cost = sum((Decimal(row["cost_usd"]) for row in attempts), Decimal(0))
        totals[route] = dict(attempts=len(attempts), verified_edits=len(delivered), total_usd=str(cost),
                             usd_per_verified_edit=str(cost / len(delivered)) if delivered else None)
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.fixtures.read_text())
    names = [case["name"] for case in cases]
    if not names or any(not name or name in {".", ".."} or Path(name).name != name for name in names):
        parser.error("Each case needs a single directory name.")
    if len(set(names)) != len(names):
        parser.error("Each case needs a unique name.")
    args.output.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(run_case, case, route, args.fixtures.parent, args.output)
                for case in cases for route in ROUTES]
        rows = [row for job in jobs for row in job.result()]
    summary = route_totals(rows)
    (args.output / "results.json").write_text(json.dumps({"attempts": rows, "summary": summary}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
