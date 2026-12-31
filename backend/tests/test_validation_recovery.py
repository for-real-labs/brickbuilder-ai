import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pgserver
import psycopg
import pytest

from src.requests import validationRecovery as recovery
from src.utils.building_agents import PIP_AGENT
from src.utils.generation_email import email_payload

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase/migrations"


def test_production_failure_leases_and_notification_routing(tmp_path):
    server = pgserver.get_server(tmp_path / "postgres", cleanup_mode="delete")
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            db.execute("""
                create role anon; create role authenticated; create role service_role;
                create schema auth;
                create table auth.users(id uuid, email text, email_confirmed_at timestamptz, is_anonymous boolean);
                create table generations(id uuid primary key, user_id text, user_type text default 'authenticated',
                    endpoint text default 'pipModelCall', status text, billing_livemode boolean default true,
                    admin_validation boolean default false, validation_source_id uuid, deleted_at timestamptz,
                    error_message text);
                create table generation_email_outbox(generation_id uuid, validation_review boolean);
            """)
            alerts = (MIGRATIONS / "20261130030000_owner_failure_alerts.sql").read_text()
            db.execute(alerts.split("create function public.alert_postcard_review")[0])
            db.execute((MIGRATIONS / "20261220210000_admin_validation_success_email.sql").read_text())
            db.execute((MIGRATIONS / "20261231160000_validation_recovery.sql").read_text())
            admin, validation, draft = uuid4(), uuid4(), uuid4()
            db.execute("insert into auth.users values (%s,%s,now(),false)", (admin, recovery.VALIDATION_ADMIN_EMAIL))
            db.execute("""insert into generations(id, status, validation_source_id, billing_livemode)
                          values (%s,'failed',%s,true), (gen_random_uuid(),'failed',%s,false),
                                 (gen_random_uuid(),'cancelled',%s,true)""", (validation, draft, draft, draft))
            assert not db.execute("select has_function_privilege('authenticated','claim_validation_recovery()','execute')").fetchone()[0]
            job = db.execute("select claim_validation_recovery()").fetchone()[0]
            assert job["admin_id"] == str(admin) and job["validation_id"] == str(validation)
            assert db.execute("select claim_validation_recovery()").fetchone()[0] is None
            db.execute("update validation_recoveries set available_at=now()")
            again = db.execute("select claim_validation_recovery()").fetchone()[0]
            assert again["first_id"] == job["first_id"] and again["lease"] != job["lease"]
            manual = uuid4()
            for id_, state in [(job["first_id"], "failed"), (job["second_id"], "completed"), (manual, "completed")]:
                db.execute("""insert into generations(id,user_id,status,admin_validation,validation_source_id)
                              values (%s,%s,'processing',true,%s)""", (id_, str(admin), validation))
                db.execute("update generations set status=%s where id=%s", (state, id_))
            assert db.execute("select count(*) from validation_recoveries").fetchone() == (1,)
            assert db.execute("select incident from owner_failure_alerts").fetchall() == [(f"validation-success/{manual}",)]
            db.execute("insert into generation_email_outbox values (%s,true),(%s,true)", (job["second_id"], manual))
            assert db.execute("select generation_id from generation_email_outbox where automatic_validation").fetchall() == [
                (UUID(job["second_id"]),)]
    finally:
        server.cleanup()


@pytest.fixture
def queue(monkeypatch):
    job = {key: str(uuid4()) for key in ("validation_id", "first_id", "second_id", "admin_id")}
    job["expired"] = False
    rows = [dict(id=job["validation_id"], status="failed", validation_source_id=str(uuid4()),
                 model_used_3d=PIP_AGENT, user_id=str(uuid4()))]
    monkeypatch.setattr(recovery, "execute_query", AsyncMock(return_value=SimpleNamespace(data=rows)))
    monkeypatch.setattr(recovery, "pip_to_bricks", AsyncMock())
    monkeypatch.setattr(recovery, "validation_review_email", AsyncMock(return_value={"status": "sent"}))
    monkeypatch.setattr(recovery.owner_alerts, "report", AsyncMock(return_value=True))
    return job, rows


