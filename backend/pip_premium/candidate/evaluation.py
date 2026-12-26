"""Private evaluator. Compare equivalent views and count incomplete attempts in the denominator."""

import csv
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from secrets import SystemRandom, token_hex

from ..generation import _library
from ..geometry import expand, poses, sections
from ..tools import Studio
from .benchmark import HOLDOUT, TRIALS, frozen_manifest
from .jobs import artifact_digests, charges
from .ledger import COMPUTE_RESERVE, DELIVERY_RESERVE, MODEL_LIMIT, Ledger
from .review import ANGLES, sheet

COMPETITORS = ("baseline", "archive")
AXES = ("aesthetics", "complexity", "parts", "buildability", "fidelity")
COLUMNS = ["pair", "better"] + [side + "_" + axis for side in ("left", "right") for axis in AXES]
JUDGES = range(1, 4)


def load_job(directory):
    path = directory / "result.json"
    if not path.exists() or not (directory / "charges.sqlite3").exists():
        return None
    result = json.loads(path.read_text())
    metering = charges(Ledger(directory / "charges.sqlite3"))
    if not metering["calls"] or any(result.get(k) != v for k, v in metering.items()):
        return None
    if result.get("approved"):
        if result.get("artifacts") != artifact_digests(directory):
            raise ValueError("Stored model, guide or inventory changed since verification.")
        source = (directory / "model.mpd").read_text()
        guide = (directory / "model.ldr").read_text()
        steps = sum(line.strip() == "0 STEP" for line in guide.splitlines())
        if steps != result.get("steps") or steps != result.get("verification", {}).get("steps"):
            raise ValueError("Incorrect guide step count.")
        if poses(expand(sections(source))) != poses(expand(sections(guide))):
            raise ValueError("Stored guide differs from the evaluated model.")
    return result


def verified(result):
    if not result or not result["approved"] or not result["replay"]:
        return False
    checks = result.get("verification", {})
    return (
        checks.get("components") == 1
        and checks.get("collisions") == 0
        and checks.get("steps", 0) > 0
        and not any(checks.get(field) for field in ("mount_warnings", "display_warning", "error"))
    )


def _render(studio, path, *, front=0):
    """Express every shot relative to the model front, keeping labels and lighting identical."""
    if type(front) not in (int, float) or not -360 <= front <= 360:
        raise ValueError("Use a finite front bearing between -360 and 360 degrees.")
    parts = list(studio.profiles.wheels.resolve(expand(sections(path.read_text()))))
    # Missing geometry must not give the other side an easy win.
    if any(p.name not in studio.lib.titles for p in parts):
        raise ValueError("Incomplete mesh library")
    views = [(f"{yaw}/{pitch}", parts, yaw + front, pitch) for yaw, pitch in ANGLES]
    return sheet(studio, [views[i : i + 2] for i in range(0, len(views), 2)], size=520)


