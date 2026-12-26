"""Durable per-attempt authorizations. Amounts are integer nanodollars on disk."""

import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from time import time

from anthropic import APIError

from .. import agent
from ..focus_plan import StopBuild

CAPS = {
    "layout": Decimal("0.18"),
    "build": Decimal("0.72"),
    "repair": Decimal("0.30"),
    "section_review": Decimal("0.15"),
    "final_review": Decimal("0.15"),
}
MODEL_LIMIT = sum(CAPS.values())
MIN_OUTPUT = 384
# For experimental planning only. These are NOT measured provider charges.
COMPUTE_RESERVE = Decimal("0.30")
DELIVERY_RESERVE = Decimal("0.10")
SCALE = 10**9


class Ledger:
    """One database per job on persistent storage. Never release an uncertain charge."""

    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY, started REAL, finished REAL, stage TEXT, bucket TEXT,
                model TEXT, context INTEGER, images INTEGER, max_output INTEGER,
                reserved INTEGER, cost INTEGER, status TEXT, usage TEXT)""")

    @staticmethod
    def _spent(db, bucket=None):
        query = "SELECT COALESCE(SUM(COALESCE(cost, reserved)),0) FROM calls"
        result = db.execute(query + " WHERE bucket=?", (bucket,)) if bucket else db.execute(query)
        return Decimal(result.fetchone()[0]) / SCALE

    @staticmethod
    def _unsettled(db):
        return db.execute("SELECT 1 FROM calls WHERE cost IS NULL OR cost > reserved LIMIT 1").fetchone()

    def spent(self, bucket=None):
        with closing(sqlite3.connect(self.path)) as db:
            return self._spent(db, bucket)

    def reserve(self, stage, bucket, context, images, maximum, hold):
        # Match agent.allowance's input margin, including image tokens. Use the
        # cache creation rate even on cold, uncached requests.
        upper = Decimal(int(context * 1.03 + 1025) * 5 + maximum * 20) / agent.MILLION
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._unsettled(db):
                raise StopBuild("unsettled_request")
            if upper + self._spent(db) > MODEL_LIMIT or (
                bucket in CAPS and upper + hold + self._spent(db, bucket) > CAPS[bucket]
            ):
                raise StopBuild("budget")
            return db.execute(
                "INSERT INTO calls(started,stage,bucket,model,context,images,max_output,reserved,status)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (time(), stage, bucket, agent.MODEL, context, images, maximum, int(upper * SCALE), "pending"),
            ).lastrowid

    def settle(self, call, status, usage=None):
        amount = int(agent.price(usage) * SCALE) if usage is not None else None
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute("SELECT reserved FROM calls WHERE id=? AND status='pending'", (call,)).fetchone()
            if not row:
                raise StopBuild("missing_authorization")
            exceeded = amount is not None and amount > row[0]
            db.execute(
                "UPDATE calls SET finished=?, cost=?, status=?, usage=? WHERE id=?",
                (time(), amount, status, json.dumps(usage), call),
            )
        if exceeded:
            raise StopBuild("authorization_exceeded")

    def redraw_fits(self, maximum):
        """Compare the first design's full billed output to the shorter optional redraw."""
        with closing(sqlite3.connect(self.path)) as db:
            first = db.execute(
                "SELECT status, usage FROM calls WHERE bucket='build' AND stage='task_0_try_0' ORDER BY id LIMIT 1"
            ).fetchone()
        if first is None:
            return True
        status, data = first
        return status == "end_turn" and (json.loads(data) or {}).get("output_tokens", maximum) < maximum

    def fits_feature(self):
        """Avoid commissioning a critique with no room for a substantive edit."""
        with closing(sqlite3.connect(self.path)) as db:
            last = db.execute(
                "SELECT context, status FROM calls WHERE bucket='build' "
                "AND stage IN ('finish','pattern') ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not last or last[1] != "end_turn" or self._unsettled(db):
                return False
            left = CAPS["build"] - self._spent(db, "build")
            return agent.allowance(left, last[0]) >= 2400

    def fits_comparison(self, maximum, *, require_sample=True):
        """Preflight the next review at the last measured context size.

        Meter.send still reserves the true context and enforces the job ceiling.
        """
        with closing(sqlite3.connect(self.path)) as db:
            if self._unsettled(db):
                return False
            last = db.execute(
                "SELECT context FROM calls WHERE bucket='section_review' AND stage='check_0' "
                "AND cost IS NOT NULL ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if last is None:
                return not require_sample
            left = CAPS["section_review"] - self._spent(db, "section_review")
            return agent.allowance(min(left, MODEL_LIMIT - self._spent(db)), last[0]) >= maximum

    def summary(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute("SELECT * FROM calls ORDER BY id")]


class Meter(agent.Session):
    """Reuse the studio's token counting, streaming and event reporting."""

    def __init__(self, client, directory, on_event=None, *, baseline=False):
        super().__init__(client, directory, MODEL_LIMIT, on_event)
        self.ledger = Ledger(directory / "charges.sqlite3")
        self.spent = self.ledger.spent()
        self.bucket = "baseline" if baseline else "layout"
        self.hold = Decimal(0)

    def allocate(self, bucket, stage, hold="0"):
        self.bucket, self.stage, self.hold = bucket, stage, Decimal(hold)

    def count(self, request):
        try:
            return super().count(request)
        except APIError as exc:
            self.event(count_error=type(exc).__name__)
            raise StopBuild("count_failed") from exc

    def send(self, request, count, maximum, *, effort="high", **options):
        if request["model"] != agent.MODEL or not 0 < maximum <= agent.allowance(self.remaining, count):
            raise StopBuild("invalid_request")
        if self.bucket in CAPS:
            left = CAPS[self.bucket] - self.ledger.spent(self.bucket) - self.hold
            maximum = min(maximum, agent.allowance(left, count))
            if maximum < MIN_OUTPUT:
                raise StopBuild("budget_" + self.bucket)
        images = sum(b["type"] == "image" for m in request["messages"] for b in m["content"])
        call = self.ledger.reserve(self.stage, self.bucket, count, images, maximum, self.hold)
        self.event(request_max_tokens=maximum, context=count, effort=effort)
        try:
            if self.bucket != "baseline":
                # The provider's countdown is advisory. The reservation and
                # hard max_tokens remain authoritative for every request.
                options["extra_headers"] = {"anthropic-beta": "task-budgets-2026-03-13"}
                options["extra_body"] = {
                    "output_config": {
                        "effort": effort,
                        "task_budget": {
                            "type": "tokens",
                            "total": 20000,
                            "remaining": min(20000, int(maximum * 0.75)),
                        },
                    }
                }
            reply = self._invoke(request, maximum, effort, **options)
            usage = reply.usage.model_dump(exclude_none=True)
            agent.price(usage)  # input includes images, output includes billed thinking
            if reply.model != agent.MODEL:
                raise ValueError("Unpriced model")
        except Exception as exc:
            self.ledger.settle(call, "uncertain")
            self.spent = self.ledger.spent()
            self.event(uncertain=type(exc).__name__)
            raise StopBuild("unsettled_request") from exc
        self.ledger.settle(call, reply.stop_reason, usage)
        self.spent = self.ledger.spent()
        self.event(usage={k: usage.get(k, 0) for k in agent.RATES}, reason=reply.stop_reason)
        return reply
