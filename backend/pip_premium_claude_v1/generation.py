"""Run the engine saved as pip-premium-claude-v1 inside a generation job."""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

# What a Premium build stores (the script the editor reopens it with, and the studio preview) is the site's
# contract, kept in one place: the Premium adapter. This version reuses it unchanged.
from pip_premium import generation as premium
from pip_premium.geometry import expand, sections

from .runtime import SCRIPT_SECONDS

logger = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parent.parent
WORKER = (sys.executable, "-m", f"{__package__}.worker")  # one build per process; see worker.py

# The configuration the engine was approved with. A changed value makes a new version, not a tweak to this one.
MODEL = "claude-opus-5-6"
EFFORT = "high"
TARGET_USD = 1.10
HARD_USD = 2.00  # the most one build may spend on model calls
SETTINGS = {
    "shell": True, "brief": True, "repair_effort": "medium", "critic_effort": "medium",
    "views": ["front-left", "right", "front", "back-right", "top", "back"], "view_px": 448, "spend_to": 1.70,
    "gate": {"min_score": 7, "max_reviews": 8, "until": 0.93, "auto": True}, "max_turns": 36, "max_builds": 20,
    "extras": False,  # the site makes its own preview and instructions
    "script_timeout": SCRIPT_SECONDS,
}
DEFAULT_PARTS = 900  # the part budget of the approved display model
MOST_PARTS = 1500  # larger budgets are untested at this spending limit
# The engine's steps, named as the progress messages the site already shows.
STEPS = {"find_parts": "find_parts", "measure_part": "inspect_part", "build": "build", "repair": "patch",
         "render": "render", "compare": "render", "export": "finish"}
TICK_SECONDS = 5
MOST_SECONDS = 50 * 60  # a backstop; the job's own clock stops a build first
MODEL_FILE_BYTES = 16 * 1024 * 1024
# The worker sees these variables and no others: none of the service's secrets, and the key arrives on a pipe.
WORKER_ENVIRONMENT = (
    "PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "DISPLAY", "LDRAW_DIR", "LDRAWDIR", "PIP_AGENT_CACHE",
    "FABLE_AGENT_CACHE", "PIP_SANDBOX_USER", "FABLE_SANDBOX_USER", "PLAYWRIGHT_BROWSERS_PATH", "SSL_CERT_FILE",
    "SSL_CERT_DIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
)
UNFINISHED = "Pip could not finish this Premium build. Try a simpler request."
NO_PARTS_LIST = "This Pip Premium version cannot build from a parts list yet. Choose Standard or One-by-one subassemblies."
_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


def scale(parts: int) -> str:
    """The size the engine is asked to build at for a part budget: 16 studs at 160 parts, 31 at 900."""
    longest = round(16 * (parts / 160) ** 0.385)
    return (f"Scale: a display model about {longest} studs along its longest side; work out from that how many "
            f"millimetres of the real subject one stud stands for.")


def build(root, prompt, photos, key, on_event, inventory=None, max_parts=None):
    """Build one model. Returns its LDraw text, the script the editor reopens it with, and a preview image."""
    if inventory:
        raise ValueError(NO_PARTS_LIST)
    root = Path(root)
    work = root / "claude-v1"
    work.mkdir()
    budget = min(max_parts or DEFAULT_PARTS, MOST_PARTS)
    job = {
        "prompt": prompt, "run_dir": str(work / "run"), "photos": _photo_files(work, photos or []),
        "part_budget": budget, "size_hint": scale(budget), "model": MODEL, "effort": EFFORT,
        "target": TARGET_USD, "hard": HARD_USD, "settings": SETTINGS, "key": key,
    }
    outcome = _work(job, work, on_event)
    if not outcome.get("finished"):
        logger.warning("Claude v1 build did not finish: %s %s", outcome.get("failure"), outcome.get("detail", ""))
        if outcome.get("failure") == "isolation":
            raise RuntimeError("Build scripts cannot be isolated on this host, so none were run")
        raise ValueError(UNFINISHED)
    ldraw = _model_text(work, outcome.get("model"))
    parts = expand(sections(ldraw))
    if not parts:
        raise ValueError(UNFINISHED)
    if max_parts is not None and len(parts) > max_parts:
        raise ValueError(f"Reduce the model to {max_parts} pieces or fewer.")
    if any(p.color in (16, 24) or not 0 <= p.color <= 65535 for p in parts):
        raise ValueError("Use explicit LDraw colors on physical parts after inheritance.")
    script, _ = premium._editable(parts)
    if on_event:
        on_event("done", {"reason": "finished"})
        on_event("studio_render", {})
    return ldraw, script, premium._preview(root, premium._library(), parts, ldraw, refined=True)