def packets(root, sources):
    """Only run after the paired trial. Keep the key outside all reviewer folders."""
    from PIL import Image

    manifest = frozen_manifest(root)
    studio = Studio(_library(), {}, {})
    rng = SystemRandom()
    keys, unresolved = {}, []
    # The key lives outside generation and is not sent to any reviewer.
    bearings = sources.get("front_degrees", {})
    private = root / "evaluation"
    private.mkdir(mode=0o700)
    for trial in TRIALS:
        q = trial.split("-")[0]
        attempt = root / trial / "candidate"
        if not verified(load_job(attempt)):
            continue
        candidate = _render(studio, attempt / "model.mpd", front=bearings.get(f"{trial}/candidate", 0))
        for arm in COMPETITORS:
            if arm == "baseline" and not verified(load_job(root / trial / arm)):
                continue
            try:
                source = (
                    root / trial / arm / "model.mpd" if arm == "baseline" else Path(sources[q]).expanduser()
                )
                bearing = bearings.get(f"{trial}/baseline" if arm == "baseline" else q, 0)
                other = _render(studio, source, front=bearing)
            except (KeyError, ValueError, OSError) as exc:
                unresolved.append((trial, arm, str(exc)))
                continue
            left = bool(rng.getrandbits(1))
            images = [candidate, other] if left else [other, candidate]
            pair = token_hex(8)
            keys[pair] = [trial, arm, "left" if left else "right"]
            output = private / "blind"
            output.mkdir(exist_ok=True)
            canvas = Image.new("RGB", (candidate.width * 2 + 12, candidate.height), "white")
            canvas.paste(images[0], (0, 0))
            canvas.paste(images[1], (candidate.width + 12, 0))
            canvas.save(output / f"{pair}.png")
            (output / f"{pair}.txt").write_text(manifest["prompts"][q])
            if q == "Q11":
                (output / f"{pair}.jpg").write_bytes((root / "Q11.jpg").read_bytes())
    for judge in JUDGES:
        with (private / f"judge-{judge}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, COLUMNS)
            writer.writeheader()
            for pair in rng.sample(list(keys), len(keys)):
                writer.writerow({"pair": pair})
    (private / "key.json").write_text(json.dumps(keys, indent=2))
    (private / "incomparable.json").write_text(json.dumps(unresolved, indent=2))


def votes(directory):
    if not (directory / "key.json").exists():
        return {}
    keys = json.loads((directory / "key.json").read_text())
    by_pair = {pair: [] for pair in keys}
    for judge in JUDGES:
        with (directory / f"judge-{judge}.csv").open() as stream:
            seen = set()
            for row in csv.DictReader(stream):
                pair = row["pair"]
                if pair not in keys or pair in seen:
                    raise ValueError("Unexpected or duplicate review")
                seen.add(pair)
                if row["better"] not in ("left", "right", "tie"):
                    continue
                trial, arm, side = keys[pair]
                if any(row[k] not in ("1", "2", "3", "4", "5") for k in COLUMNS[2:]):
                    continue
                opposite = "right" if side == "left" else "left"
                delta = {axis: int(row[side + "_" + axis]) - int(row[opposite + "_" + axis]) for axis in AXES}
                by_pair[pair].append((row["better"] == side, delta))
    results = {}
    for pair, rows in by_pair.items():
        if len(rows) != 3:
            continue
        trial, arm, _ = keys[pair]
        delta = {k: sum(row[k] for _, row in rows) / 3 for k in AXES}
        results[trial, arm] = (sum(win for win, _ in rows) >= 2, delta)
    return results


def gate(jobs, judgments, costs, physical):
    """Count ties and absent judgments as non-wins. Missing cost evidence blocks qualification."""
    successes = 0
    baseline_losses = 0
    paid = Decimal(0)
    missing, issues = [], []
    wins, held, totals, pairs = Counter(), Counter(), Counter(), Counter()
    for trial in TRIALS:
        result = jobs.get((trial, "candidate"))
        baseline = jobs.get((trial, "baseline"))
        if not result or not baseline:
            missing.append(trial)
        if not result:
            continue
        if not result["settled"] or not baseline or not baseline["settled"]:
            issues.append(f"{trial} unsettled")
        usage = Decimal(result["model_usd"])
        paid += usage
        if trial not in costs:
            issues.append(f"{trial} unpriced infrastructure")
        else:
            compute, delivery = [Decimal(str(costs[trial][k])) for k in ("compute_usd", "delivery_usd")]
            if not all(x.is_finite() and x >= 0 for x in (compute, delivery, usage)):
                raise ValueError("Invalid measured cost.")
            paid += compute + delivery
            if (
                compute > COMPUTE_RESERVE
                or delivery > DELIVERY_RESERVE
                or usage > MODEL_LIMIT
                or compute + delivery + usage >= 2
            ):
                issues.append(f"{trial} over budget")
        if not verified(result):
            if result["approved"]:
                issues.append(f"{trial} unsafe delivery")
            continue
        successes += 1
        for arm in COMPETITORS:
            if arm == "baseline" and not verified(baseline):
                # The control lost an attempt. There was no anonymous pair to judge.
                if baseline and baseline["settled"] and not baseline["approved"]:
                    baseline_losses += 1
                continue
            decision = judgments.get((trial, arm))
            if decision is None:
                issues.append(f"{trial} missing {arm} comparison")
                continue
            win, delta = decision
            pairs[arm] += 1
            for k in AXES:
                totals[arm, k] += delta[k]
            wins[arm] += win
            if trial.split("-")[0] in HOLDOUT:
                held[arm] += win
    count = len(TRIALS)
    if successes < 33:
        issues.append("completion")
    priced = not missing and all(t in costs and jobs[t, "candidate"]["settled"] for t in TRIALS)
    if not priced or not successes or paid >= 2 * successes or paid > Decimal("1.60") * count:
        issues.append("economics")
    comparisons = {}
    for arm in COMPETITORS:
        if wins[arm] < 24 or held[arm] * 2 <= len(HOLDOUT) * 3 or any(totals[arm, k] <= 0 for k in AXES[:3]):
            issues.append(arm + " quality")
        comparisons[arm] = {
            "wins": wins[arm],
            "held_out": held[arm],
            "paired_scores": pairs[arm],
            "mean_difference": {k: totals[arm, k] / pairs[arm] if pairs[arm] else None for k in AXES},
        }
    if any(physical.get(k) is not True for k in ("car", "leg", "wing", "axle")):
        issues.append("independent physical builds")
    return {
        "qualified": not issues and not missing,
        "missing": missing,
        "issues": issues,
        "verified": successes,
        "unopposed_completions": baseline_losses,
        "planned": count,
        "completion": successes / count if not missing else None,
        "average_attempt_usd": str(paid / count) if priced else None,
        "effective_usd": str(paid / successes) if priced and successes else None,
        "comparisons": comparisons,
    }


def report(root):
    def read(name):
        file = root / name
        return json.loads(file.read_text()) if file.exists() else {}

    frozen_manifest(root)
    jobs = {(t, a): load_job(root / t / a) for t in TRIALS for a in ("baseline", "candidate")}
    return gate(jobs, votes(root / "evaluation"), read("costs.json"), read("physical.json"))
