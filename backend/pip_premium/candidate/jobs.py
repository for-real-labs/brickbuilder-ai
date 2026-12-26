"""Private, isolated evaluation jobs. Nothing is uploaded or made available to customers."""

import csv
import hashlib
import json
import resource
from collections import Counter
from decimal import Decimal
from io import BytesIO
from time import monotonic, process_time

from PIL import Image, ImageOps

from .. import generation, refinement, subassemblies
from ..geometry import expand, poses, sections
from ..render import render
from . import pipeline
from .ledger import SCALE, Ledger, Meter


def photo(path):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((1536, 1536))
        stream = BytesIO()
        image.save(stream, "JPEG", quality=95)
        return stream.getvalue()


def metrics(source, catalog):
    groups = sections(source)
    parts = expand(groups)
    lots = Counter((p.name[:-4], p.color) for p in parts)
    visits = Counter()

    def walk(key):
        visits[key] += 1
        return 1 + max((walk(p.name) for p in groups[key] if p.name in groups), default=0)

    depth = walk(next(iter(groups))) - 1
    authored = sum(p.name not in groups for key in visits for p in groups[key])
    return {
        "pieces": len(parts),
        "part_ids": len({p.name for p in parts}),
        "lots": len(lots),
        "sections": len(visits),
        "depth": depth,
        "reused_instances": sum(visits.values()) - len(visits),
        "repeated_pieces": len(parts) - authored,
        "supplier_matches": sum(q for lot, q in lots.items() if lot in catalog.parts),
    }


def charges(ledger):
    calls = ledger.summary()
    buckets = Counter()
    for call in calls:
        buckets[call["bucket"]] += call["cost"] if call["cost"] is not None else call["reserved"]
    return {
        "calls": len(calls),
        "truncated": sum(c["status"] == "max_tokens" for c in calls),
        "failed_calls": sum(c["status"] not in ("end_turn", "tool_use", "max_tokens") for c in calls),
        "settled": all(c["cost"] is not None and c["cost"] <= c["reserved"] for c in calls),
        "model_usd": str(ledger.spent()),
        "by_stage_usd": {k: str(Decimal(v) / SCALE) for k, v in buckets.items()},
    }


def artifact_digests(root):
    return {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ("model.mpd", "model.ldr", "parts.csv")
    }


def _save_result(root, studio):
    source = studio.published[0]
    parts = expand(sections(source))
    if not studio.instructions or poses(expand(sections(studio.instructions))) != poses(parts):
        raise ValueError("Export guide does not reproduce the approved build.")
    report = studio._review(source)
    if not report.instructions:
        raise ValueError("Final check failed")
    with (root / "parts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["part_id", "color_id", "quantity"])
        for lot, quantity in sorted(Counter((p.name[:-4], p.color) for p in parts).items()):
            writer.writerow([*lot, quantity])
    render(studio.lib, parts, width=1200, showcase=True, glazing=True).save(root / "preview.png")
    steps = sum(line.strip() == "0 STEP" for line in studio.instructions.splitlines())
    checks = dict(report.report)
    checks["alternate_order_steps"] = checks["steps"]
    checks["steps"] = steps
    return {
        "approved": True,
        "replay": True,
        "steps": steps,
        "verification": checks,
        "artifacts": artifact_digests(root),
    }


def run_job(client, root, arm, prompt, *, photos=(), inventory=None, max_parts=None, larger_parts=False):
    if (
        arm not in ("candidate", "baseline", "sculpt")
        or not prompt.strip()
        or (max_parts is not None and max_parts < 1)
    ):
        raise ValueError("Choose a workflow, a prompt and a positive piece limit.")
    # A process restart cannot treat an attempted job as a new, empty budget.
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    ledger = Ledger(root / "charges.sqlite3")
    started, cpu = monotonic(), process_time()
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = {"arm": arm, "approved": False, "replay": False}
    try:
        studio, brief, catalog = generation.prepare_studio(prompt, photos, inventory, max_parts, None)
        options = {"inventory": catalog, "larger_parts": larger_parts}
        if arm in ("candidate", "sculpt"):
            pipeline.run(client, studio, brief, root, sculpt=arm == "sculpt", **options)
        else:
            session = Meter(client, root, baseline=True)
            subassemblies.run(client, studio, brief, root, session=session, **options)
        if studio.published:
            result.update(_save_result(root, studio))
        elif studio.ws.files.get("model.mpd") and not (root / "draft.mpd").exists():
            (root / "draft.mpd").write_text(studio.ws.read("model.mpd"))
        if source := studio.ws.files.get("model.mpd"):
            path = refinement.catalog_path()
            result.update(metrics(source, refinement._catalog(path, path.stat().st_mtime_ns)))
    finally:
        used = resource.getrusage(resource.RUSAGE_CHILDREN)
        child_cpu = used.ru_utime + used.ru_stime - children.ru_utime - children.ru_stime
        result.update(
            **charges(ledger),
            seconds=round(monotonic() - started, 3),
            cpu_seconds=round(process_time() - cpu + child_cpu, 3),
            output_bytes=sum(p.stat().st_size for p in root.iterdir() if p.is_file()),
        )
        (root / "result.json").write_text(json.dumps(result, indent=2))
    return result
