"""Cost ledger: every Anthropic API call is priced and appended to runs/ledger.jsonl."""
from __future__ import annotations

import fcntl
import json
import os
import time

from . import RUNS_DIR

# A host application that keeps its own accounts sets BRICKFORGE_LEDGER=off: nothing is written here and the
# experiment's global cap does not apply (each generation still has its own hard limit).
ENABLED = os.environ.get("BRICKFORGE_LEDGER", "on").lower() != "off"
LEDGER = os.path.join(RUNS_DIR, "ledger.jsonl")
GLOBAL_CAP = 185.0          # stop well short of the $200 plan limit

# USD per million tokens: (input, output, cache read). Cache writes cost 1.25x input (5-minute lifetime)
# or 2x input (1-hour lifetime).
PRICES = {
    "claude-fable-5-2": (8.0, 40.0, 0.20),
    "claude-opus-5-6": (4.0, 20.0, 0.20),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50),
    "claude-sonnet-5-6": (2.0, 10.0, 0.10),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
HAIKU_LONG = (0.50, 2.50, 0.05)       # claude-haiku-5-5 prompts above 100K tokens


def price(model: str, requested: str | None = None):
    for key in (model, requested):
        if key:
            for name in sorted(PRICES, key=len, reverse=True):
                if key.startswith(name):
                    return PRICES[name], name
    return PRICES["claude-fable-5-2"], "unknown(priced as fable)"


def call_cost(usage, model: str, requested: str | None = None) -> dict:
    inp = int(getattr(usage, "input_tokens", 0) or 0)
    out = int(getattr(usage, "output_tokens", 0) or 0)
    cw = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
    cr = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
    (pi, po, pr), priced_as = price(model, requested)
    if priced_as == "claude-haiku-5-5" and inp + cw + cr > 100_000:
        pi, po, pr = HAIKU_LONG
    cc = getattr(usage, "cache_creation", None)
    cw1h = 0
    if cc is not None:
        cw1h = int((cc.get("ephemeral_1h_input_tokens") if isinstance(cc, dict)
                    else getattr(cc, "ephemeral_1h_input_tokens", 0)) or 0)
    cw1h = min(cw1h, cw)
    # cache writes: 1.25x input for the 5-minute lifetime, 2x for the 1-hour lifetime
    usd = (inp * pi + (cw - cw1h) * pi * 1.25 + cw1h * pi * 2.0 + cr * pr + out * po) / 1e6
    return {"input": inp, "output": out, "cache_write": cw, "cache_write_1h": cw1h, "cache_read": cr,
            "usd": round(usd, 6), "priced_as": priced_as}


def record(entry: dict):
    if not ENABLED:
        return
    os.makedirs(RUNS_DIR, exist_ok=True)
    entry = dict(entry)
    entry.setdefault("t", time.strftime("%Y-%m-%dT%H:%M:%S"))
    with open(LEDGER, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(entry) + "\n")
        fcntl.flock(f, fcntl.LOCK_UN)


def entries() -> list[dict]:
    if not ENABLED or not os.path.exists(LEDGER):
        return []
    out = []
    for line in open(LEDGER):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def total_spent() -> float:
    return sum(e.get("usd", 0.0) for e in entries())
