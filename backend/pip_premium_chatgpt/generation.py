"""Pip Premium builds and edits for the site."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from pip_premium import generation as premium
from pip_premium.geometry import expand, sections
from pip_premium.refinement import _catalog
from src.utils.parts_catalog import reject_custom_parts
from src.utils.supplier_catalog import catalog_path

BACKEND = Path(__file__).resolve().parent.parent
WORKER = (sys.executable, "-B", "-m", f"{__package__}.worker")
TIMEOUT = 50 * 60
POLL = 3
UNFINISHED = "Pip could not finish a checked model. Try a simpler request."


def _environment(work):
    allowed = ("PATH", "LANG", "TMPDIR", "PIP_SANDBOX_USER", "FABLE_SANDBOX_USER", "SSL_CERT_FILE")
    env = {k: os.environ[k] for k in allowed if k in os.environ}
    if "BRICKBUILDER_PARTS_CATALOG" in os.environ:
        env["BRICKBUILDER_PARTS_CATALOG"] = str(catalog_path().resolve())
    library = os.getenv("LDRAW_DIR") or os.getenv("LDRAWDIR") or str(Path.home() / "ldraw")
    return dict(env, PIP_STUDWORK_JOB=str(work), LDRAW_DIR=library, PYTHONNOUSERSITE="1",
                OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")


def _progress(work, on_event, last, *, final=False):
    """Forward settled calls exactly once. Reservations are not token usage."""
    if on_event is None:
        return last
    on_event("checkpoint", {})
    ledger = work / "spend.sqlite"
    if not ledger.exists():
        return last
    db = sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        rows = db.execute("SELECT id, phase, model, charged, usage FROM calls "
                          "WHERE id > ? AND status != 'pending' ORDER BY id", (last,)).fetchall()
    except sqlite3.OperationalError:
        if final:
            raise
        return last  # first transaction still creating the ledger
    finally:
        db.close()
    for index, phase, model, cost, usage in rows:
        raw = json.loads(usage or "null") or {}
        on_event("turn", {"usage": {
            "model": model, "estimated_cost_usd": str(cost / 1_000_000_000),
            "input_tokens": raw.get("input_tokens", 0), "output_tokens": raw.get("output_tokens", 0),
            "cache_read_tokens": raw.get("cache_read_input_tokens", 0),
            "cache_write_tokens": raw.get("cache_creation_input_tokens", 0),
        }})
        searching = phase.startswith(("search-", "embeddings-")) or phase == "example-selection"
        stage = "find_refs" if searching else "build" if phase in ("target", "body-selection") else "render"
        on_event("tool_call", {"name": stage})
        last = index
    return last


def _check_references(work, on_event):
    from .engine.paths import write_json
    from uuid import UUID

    folder = work / "runs" / "build"
    path = folder / "reference-request.json"
    if not path.exists():
        return
    if not path.resolve().is_relative_to(work) or path.stat().st_size > 32768:
        raise ValueError("Invalid reference request")
    offer = json.loads(path.read_text())
    token = UUID(offer["review_id"]).hex
    answer = folder / f"answer-{token}.json"
    if not answer.exists():
        decision = on_event("reference_review", offer)
        if decision:
            write_json(answer, decision)


def _work(work, job, on_event):
    """Give a private worker its key on stdin, then monitor the job for cancellation."""
    env = _environment(work)
    with subprocess.Popen(WORKER, cwd=BACKEND, env=env, start_new_session=True,
                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as worker:
        try:
            worker.stdin.write(json.dumps(job).encode())
            worker.stdin.close()
            deadline = time.monotonic() + TIMEOUT
            last = 0
            while worker.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("The independent build took too long")
                try:
                    worker.wait(timeout=POLL)
                except subprocess.TimeoutExpired:
                    last = _progress(work, on_event, last)
                    if job.get("review_references"):
                        _check_references(work, on_event)
            _progress(work, on_event, last, final=True)
            if worker.returncode == 2:
                raise RuntimeError("The build worker could not verify its construction tools")
            if worker.returncode:
                raise ValueError(UNFINISHED)
        finally:
            if worker.poll() is None:
                try:
                    os.killpg(worker.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                worker.wait()


def build(root, prompt, photos, key, on_event, inventory=None, max_parts=None, *, approved_assemblies=None, review_references=False):
    if inventory:
        raise ValueError("This Pip Premium version cannot build from a parts list yet.")
    if not key:
        raise ValueError("Missing generation credential")
    root = Path(root).resolve()
    work = root / "studwork"
    work.mkdir(mode=0o700)
    paths = []
    for i, photo in enumerate(photos or []):
        path = work / f"photo-{i}.jpg"
        path.write_bytes(photo)
        paths.append(str(path))
    if not prompt.strip() and paths:
        prompt = "Build the subject shown in the reference photos."
    if max_parts is not None:
        prompt += f"\nUse at most {max_parts} physical pieces including all repeated parts."
    if on_event:
        on_event("tool_call", {"name": "find_refs"})
    try:
        job = {"prompt": prompt, "photos": paths, "key": key,
               "retrieval": os.getenv("PIP_RETRIEVAL", "auto"),
               "persistent": os.getenv("PIP_PERSISTENT_AGENT", "1") != "0",
               "embedding_key": os.getenv("OPENAI_API_KEY")}
        if review_references:
            job["review_references"] = True
        if approved_assemblies is not None:
            job["approved_assemblies"] = approved_assemblies
        _work(work, job, on_event)
    finally:
        report = work / "runs" / "build" / "build-notes.json"
        if on_event and report.is_file() and report.resolve().is_relative_to(work):
            on_event("visual_review", {"root": report.parent})
    model = work / "runs" / "build" / "final" / "model.ldr"
    if not model.is_file() or not model.resolve().is_relative_to(work) or model.stat().st_size > 16 * 1024**2:
        raise ValueError(UNFINISHED)
    ldraw = model.read_text(encoding="utf-8")
    reject_custom_parts(ldraw)
    parts = expand(sections(ldraw))
    if not parts or any(p.color in (16, 24) or not 0 <= p.color <= 65535 for p in parts):
        raise ValueError(UNFINISHED)
    # Verify the expanded worker output independently, including the exact LDraw color.
    path = catalog_path()
    inventory = _catalog(path, path.stat().st_mtime_ns)
    inventory.validate(Counter((p.name.removesuffix(".dat"), p.color) for p in parts))
    if max_parts is not None and len(parts) > max_parts:
        raise ValueError(f"Reduce the model to {max_parts} pieces or fewer.")
    script, _ = premium._editable(parts)
    if on_event:
        review = model.parent.parent / "assembly-candidates.json"
        if review.is_file() and review.resolve().is_relative_to(work) and review.stat().st_size < 4*1024**2:
            on_event("assembly_candidates", json.loads(review.read_text()))
        on_event("done", {"reason": "finished"})
        on_event("studio_render", {})
    return ldraw, script, premium._preview(root, premium._library(), parts, ldraw, refined=True)
