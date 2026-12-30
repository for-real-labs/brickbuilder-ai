"""Synchronous Claude API with a crash-safe, interprocess spending ceiling.

Amounts in SQLite are integer nanodollars. A lost response retains its entire
reservation. The request headers and error bodies never enter the ledger.
"""

import base64
import io
import json
import math
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone

import requests
from PIL import Image, ImageOps

from . import evidence
from .paths import RUNS

LEDGER = RUNS.parent / "spend.sqlite"
USD = 10**9
PER_BUILD = 2 * USD
TOTAL = 200 * USD
# The three priced streaming models accept 128k output, including thinking.
# reserve() lowers this for the current request after counting its actual input.
MAX_OUTPUT = 128_000
# Input, output, 5 minute prefix write, cache read. Global synchronous prices.
RATES = {
    "claude-sonnet-5-6": (2000, 10000, 2500, 100),
    "claude-opus-5-6": (4000, 20000, 5000, 200),
    "claude-haiku-5-5": (100, 500, 125, 10),
}
MODELS = {k.split("-")[1]: k for k in RATES}
API = "https://api.anthropic.com/v1/messages"
EMBED_MODEL = "text-embedding-3-small"
EMBED_RATE = 20  # nanodollars per input token


class BudgetError(Exception):
    pass


class ProviderError(Exception):
    pass


# Set once by the parent through the job pipe. Each job has a dedicated process.
api_key = None


def _credential():
    if not api_key:
        raise ProviderError("Missing generation credential")
    return api_key


