import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pgserver
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.requests import assembly_reviews as reviews

ADMIN = {
    "user_id": str(uuid4()),
    "user_email": "jakejohnson3700@gmail.com",
    "authenticated": True,
    "auth_method": "jwt",
}
URL = "/admin/assembly-reviews"


def client(identity):
    app = FastAPI()
    app.include_router(reviews.router)
    app.dependency_overrides[reviews.get_optional_identity] = lambda: identity
    return TestClient(app)


@pytest.mark.parametrize(
    "override",
    [
        {"authenticated": False},
        {"auth_method": "api_key"},
        {"user_email": "other@example.com"},
        {"is_anonymous": True},
    ],
)
def test_admin_required(override):
    c = client({**ADMIN, **override})
    path = URL + "/" + str(uuid4())
    assert c.get(URL).status_code == 403
    assert c.get(path).status_code == 403
    assert (
        c.post(
            path, json={"status": "approved", "revision": 0, "fingerprint": "a" * 64}
        ).status_code
        == 403
    )


def test_review_revision(monkeypatch):
    c = client(ADMIN)
    db = MagicMock()
    monkeypatch.setattr(reviews, "generation_storage", SimpleNamespace(client=db))
    execute = AsyncMock(
        side_effect=[
            SimpleNamespace(data=[{"id": "row", "generation_id": None}]),
            SimpleNamespace(data=[{}]),
            SimpleNamespace(data=[]),
        ]
    )
    monkeypatch.setattr(reviews, "execute_query", execute)
    path = URL + "/" + str(uuid4())
    assert c.get(path).headers["cache-control"] == "private, no-store"
    db.table.return_value.update.assert_not_called()
    data = {"status": "approved", "revision": 3, "fingerprint": "a" * 64}
    assert c.post(path, json=data).status_code == 200
    written = db.table.return_value.update.call_args.args[0]
    assert written["reviewed_by"] == ADMIN["user_id"] and written["revision"] == 4
    assert c.post(path, json=data).status_code == 409


def test_digest_and_private_access(tmp_path):
    server = pgserver.get_server(tmp_path / "pg", cleanup_mode="delete")
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            db.execute(
                "create role service_role bypassrls; create role anon; create role authenticated"
            )
            db.execute(
                "create table generations(id uuid primary key); create table owner_failure_alerts(incident text primary key,subject text, detail text)"
            )
            migration = next(
                (Path(__file__).resolve().parents[2] / "supabase/migrations").glob(
                    "*pip_assembly_reviews.sql"
                )
            )
            db.execute(migration.read_text().replace("< 15 then", "< 0 then"))
            db.execute("set role service_role")
            stmt = "insert into pip_assembly_reviews(fingerprint,title,recipe,indices) values(repeat('a',64),'Mount','{}','[]') on conflict(fingerprint) do nothing"
            db.execute(stmt)
            db.execute(stmt)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute("update pip_assembly_reviews set recipe='{}'")
            db.execute("select queue_pip_assembly_digest()")
            db.execute("select queue_pip_assembly_digest()")
            db.execute("reset role")
            rows = db.execute("select detail from owner_failure_alerts").fetchall()
            assert len(rows) == 1 and URL + "?candidate=" in rows[0][0]
            assert db.execute("select status from pip_assembly_reviews").fetchall() == [
                ("pending",)
            ]
            for role in ("anon", "authenticated"):
                db.execute(f"set role {role}")
                for table in ("pip_assembly_reviews", "pip_assembly_sources"):
                    with pytest.raises(psycopg.errors.InsufficientPrivilege):
                        db.execute(f"select * from {table}")
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    db.execute("select queue_pip_assembly_digest()")
                db.execute("reset role")
    finally:
        server.cleanup()


def test_duplicates_do_not_store_another_source_or_reopen_decisions(monkeypatch):
    execute = AsyncMock(
        return_value=SimpleNamespace(data=[{"fingerprint": "duplicate"}])
    )
    monkeypatch.setattr(reviews, "execute_query", execute)
    db = MagicMock()
    asyncio.run(
        reviews.save_candidates(
            db, str(uuid4()), {"items": [{"fingerprint": "duplicate"}]}
        )
    )
    assert execute.await_count == 1
    db.table.return_value.upsert.assert_not_called()


def test_only_approved_geometry_is_loaded(monkeypatch):
    db = MagicMock()
    rows = [{"fingerprint": "hash", "recipe": {}}]
    execute = AsyncMock(return_value=SimpleNamespace(data=rows))
    monkeypatch.setattr(reviews, "execute_query", execute)
    assert asyncio.run(reviews.approved(db)) == rows
    select = db.table.return_value.select
    select.assert_called_once_with("fingerprint,recipe")
    select.return_value.eq.assert_called_once_with("status", "approved")