def _photo_files(work: Path, photos) -> list[str]:
    paths = []
    for number, photo in enumerate(photos, 1):
        path = work / f"photo-{number}.jpg"
        path.write_bytes(photo)
        paths.append(str(path))
    return paths


def _model_text(work: Path, name) -> str:
    """The finished model, read only from this job's own folder."""
    path = Path(str(name or "")).resolve()
    if not path.is_relative_to(work.resolve()) or not path.is_file() or path.stat().st_size > MODEL_FILE_BYTES:
        raise ValueError(UNFINISHED)
    # The engine stamps a standalone model with the LDraw contributor licence. A customer's model says nothing
    # about its licence that the customer or the site did not choose.
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    return "".join(line for line in lines if not line.startswith("0 !LICENSE"))


def _environment() -> dict:
    environment = {name: os.environ[name] for name in WORKER_ENVIRONMENT if name in os.environ}
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, [str(BACKEND), os.environ.get("PYTHONPATH")]))
    environment["PYTHONUNBUFFERED"] = "1"
    return environment


def _relay(on_event, kind: str, data: dict) -> None:
    """Pass one of the engine's events on in the service's vocabulary. The service may raise to stop the build."""
    if on_event is None:
        return
    if kind == "call":
        on_event("turn", {"usage": {
            "model": str(data.get("served") or data.get("model") or MODEL),
            "estimated_cost_usd": str(data.get("usd") or 0),
            "input_tokens": int(data.get("input") or 0), "output_tokens": int(data.get("output") or 0),
            "cache_read_tokens": int(data.get("cache_read") or 0),
            "cache_write_tokens": int(data.get("cache_write") or 0),
        }})
    elif kind == "tool_use":
        on_event("tool_call", {"name": STEPS.get(data.get("name"))})


def _work(job: dict, work: Path, on_event) -> dict:
    """Run the worker to its end and return its result. Any exception here stops the worker first."""
    lines: queue.Queue = queue.Queue()
    with (work / "worker.log").open("wb") as log:
        worker = subprocess.Popen(
            list(WORKER), cwd=BACKEND, env=_environment(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, start_new_session=True)
        try:
            worker.stdin.write(json.dumps(job).encode())
            worker.stdin.close()
            threading.Thread(target=_read, args=(worker.stdout, lines), daemon=True).start()
            outcome = None
            deadline = time.monotonic() + MOST_SECONDS
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError("The Claude v1 worker ran past its limit")
                try:
                    line = lines.get(timeout=TICK_SECONDS)
                except queue.Empty:
                    if on_event:
                        on_event("checkpoint", {})  # lets the service cancel or time out between steps
                    continue
                if line is None:
                    break
                try:
                    event = json.loads(line)
                    kind, data = event["kind"], event["data"]
                except (ValueError, KeyError, TypeError):
                    raise RuntimeError("The Claude v1 worker sent a message that could not be read") from None
                if kind == "result":
                    outcome = data
                else:
                    _relay(on_event, kind, data)
            try:
                worker.wait(timeout=30)  # its output is closed, so it is on its way out
            except subprocess.TimeoutExpired:
                pass
        finally:
            _stop(worker)
    if outcome is None:
        raise RuntimeError(f"The Claude v1 worker stopped without a result (exit {worker.returncode}): {_tail(work)}")
    return outcome


def _read(stream, lines: queue.Queue) -> None:
    try:
        for line in stream:
            lines.put(line)
    finally:
        lines.put(None)


def _stop(worker: subprocess.Popen) -> None:
    """End the worker and everything it started. Asking first lets it close its browser and stop its script."""
    if worker.poll() is None:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                # Not yet collected, so the process group it leads still carries its own number.
                os.killpg(worker.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                worker.kill()
            worker.wait()
    for stream in (worker.stdin, worker.stdout):
        if stream and not stream.closed:
            stream.close()


def _tail(work: Path, size: int = 1500) -> str:
    try:
        text = (work / "worker.log").read_bytes()[-size:].decode("utf-8", "replace")
    except OSError:
        return "no log"
    return _KEY.sub("sk-ant-…", text)
