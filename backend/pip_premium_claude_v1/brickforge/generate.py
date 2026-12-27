"""Command line entry: generate one model.

  python -m brickforge.generate --prompt "a red fox sitting" --out runs/fox --strategy E
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import RUNS_DIR


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--photo", action="append", default=[])
    ap.add_argument("--out", default=None)
    ap.add_argument("--strategy", default="E")
    ap.add_argument("--model", default="claude-opus-5-6")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--target", type=float, default=0.80)
    ap.add_argument("--hard", type=float, default=2.00)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--no-fallbacks", action="store_true")
    ap.add_argument("--history", default="full", choices=["full", "fresh"])
    ap.add_argument("--size-hint", default=None)
    ap.add_argument("--part-budget", type=int, default=None)
    ap.add_argument("--refine", default=None, help="run directory of an earlier generation to improve")
    ap.add_argument("--meta", default="{}")
    ap.add_argument("--exemplars", type=int, default=0, help="number of official-set worked examples to show")
    ap.add_argument("--exclude-set", action="append", default=[], help="set number never shown (comparison target)")
    ap.add_argument("--category", default="")
    ap.add_argument("--gate", type=float, default=0, help="release review: minimum reviewer score to export")
    ap.add_argument("--max-reviews", type=int, default=6)
    ap.add_argument("--max-turns", type=int, default=0)
    ap.add_argument("--max-builds", type=int, default=0)
    ap.add_argument("--critic-model", default="")
    ap.add_argument("--critic-effort", default="")
    a = ap.parse_args(argv)
    from .agent import generate
    meta = json.loads(a.meta)
    ov = dict(meta.get("cfg_override") or {})
    if a.exemplars:
        ov["exemplars"] = a.exemplars
    if a.exclude_set:
        ov["exclude_sets"] = a.exclude_set
    if a.category:
        ov["category"] = a.category
    if a.gate:
        ov["gate"] = {"min_score": a.gate, "max_reviews": a.max_reviews}
    if a.max_turns:
        ov["max_turns"] = a.max_turns
    if a.max_builds:
        ov["max_builds"] = a.max_builds
    if a.critic_model:
        ov["critic_model"] = a.critic_model
    if a.critic_effort:
        ov["critic_effort"] = a.critic_effort
    if ov:
        meta["cfg_override"] = ov
    start_script, prior = None, 0.0
    if a.refine:
        prev = json.load(open(os.path.join(a.refine, "result.json")))
        d = (prev.get("final") or {}).get("draft")
        start_script = open(os.path.join(a.refine, "final", "script.py")).read()
        prior = float(prev.get("cost_usd") or 0) + float(prev.get("prior_cost_usd") or 0)
    out = a.out or os.path.join(RUNS_DIR, time.strftime("gen_%m%d_%H%M%S"))
    res = generate(a.prompt, out, photos=a.photo, strategy=a.strategy, model=a.model, effort=a.effort,
                   target=a.target, hard=a.hard, cache=not a.no_cache, fallbacks=not a.no_fallbacks,
                   history=a.history, meta=meta, size_hint=a.size_hint,
                   part_budget=a.part_budget, start_script=start_script, prior_cost=prior)
    f = res.get("final") or {}
    print(json.dumps({"run": res["run"], "finished": res["finished"], "failure": res["failure"],
                      "cost_usd": res["cost_usd"], "seconds": res["seconds"], "api_calls": res["api_calls"],
                      "builds": res["builds"], "parts": f.get("parts"), "buildable": f.get("buildable"),
                      "pruned": f.get("pruned_parts"), "out": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
