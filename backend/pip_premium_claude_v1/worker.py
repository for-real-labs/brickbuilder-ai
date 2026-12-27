"""One generation in a process of its own: ``python -m pip_premium_claude_v1.worker``.

The engine was built and tested as one process per model, so that is how the web service runs it: its memory
goes back to the system when the model is done, and nothing it holds is shared between two builds.

The job arrives as one JSON object on standard input. It carries the API key, which is therefore never in the
process list, in the environment or in a file. Progress leaves as JSON lines on the stream this process was
given as standard output; everything else that prints goes to the log.
"""

from __future__ import annotations

import json
import os
import signal
import sys
from pathlib import Path

PROBE = 'add("3001", 0, 0, 0, "red")\n'  # one brick: the script account can read every file a build needs


def probe(run_dir: str) -> str | None:
    """Why build scripts cannot be run in isolation on this host, or None when one was."""
    from .brickforge import sandbox

    model, info = sandbox.run_script(PROBE, os.path.join(run_dir, "probe"), timeout=120)
    if info["error"] or model is None or len(model.placements) != 1:
        return json.dumps(info["error"], default=str)
    return None


def step_aside() -> None:
    """Leave the machine to the API: this build, and everything it starts, runs at low priority and is the
    first thing the system stops if memory runs out."""
    for give_way in (lambda: os.nice(10), lambda: Path("/proc/self/oom_score_adj").write_text("1000")):
        try:
            give_way()
        except OSError:
            pass  # not this system's way of asking, or not allowed here


def main() -> int:
    step_aside()
    channel = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)

    def say(kind: str, data: dict) -> None:
        channel.write(json.dumps({"kind": kind, "data": data}, default=str) + "\n")

    def heard(kind: str, data: dict) -> None:
        """The engine's own events, cut down to what the service uses. A script's text never leaves here."""
        if kind == "tool_use":
            say(kind, {"name": data.get("name")})
        elif kind == "call":
            say(kind, {name: data.get(name) for name in
                       ("served", "model", "purpose", "usd", "input", "output", "cache_read", "cache_write")})

    # Ending on request runs the engine's own clean-up: the browser is closed, a running script is stopped.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    job = json.loads(sys.stdin.read())
    key = job.pop("key")

    from . import runtime

    runtime.engine()
    from .brickforge import agent
    from .brickforge.keys import scrub

    # Fail before a paid call if this host cannot isolate build scripts.
    refused = probe(job["run_dir"])
    if refused is not None:
        say("result", {"finished": False, "failure": "isolation", "detail": scrub(refused)[:600]})
        return 2
    runtime.start_warm_up()
    result = agent.generate(
        job["prompt"], job["run_dir"], photos=job["photos"], strategy="E", model=job["model"],
        effort=job["effort"], target=job["target"], hard=job["hard"], meta={"cfg_override": job["settings"]},
        size_hint=job["size_hint"], part_budget=job["part_budget"], api_key=key, on_event=heard)
    final = result.get("final") or {}
    say("result", {"finished": bool(result.get("finished")), "failure": result.get("failure"),
                   "model": (final.get("files") or {}).get("ldr"), "parts": final.get("parts"),
                   "cost_usd": result.get("cost_usd"), "seconds": result.get("seconds"),
                   "api_calls": result.get("api_calls")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