def _time():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def transaction(path):
    path.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS calls(
                    id INTEGER PRIMARY KEY, run TEXT NOT NULL, phase TEXT NOT NULL,
                    model TEXT NOT NULL, effort TEXT, cache INTEGER, started TEXT,
                    preflight INTEGER, max_tokens INTEGER, reserved INTEGER, charged INTEGER,
                    status TEXT, seconds REAL, usage TEXT, request_id TEXT)""")
            yield db
    finally:
        db.close()


def spend(run=None, path=None):
    with transaction(path or LEDGER) as db:
        where, args = (" WHERE run=?", (run,)) if run else ("", ())
        return db.execute("SELECT COALESCE(SUM(charged),0) FROM calls" + where, args).fetchone()[0]


def calls(run=None, path=None):
    with transaction(path or LEDGER) as db:
        where, args = (" WHERE run=?", (run,)) if run else ("", ())
        return [
            dict(row) for row in db.execute("SELECT * FROM calls" + where + " ORDER BY id", args)
        ]


PHOTO_MODEL = "gpt-6.3-astra"


def _rates(model):
    # Vision is a separate Responses API call, never a Claude designer option.
    if model == PHOTO_MODEL:
        from pip_agent.provider import PRICES

        prompt, output, read, write = PRICES[model]
        return tuple(round(float(rate) * 1000) for rate in (prompt, output, write, read))
    return RATES[model]


def reserve(run, phase, model, effort, cache, estimate, wanted, limit, path=None):
    if not run or not 0 < limit <= PER_BUILD or not 0 < estimate <= 60000:
        raise BudgetError("Invalid budget or prompt over 60k")
    if type(wanted) is not int or not 0 < wanted <= MAX_OUTPUT:
        raise BudgetError("Invalid output token limit")
    rate, output, creation, _ = _rates(model)
    # Include input-count drift and assume all input incurs the more expensive
    # cache-writing rate if a cache marker is present. No tools or other fees.
    base = (math.ceil(estimate * 1.15) + 1024) * (creation if cache else rate)
    with transaction(path or LEDGER) as db:
        total, used = db.execute(
            "SELECT COALESCE(SUM(charged),0),COALESCE(SUM(CASE WHEN run=? THEN charged ELSE 0 END),0) FROM calls",
            (run,),
        ).fetchone()
        avail = min(limit - used, TOTAL - total)
        maximum = min(wanted, (avail - base) // output)
        if maximum < min(768, wanted) or maximum <= 0:
            raise BudgetError("Insufficient headroom for this call")
        ceiling = base + maximum * output
        row = db.execute(
            "INSERT INTO calls(run,phase,model,effort,cache,started,preflight,max_tokens,reserved,charged,status) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                run,
                phase,
                model,
                effort,
                int(cache),
                _time(),
                estimate,
                maximum,
                ceiling,
                ceiling,
                "pending",
            ),
        )
        return row.lastrowid, maximum


def reserve_embeddings(run, phase, upper, cap):
    """Reserve an upper bound on input tokens in the same generation ledger."""
    if not run or not 0 < upper <= 300_000 or not 0 < cap <= 2:
        raise BudgetError("Invalid embedding budget")
    ceiling = upper * EMBED_RATE
    with transaction(LEDGER) as db:
        total, used = db.execute(
            "SELECT COALESCE(SUM(charged),0), COALESCE(SUM(CASE WHEN run=? THEN charged ELSE 0 END),0) FROM calls",
            (run,),
        ).fetchone()
        if ceiling > min(TOTAL - total, math.floor(cap * USD) - used):
            raise BudgetError("No remaining budget for embeddings")
        return db.execute(
            "INSERT INTO calls(run,phase,model,effort,cache,started,preflight,max_tokens,reserved,charged,status) "
            "VALUES(?,?,?,'',0,?,?,0,?,?,'pending')",
            (run, phase, EMBED_MODEL, _time(), upper, ceiling, ceiling),
        ).lastrowid


def price(model, usage):
    if "input_tokens" not in usage or "output_tokens" not in usage:
        raise ProviderError("Missing billable token counts")
    if model == EMBED_MODEL:
        return int(usage["input_tokens"]) * EMBED_RATE
    fields = (
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    )
    return sum(rate * int(usage.get(k, 0) or 0) for rate, k in zip(_rates(model), fields))


def settle(call, status, elapsed, usage=None, req=None, path=None):
    with transaction(path or LEDGER) as db:
        row = db.execute("SELECT * FROM calls WHERE id=? AND status='pending'", (call,)).fetchone()
        if not row:
            raise ProviderError("Duplicate settlement")
        charged = row["reserved"]
        if usage is not None:
            try:
                charged = price(row["model"], usage)
            except (ProviderError, TypeError, ValueError):
                status = "unknown"
                usage = None
        elif status in ["400", "401", "403", "404", "413", "429", "422"]:
            charged = 0
        db.execute(
            "UPDATE calls SET charged=?,status=?,seconds=?,usage=?,request_id=? WHERE id=?",
            (charged, status, round(elapsed, 3), json.dumps(usage), req, call),
        )


def image_block(path, side=900):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((side, side), Image.Resampling.LANCZOS)
        raw = io.BytesIO()
        im.save(raw, "PNG")
        if raw.tell() > 4_500_000:
            raise ValueError("Compressed image over limit")
    return evidence.ImageBlock(
        path,
        type="image",
        source=dict(
            type="base64", media_type="image/png", data=base64.b64encode(raw.getvalue()).decode()
        ),
    )


def say(s):
    return dict(type="text", text=s)


def _post(url, body, stream=False):
    # No ambient HTTP auth, cookies, proxies or redirects.
    with requests.Session() as session:
        session.trust_env = False
        headers = {
            "x-api-key": _credential(),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        return session.post(
            url, headers=headers, json=body, timeout=(20, 200), allow_redirects=False, stream=stream
        )


def complete(
    run,
    phase,
    system,
    messages,
    *,
    model="sonnet",
    effort="medium",
    cache=False,
    max_tokens=MAX_OUTPUT,
    cap=0.80,
):
    model = MODELS.get(model, model)
    if (
        model not in RATES
        or not 0 < cap <= 2
        or type(max_tokens) is not int
        or not 0 < max_tokens <= MAX_OUTPUT
    ):
        raise BudgetError("Unpriced model, budget or output limit")
    sys = [say(system)]
    if cache:
        sys[-1]["cache_control"] = {"type": "ephemeral"}
    body = dict(model=model, system=sys, messages=messages)
    if effort:
        body["output_config"] = {"effort": effort}
    # Preflight is unbilled. Its result includes images and the complete history.
    try:
        count = _post(
            API + "/count_tokens", {k: v for k, v in body.items() if k != "output_config"}
        )
        if count.status_code != 200:
            raise ProviderError(f"Count rejected ({count.status_code})")
        estimate = int(count.json()["input_tokens"])
    except (requests.RequestException, KeyError, ValueError):
        raise ProviderError("Token count unavailable") from None
    cid, maximum = reserve(
        run, phase, model, effort, cache, estimate, max_tokens, math.floor(cap * USD)
    )
    start = time.monotonic()
    usage = {}
    status = "unknown"
    req = None
    result = []
    stop = None
    try:
        with _post(API, dict(**body, max_tokens=maximum, stream=True), True) as resp:
            req = resp.headers.get("request-id")
            if resp.status_code != 200:
                status = str(resp.status_code)
                err = resp.json().get("error", {}).get("type", "request_failed")
                if not re.fullmatch("[a-z_]{2,60}", str(err)):
                    err = "request_failed"
                raise ProviderError(f"Claude {status} {err}")
            try:
                evidence.capture(run, phase, cid, messages)
            except (OSError, ValueError, KeyError, TypeError):
                # An archive failure must never replay a paid generation.
                import logging

                logging.getLogger(__name__).warning("Image capture incomplete on call %s", cid)
            for line in resp.iter_lines():
                if not line.startswith(b"data: "):
                    continue
                e = json.loads(line[6:])
                kind = e.get("type")
                if kind == "message_start":
                    usage.update(e["message"].get("usage", {}))
                elif kind == "content_block_delta" and e["delta"]["type"] == "text_delta":
                    result.append(e["delta"]["text"])
                elif kind == "message_delta":
                    usage.update(e.get("usage", {}))
                    stop = e["delta"].get("stop_reason")
                elif kind == "message_stop":
                    status = "ok" if stop == "end_turn" else str(stop)
                elif kind == "error":
                    raise ProviderError("Upstream stream error")
        if status == "unknown" or not usage:
            raise ProviderError("Interrupted Claude stream")
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise ProviderError("Invalid or interrupted provider response") from None
    finally:
        settle(
            cid,
            status,
            time.monotonic() - start,
            usage if status not in ("pending", "unknown") and usage and stop else None,
            req,
        )
    return "".join(result), status
