"""Persistent reservations and usage for the experimental one-by-one worker."""

import json
import os
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from time import monotonic

from . import agent
from .focus_plan import StopBuild
from .subassemblies import BUDGET

TOTAL = Decimal("1.89")
# Retain a separate allowance for validation, instruction replay and preview after the last model call.
EXPORT = Decimal("0.05")


class JobCost:
    """One active owner per job. A crashed owner or an unpriced call requires reconciliation."""

    @classmethod
    def configured(cls, job):
        try:
            directory = Path(os.environ["PIP_FEATURE_LEDGER_DIR"])
            if not directory.is_absolute() or not directory.is_dir():
                raise ValueError("Configure a private persistent ledger directory")
            rate = Decimal(os.environ["PIP_FEATURE_WORKER_USD_PER_SECOND"])
            delivery = Decimal(os.environ["PIP_FEATURE_DELIVERY_USD"])
        except (KeyError, ArithmeticError) as exc:
            raise ValueError(
                "Feature builds require metered worker and delivery rates and a private ledger"
            ) from exc
        return cls(directory / "jobs.sqlite3", str(job), rate, delivery)

    def __init__(self, path, job, rate, delivery):
        if (
            not rate.is_finite()
            or rate <= 0
            or not delivery.is_finite()
            or delivery < 0
            or delivery + BUDGET + EXPORT >= TOTAL
        ):
            raise ValueError("Invalid worker or delivery rates")
        self.path, self.job, self.rate, self.delivery = path, job, rate, delivery
        self.started = monotonic()
        self.pending = False
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, state TEXT, ai TEXT, other TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS events (id TEXT, stage TEXT, data TEXT)")
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state, ai, other FROM jobs WHERE id=?", (job,)).fetchone()
            if row and row[0] != "failed":
                raise ValueError("Job is active, already delivered or has unreconciled charges")
            self.model = Decimal(row[1]) if row else Decimal(0)
            self.other = Decimal(row[2]) if row else Decimal(0)
            db.execute(
                "INSERT OR REPLACE INTO jobs VALUES (?, 'running', ?, ?)", (job, str(self.model), str(self.other))
            )
            self._log(db, "start", {"worker_rate": str(rate), "delivery_allowance": str(delivery)})

    @property
    def worker(self):
        return Decimal(str(monotonic() - self.started)) * self.rate

    @property
    def available(self):
        return TOTAL - self.model - self.other - self.worker - self.delivery

    def check(self, reserve=Decimal(0)):
        if self.pending or self.available < reserve or self.model > BUDGET:
            raise StopBuild("unreconciled_call" if self.pending else "total_cost")

    def _log(self, db, stage, data):
        db.execute(
            "INSERT INTO events VALUES (?, ?, ?)",
            (self.job, stage, json.dumps({**data, "worker_usd": str(self.worker), "ai_usd": str(self.model)})),
        )

    def record(self, stage, data):
        if "request_max_tokens" in data:
            self.check(EXPORT)
            self.pending = True
        if "usage" in data:
            self.model += agent.price(data["usage"])
            self.pending = False
        with closing(sqlite3.connect(self.path)) as db, db:
            self._log(db, stage, data)
            db.execute("UPDATE jobs SET ai=? WHERE id=?", (str(self.model), self.job))

    def finish(self, delivered, *, uploading=False, interrupted=False):
        other = self.other + self.worker + (self.delivery if delivered or uploading else Decimal(0))
        state = "uncertain" if self.pending or interrupted else "delivered" if delivered else "failed"
        with closing(sqlite3.connect(self.path)) as db, db:
            self._log(db, state, {"other_usd": str(other)})
            db.execute(
                "UPDATE jobs SET state=?, ai=?, other=? WHERE id=?", (state, str(self.model), str(other), self.job)
            )


class MeteredSession(agent.Session):
    def __init__(self, client, directory, on_event, cost):
        super().__init__(client, directory, BUDGET, on_event)
        self.cost = cost
        self.spent = cost.model

    @property
    def remaining(self):
        return min(super().remaining, self.cost.available - EXPORT)

    def event(self, **data):
        # Record provider charges before a cancellation callback can interrupt the worker.
        self.cost.record(self.stage, data)
        super().event(**data)

    def send(self, request, count, maximum, *, effort="high", **options):
        self.cost.check(EXPORT)
        # A clock-based ceiling can shrink between count and send.
        maximum = min(maximum, agent.allowance(self.remaining - self.cost.rate, count))
        if maximum < 384:
            raise StopBuild("budget")
        return super().send(request, count, maximum, effort=effort, **options)