@pytest.mark.parametrize("outcomes", [["completed"], ["failed", "completed"], ["failed", "failed"]])
def test_recovery_stops_at_success_or_two_failures(queue, outcomes):
    job, rows = queue
    storage = MagicMock()
    for index, outcome in enumerate(outcomes):
        assert not asyncio.run(recovery.advance(storage, job))
        args, kwargs = recovery.pip_to_bricks.await_args
        attempt = job[("first_id", "second_id")[index]]
        assert kwargs == {"validate": True, "recovery_id": attempt}
        assert args[0].generation_id == rows[-1]["id"] and args[1]["user_id"] == job["admin_id"]
        rows.append(dict(id=attempt, status="processing", admin_validation=True,
                         validation_source_id=rows[-1]["id"], user_id=job["admin_id"]))
        assert not asyncio.run(recovery.advance(storage, job))
        assert recovery.pip_to_bricks.await_count == index + 1
        recovery.owner_alerts.report.assert_not_awaited()
        rows[-1]["status"] = outcome
    assert asyncio.run(recovery.advance(storage, job))
    if outcome == "completed":
        recovery.owner_alerts.report.assert_not_awaited()
        assert recovery.validation_review_email.await_args.args[0] == attempt
        assert recovery.validation_review_email.await_args.kwargs["queue"]
    else:
        recovery.validation_review_email.assert_not_awaited()
        assert f"?id={attempt}&exact=1" in recovery.owner_alerts.report.await_args.args[1]


def test_pending_then_failed_email_escalates_without_more_builds(queue):
    job, rows = queue
    rows.append(dict(id=job["first_id"], status="completed", admin_validation=True,
                     validation_source_id=job["validation_id"], user_id=job["admin_id"]))
    recovery.validation_review_email.side_effect = [{"status": "pending"}, {"status": "failed"}]
    assert not asyncio.run(recovery.advance(MagicMock(), job))
    recovery.owner_alerts.report.assert_not_awaited()
    assert asyncio.run(recovery.advance(MagicMock(), job))
    recovery.owner_alerts.report.assert_awaited_once()
    recovery.pip_to_bricks.assert_not_awaited()


def test_automatic_email_only_goes_to_customer():
    payload = email_payload(dict(title="Castle", generation_id="admin", review_revision_id="customer",
                                 email="owner@example.com", origin="https://brickbuilder.ai",
                                 validation_review=True, automatic_validation=True))
    assert "bcc" not in payload and payload["to"] == ["owner@example.com"]
    assert "Pip repaired" in payload["text"] and "?id=customer&exact=1" in payload["text"]


def test_deleted_or_expired_job_never_starts_a_build(queue):
    job, rows = queue
    job["expired"] = True
    assert asyncio.run(recovery.advance(MagicMock(), job))
    recovery.owner_alerts.report.assert_awaited_once()
    rows[0]["deleted_at"] = "today"
    assert asyncio.run(recovery.advance(MagicMock(), job))
    recovery.owner_alerts.report.assert_awaited_once()
    recovery.pip_to_bricks.assert_not_awaited()


def test_only_current_lease_can_finish_a_job(queue, monkeypatch):
    job, rows = queue
    job["lease"] = str(uuid4())
    rows[0]["deleted_at"] = "today"
    storage = MagicMock()
    execute = AsyncMock(side_effect=[SimpleNamespace(data=job), SimpleNamespace(data=rows), None])
    monkeypatch.setattr(recovery, "execute_query", execute)
    assert asyncio.run(recovery.process_one(storage))
    update = storage.client.table.return_value.update
    update.assert_called_once_with({"available_at": None})
    update.return_value.eq.return_value.eq.assert_called_once_with("lease", job["lease"])
