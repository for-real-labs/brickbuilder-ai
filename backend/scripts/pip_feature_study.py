"""Local-only experiment runner. No provider credentials or customer-model search path."""

import argparse
import csv
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from random import Random, SystemRandom
from statistics import mean
from time import monotonic

AXES = {"finish": 4, "complexity": 3, "parts": 3}
COSTS = ("model_usd", "compute_usd", "render_usd", "guide_usd", "other_usd")
CHECKS = ("max_count_ok", "exact_inventory_ok", "guide_bom_pose_match", "viewer_pdf_ok", "visual_approval")
RIVALS = ("PR642", "historical")


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path, items):
    with path.open("x", newline="") as stream:
        out = csv.DictWriter(stream, fieldnames=items[0].keys())
        out.writeheader()
        out.writerows(items)


def lookup(records, *keys):
    result = {}
    for row in records:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise ValueError(f"Duplicate record {key}")
        result[key] = row
    return result


def search_inputs(kit):
    # Never use the acceptance column, comparison output, or reviewer's notes.
    prompts = {r["id"]: r["prompt"] for r in rows(kit / "briefs.csv")}
    for r in rows(kit / "feature-queries.csv"):
        code = r["brief"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", code):
            raise ValueError("Invalid brief code")
        yield code, r["feature_query"], prompts[code]


def retrieve(kit, out):
    from PIL import Image, ImageDraw, ImageFont

    from pip_agent.examples.premium_library import SetShelf
    from pip_premium import evidence, refinement
    from pip_premium.feature_search import Query, Search
    from pip_premium.generation import _library
    from pip_premium.render import render
    from pip_premium.tools import Studio

    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    studio = Studio(_library(), {}, {}, SetShelf(None))
    refinement.prepare(studio, {})
    search = Search(studio)
    print(f"{len(search.index.rows)} sections across {len(studio.shelf.paths)} sets")
    review = []
    for code, feature, prompt in search_inputs(kit):
        start = monotonic()
        query = Query(feature, prompt)
        hits = search.find(query)
        elapsed = monotonic() - start
        board = Image.new("RGB", (1350, 475), "#f3f4f7")
        pen = ImageDraw.Draw(board)
        data = []
        for i in range(5):
            hit = hits[i] if i < len(hits) else None
            review.append(
                {
                    "brief": code,
                    "rank": i + 1,
                    "archive_key": hit.key if hit else "",
                    "section": hit.section if hit else "",
                    "relevant_geometry": "",
                    "mount_understood": "",
                    "scale_plausible": "",
                    "useful": "",
                    "reason": "",
                }
            )
            if not hit:
                continue
            sample = evidence.excerpt(studio, hit, query, search.stock, search.parent_joints(hit))
            data.append(
                {
                    **hit.summary(),
                    "interface": sample,
                    "file": studio.shelf.paths[hit.key]["file"],
                    "credits": [
                        s
                        for s in studio.shelf.read(hit.key).splitlines()
                        if s.startswith(("0 Author:", "0 !LICENSE "))
                    ],
                }
            )
            font = ImageFont.load_default(size=12)
            pen.text((i * 270 + 6, 5), f"{i + 1}. {hit.section[:32]}", fill="#123145", font=font)
            pen.text(
                (i * 270 + 6, 25),
                f"{len(hit.parts)} pcs   /   {data[-1]['joined_pairs']} joint pairs",
                fill="#426779",
                font=font,
            )
            for j, (yaw, pitch) in enumerate(((32, 23), (218, -25))):
                img = render(studio.lib, hit.parts, yaw=yaw, pitch=pitch, width=365, showcase=True, glazing=True)
                img.thumbnail((267, 208))
                board.paste(img, (270 * i + (270 - img.width) // 2, 51 + j * 210 + (210 - img.height) // 2))
        board.save(out / (code + ".jpg"), quality=94)
        (out / (code + ".json")).write_text(
            json.dumps(
                {
                    "feature": feature,
                    "search_seconds": elapsed,
                    "omissions": dict(search.rejected),
                    "results": data,
                },
                indent=2,
            )
        )
        print(code, feature, round(elapsed, 3), len(hits), flush=True)
    write(out / "search-review.csv", review)


def retrieval_score(review):
    records = lookup(review, "brief", "rank")
    passed = []
    incomplete = []
    for code in sorted({key[0] for key in records}):
        useful = set()
        for rank in range(1, 6):
            row = records[code, str(rank)]
            if row["useful"] not in {"yes", "no"}:
                incomplete.append(code)
            elif row["useful"] == "yes":
                if (
                    not row["section"]
                    or not row["archive_key"]
                    or not all(
                        row[field] == "yes"
                        for field in ("relevant_geometry", "mount_understood", "scale_plausible")
                    )
                ):
                    raise ValueError("A useful hit must meet all three conditions")
                useful.add((row["archive_key"], row["section"]))
        if len(useful) >= 2 and code not in incomplete:
            passed.append(code)
    return {"passed": passed, "pending": sorted(set(incomplete)), "queries": len(records) // 5}


def money(value):
    n = Decimal(value)
    if not n.is_finite() or n < 0:
        raise ValueError("Charges must be finite and nonnegative")
    return n


def ledger(path):
    """Account for failed attempts and flag gaps, even when nobody was served."""
    from pip_premium.agent import price

    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        jobs = list(db.execute("SELECT id,state,ai,other FROM jobs"))
        stages = Counter()
        attempts = 0
        for stage, event in db.execute("SELECT stage,data FROM events"):
            data = json.loads(event)
            attempts += int(stage == "start")
            if "usage" in data:
                stages[stage] += price(data["usage"])
    states = Counter(state for _, state, _, _ in jobs)
    known = sum((money(ai) + money(other) for _, _, ai, other in jobs), Decimal(0))
    pending = len(jobs) - states["failed"] - states["delivered"]
    return {
        "attempts": attempts,
        "jobs": len(jobs),
        "states": dict(states),
        "model_by_stage": dict(stages),
        "known_usd": known,
        "unreconciled": pending,
        "per_delivery_usd": known / states["delivered"] if states["delivered"] and not pending else None,
    }


def verified(row):
    return (
        row["status"] == "delivered"
        and all(row[k] == "yes" for k in CHECKS)
        and all(row[k] == "0" for k in ("collisions", "blocked_steps"))
        and all(int(row[k]) > 0 for k in ("parts", "lots", "shapes", "verified_joins"))
    )


def side_scores(row, side):
    result = [int(row[f"{side}_{axis}"]) for axis in AXES]
    if any(x < 1 or x > 5 for x in result):
        raise ValueError("Ratings must be on the 1–5 scale")
    return result


def compare(judges, side):
    if len(judges) != 3 or side not in ("A", "B"):
        raise ValueError("Provide three judges and a hidden A/B assignment")
    deltas = []
    for row in judges:
        a, b = side_scores(row, "A"), side_scores(row, "B")
        deltas.append([x - y if side == "A" else y - x for x, y in zip(a, b)])
    weights = [sum(x * w for x, w in zip(delta, AXES.values())) for delta in deltas]
    result = "tie" if sum(weights) == 0 else "win" if sum(weights) > 0 else "loss"
    return result, list(map(mean, zip(*deltas))), min(weights) < 0 < max(weights)


def pairings(briefs):
    for brief in briefs:
        for rep in ("1", "2", "3"):
            for rival in RIVALS if brief["compare_to"] else RIVALS[:1]:
                yield brief["id"], rep, rival


def blind(kit, out):
    rng = SystemRandom()
    pairs = list(pairings(rows(kit / "briefs.csv")))
    rng.shuffle(pairs)
    key = []
    ratings = []
    for code, (brief, rep, rival) in enumerate(pairs, 1):
        key.append(
            {"brief_id": brief, "replicate": rep, "rival": rival, "pair_code": code, "side": rng.choice("AB")}
        )
        for reviewer in range(1, 4):
            ratings.append(
                dict(
                    brief_id=brief,
                    replicate=rep,
                    reviewer=reviewer,
                    pair_code=code,
                    **{f"{side}_{axis}": "" for side in "AB" for axis in AXES},
                    notes="",
                )
            )
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    write(out / "private-key.csv", key)
    write(out / "ratings.csv", ratings)
    write(out / "jobs.csv", rows(kit / "jobs.csv"))


def clustered_interval(outcomes):
    """Resample subjects as units. Replicates against a fixed saved build stay together."""
    if len(outcomes) < 2 or any(group["unrated"] or group["pending"] for group in outcomes.values()):
        return None
    rates = [group["win"] / sum(group.values()) for group in outcomes.values()]
    rng = Random(0)
    estimates = sorted(sum(rng.choices(rates, k=len(rates))) / len(rates) for _ in range(4000))
    return [estimates[100], estimates[-101]]


def score(kit, out):
    briefs = rows(kit / "briefs.csv")
    jobs = lookup(rows(out / "jobs.csv"), "brief_id", "replicate", "variant")
    key = lookup(rows(out / "private-key.csv"), "brief_id", "replicate", "rival")
    ratings = lookup(rows(out / "ratings.csv"), "brief_id", "replicate", "pair_code", "reviewer")
    planned = set(pairings(briefs))
    expected = {(code, rep, arm) for code, rep, _ in planned for arm in ("PR642", "candidate")}
    if set(jobs) != expected or set(key) != planned or len(ratings) != len(planned) * 3:
        raise ValueError("Incomplete or extra experiment records")
    modes = {
        r["id"]: "photo"
        if r.get("attachment")
        else "sparse"
        if len(r.get("prompt", "").split()) <= 6
        else "detailed"
        for r in briefs
    }
    report = {}
    for arm in ("PR642", "candidate"):
        selected = [r for (_, _, variant), r in jobs.items() if variant == arm]
        finished = [r for r in selected if r["status"] in {"failed", "delivered"}]
        priced = [r for r in finished if all(r[c] for c in COSTS)]
        known_costs = {c: sum((money(r[c]) for r in selected if r[c]), Decimal(0)) for c in COSTS}
        totals = [sum(money(r[c]) for c in COSTS) for r in priced]
        delivered = sum(verified(r) for r in finished)
        report[arm] = {
            "planned": len(selected),
            "pending": len(selected) - len(finished),
            "verified": delivered,
            "invalid": sum(r["status"] == "delivered" for r in finished) - delivered,
            "unpriced": len(finished) - len(priced),
            "known_usd": sum(known_costs.values()),
            "buckets": known_costs,
            "over_budget": sum(
                t > Decimal("1.89") or money(r["model_usd"]) > Decimal("1.50") for t, r in zip(totals, priced)
            ),
            "per_delivery_usd": sum(totals) / delivered if delivered and len(priced) == len(selected) else None,
        }
    for rival in RIVALS:
        outcomes = defaultdict(Counter)
        axes = defaultdict(list)
        groups = defaultdict(Counter)
        disagreement = 0
        for code, rep, other in sorted(planned):
            if other != rival:
                continue
            candidate = jobs[code, rep, "candidate"]
            baseline = jobs[code, rep, "PR642"] if rival == "PR642" else None
            pair = key[code, rep, rival]
            judges = [ratings[code, rep, pair["pair_code"], n] for n in ("1", "2", "3")]
            if any(r is not None and r["status"] not in {"delivered", "failed"} for r in [candidate, baseline]):
                result = "pending"
            elif not verified(candidate):
                result = "double_failure" if baseline and not verified(baseline) else "loss"
            elif baseline and not verified(baseline):
                result = "win"
            elif not all(r[f"{s}_{a}"] for r in judges for s in "AB" for a in AXES):
                result = "unrated"
            else:
                result, deltas, split = compare(judges, pair["side"])
                disagreement += int(split)
                for axis, delta in zip(AXES, deltas):
                    axes[axis].append(delta)
            outcomes[code][result] += 1
            groups[modes[code]][result] += 1
        total = sum(outcomes.values(), Counter())
        report[rival + "_comparison"] = {
            "planned": sum(total.values()),
            "outcomes": dict(total),
            "by_subject": dict(outcomes),
            "disagreement": disagreement,
            "by_input": dict(groups),
            "subject_bootstrap_95": clustered_interval(outcomes),
            "paired_mean_deltas": {a: mean(ds) for a, ds in axes.items()},
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["retrieve", "review", "blind", "score", "ledger"])
    parser.add_argument("path", type=Path, help="Private results folder, or jobs.sqlite3 for ledger")
    parser.add_argument("--kit", type=Path)
    args = parser.parse_args()
    if args.action == "ledger":
        report = ledger(args.path)
    elif args.action == "review":
        report = retrieval_score(rows(args.path / "search-review.csv"))
    else:
        if not args.kit:
            parser.error("Provide the private evaluation kit with --kit")
        report = {"retrieve": retrieve, "blind": blind, "score": score}[args.action](args.kit, args.path)
    if report is not None:
        print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
