"""Calibrate on validation sessions and score identical, untouched test crops."""
import argparse
import csv
import hashlib
import io
import json
import math
import statistics
import time
from pathlib import Path

import requests
from PIL import Image

from .model import atomic_save, load_bundle, predict


def read_manifest(path):
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    splits, source_splits, seen = {}, {}, set()
    for row in rows:
        split, session = row["split"], row["session"]
        if split not in ("validation", "test") or not session or not row["part_id"]:
            raise ValueError("Every crop needs a split, session and verified label")
        if splits.setdefault(session, split) != split:
            raise ValueError("A scan session crosses the validation/test boundary")
        for field in ("source", "sha256"):
            key = (field, row.get(field))
            if key[1] and source_splits.setdefault(key, split) != split:
                raise ValueError(f"Duplicate {field} across validation and test")
        row["path"] = (path.parent / row["path"]).resolve()
        if row["path"] in seen:
            raise ValueError("Duplicate crop path")
        seen.add(row["path"])
    if set(splits.values()) != {"validation", "test"}:
        raise ValueError("Both validation and held-out sessions are required")
    return rows


def timed_local(model, settings, rows):
    records = []
    # Warm the resident model before timing single-crop, end-to-end inference.
    predict(model, settings, rows[0]["path"], "mps")
    for row in rows:
        start = time.perf_counter()
        candidates = predict(model, settings, row["path"], "mps")
        records.append(dict(path=str(row["path"]), session=row["session"], truth=row["part_id"], candidates=candidates,
                            ms=1000 * (time.perf_counter() - start)))
    return records


def evaluate(records, parts, threshold):
    known = accepted = wrong = hit1 = hit5 = rejected_outside = total_hit1 = total_hit5 = 0
    parts = set(parts)
    sessions, sessions_for_review = set(), set()
    raw_confident_errors = high_score_wrong = 0
    for row in records:
        truth = row["truth"]
        ids = [p["part_id"] for p in row["candidates"]]
        first = ids[0] if ids else None
        in_catalog = truth in parts
        confident = bool(ids) and row["candidates"][0]["score"] >= threshold
        accept = first in parts and confident
        raw_confident_errors += confident and first != truth
        high_score_wrong += bool(ids) and row["candidates"][0]["score"] >= 0.8 and first != truth
        if "session" in row:
            sessions.add(row["session"])
            if not accept:
                sessions_for_review.add(row["session"])
        known += in_catalog
        hit1 += in_catalog and first == truth
        hit5 += in_catalog and truth in ids[:5]
        total_hit1 += first == truth
        total_hit5 += truth in ids[:5]
        accepted += accept
        wrong += accept and first != truth
        rejected_outside += not in_catalog and not accept
    n = len(records)
    latency = sorted(r["ms"] for r in records)
    return dict(crops=n, in_catalog=known, outside_catalog=n-known,
                known_top1=hit1 / known if known else None, known_top5=hit5 / known if known else None,
                all_top1=total_hit1 / n, all_top5=total_hit5 / n,
                accepted=accepted, confidently_wrong=wrong, confidently_wrong_rate=wrong/n,
                raw_confident_errors=raw_confident_errors, raw_confident_error_rate=raw_confident_errors/n,
                raw_wrong_at_0_8=high_score_wrong,
                sessions=len(sessions), sessions_for_review=len(sessions_for_review),
                error_among_accepted=wrong/accepted if accepted else None,
                review=n-accepted, review_rate=(n-accepted)/n,
                outside_rejected=rejected_outside,
                median_ms=statistics.median(latency), p95_ms=latency[math.ceil(0.95*n)-1])


def calibrate(records, parts):
    # Balance correct known-ID acceptance with rejection of catalog outsiders.
    known = sum(r["truth"] in parts for r in records)
    if not 0 < known < len(records):
        raise ValueError("Calibration needs both known and out-of-catalog validation crops")
    thresholds = {0.0, math.nextafter(1.0, 2.0)}
    thresholds.update(r["candidates"][0]["score"] for r in records if r["candidates"])
    def quality(t):
        stats = evaluate(records, parts, t)
        correct = stats["accepted"] - stats["confidently_wrong"]
        return ((correct/known + stats["outside_rejected"]/stats["outside_catalog"])/2,
                -stats["confidently_wrong"], correct, t)
    return max(thresholds, key=quality)


def brickognize(rows, cache):
    records = []
    cache.mkdir(parents=True, exist_ok=True)
    with requests.Session() as client:
        for row in rows:
            start = time.perf_counter()
            data = row["path"].read_bytes()
            dest = cache / (hashlib.sha256(data).hexdigest() + ".json")
            if dest.exists():
                result = json.loads(dest.read_text())
            else:
                with Image.open(io.BytesIO(data)) as image:
                    content_type = Image.MIME[image.format]
                for attempt in range(4):
                    response = client.post("https://api.brickognize.com/predict/parts/",
                                           files={"query_image": (row["path"].name, data, content_type)}, timeout=45)
                    if response.status_code not in (429, 503) or attempt == 3:
                        break
                    delay = response.headers.get("Retry-After", "")
                    time.sleep(min(60, int(delay)) if delay.isdigit() else 2**attempt)
                response.raise_for_status()
                items = response.json()["items"]
                best = {}
                for item in items:
                    if item.get("type") == "part" and item.get("id") and 0 <= item["score"] <= 1:
                        key = str(item["id"])
                        best[key] = max(best.get(key, 0), item["score"])
                candidates = [dict(part_id=k, score=best[k]) for k in
                              sorted(best, key=best.get, reverse=True)[:5]]
                result = dict(candidates=candidates, ms=1000*(time.perf_counter()-start))
                temp = dest.with_suffix(".tmp")
                temp.write_text(json.dumps(result))
                temp.replace(dest)
            records.append(dict(path=str(row["path"]), session=row["session"], truth=row["part_id"], **result))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("checkpoints", nargs="+", type=Path)
    parser.add_argument("--brickognize", action="store_true")
    parser.add_argument("--test", action="store_true", help="Score the final frozen settings")
    args = parser.parse_args()
    rows = read_manifest(args.manifest)
    validation = [r for r in rows if r["split"] == "validation"]
    test = [r for r in rows if r["split"] == "test"]
    args.output.mkdir(parents=True, exist_ok=True)
    catalog = None
    results = {}
    def report(name, val, threshold, final=None):
        results[name] = dict(threshold=threshold, validation=evaluate(val, catalog, threshold))
        if final is not None:
            results[name]["test"] = evaluate(final, catalog, threshold)
        for split, records in [("validation", val), ("test", final)]:
            if records is not None:
                (args.output / f"{name}-{split}.json").write_text(json.dumps(records))
    for path in args.checkpoints:
        model, bundle = load_bundle(path)
        if catalog is not None and model.parts != catalog:
            raise ValueError("Compare checkpoints from the same catalog")
        catalog = model.parts
        val = timed_local(model, bundle["preprocessing"], validation)
        threshold = calibrate(val, catalog)
        bundle["threshold"] = threshold
        atomic_save(bundle, args.output / f"{path.stem}-calibrated.pt")
        report(path.stem, val, threshold, timed_local(model, bundle["preprocessing"], test) if args.test else None)
    if args.brickognize:
        cache = args.manifest.parent / "brickognize-responses"
        val = brickognize(validation, cache)
        report("brickognize", val, calibrate(val, catalog), brickognize(test, cache) if args.test else None)
    (args.output / "metrics.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
