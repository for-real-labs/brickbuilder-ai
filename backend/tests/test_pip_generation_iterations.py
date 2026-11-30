from pathlib import Path
from uuid import uuid4

import pgserver
import psycopg
from psycopg.types.json import Jsonb


def test_iterations_follow_pip_usage_checkpoints_and_backfill_history(tmp_path):
    server = pgserver.get_server(tmp_path / "iterations")
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            db.execute("create table generations(id uuid primary key, model_used_3d text, ai_usage jsonb)")
            job = uuid4()
            source = f"fable-{job}"
            search = {"usage_source": source, "model": "jev-1.13.0"}
            turn = {"usage_source": source, "model": "gpt-6.2-sol"}
            title = {"usage_source": "title", "model": "gpt-5.6-sol"}
            other_job = {**turn, "usage_source": f"fable-{uuid4()}"}
            db.execute("insert into generations values (%s, %s, %s)",
                       (job, "fable-lean-v2-gpt-6.2-sol", Jsonb({"calls": [title, search, turn, turn]})))
            migration = Path(__file__).parents[2] / "supabase/migrations/20261129010000_pip_generation_iterations.sql"
            db.execute(migration.read_text())
            assert db.execute("select iterations from generations").fetchone() == (2,)

            def checkpoint(usage, agent="pip-agent"):
                return db.execute("update generations set ai_usage = %s, model_used_3d = %s returning iterations",
                                  (Jsonb(usage), agent)).fetchone()[0]

            assert checkpoint({"calls": [search, title]}) == 0
            calls = [turn, turn, turn, search, title, other_job]
            assert checkpoint({"calls": calls}) == 3
            assert checkpoint({"calls": calls, "finalized": True}) == 3
            assert checkpoint({"calls": calls}, agent="fable-gpt-6.2-sol") is None
            for usage in (None, {}, {"calls": {}}, {"calls": []}, {"calls": [title, other_job]}):
                assert checkpoint(usage) is None
    finally:
        server.cleanup()
