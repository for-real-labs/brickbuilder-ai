import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pgserver
import psycopg
import pytest

from src.utils.generation_recovery import recover_stale_generations, INTERRUPTED
from src.utils.generation_storage import GenerationStorage
from src.utils.local_db import LocalSupabaseClient, _create_schema


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    instance = pgserver.get_server(tmp_path_factory.mktemp("recovery-postgres"), cleanup_mode="delete")
    yield instance
    instance.cleanup()


@pytest.fixture
def storage(server, tmp_path):
    with psycopg.connect(server.get_uri(), autocommit=True) as conn:
        conn.execute('DROP TABLE IF EXISTS generations CASCADE; DROP TABLE IF EXISTS generation_daily_usage; DROP TABLE IF EXISTS generation_daily_limit_overrides')
        _create_schema(conn)
        value = GenerationStorage.__new__(GenerationStorage)
        value.client = LocalSupabaseClient(conn, tmp_path, 'http://localhost:8002')
        yield value


def save(storage, snapshot=None, **fields):
    old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    row = {'id': str(uuid4()), 'user_id': 'owner', 'user_type': 'authenticated',
           'status': 'processing', 'endpoint': 'novaToBricks', 'created_at': old,
           'updated_at': old, **fields}
    storage.client.table('generations').insert(row).execute()
    if snapshot is not None:
        storage.client.storage.from_('generation-output').upload(
            path=f"{row['id']}/llm-output.json", file=json.dumps(snapshot).encode())
    return row['id']


def read(storage, job):
    return storage.client.table('generations').select('*').eq('id', job).execute().data[0]


@pytest.mark.parametrize('status', ['completed', 'failed', 'cancelled'])
def test_late_heartbeat_never_revives_terminal_job(storage, status):
    job = save(storage, status=status)
    before = read(storage, job)
    asyncio.run(storage.heartbeat(job))
    assert read(storage, job) == before


def test_heartbeat_updates_only_live_job_and_prevents_recovery(storage):
    job = save(storage)
    before = read(storage, job)['updated_at']
    asyncio.run(storage.heartbeat(job))
    assert read(storage, job)['updated_at'] != before
    assert asyncio.run(recover_stale_generations(storage)) == 0
    assert read(storage, job)['status'] == 'processing'


@pytest.mark.parametrize("endpoint,agent", [("novaToBricks", None), ("pipModelCall", "pip-agent"), ("generateInstructions", None)])
def test_recovery_restores_completed_artifacts_and_original_duration(storage, endpoint, agent):
    job = save(storage, {'status': 'completed'}, ldr_url='model', parts_list_csv_url='parts',
               generation_duration_seconds=425.2, endpoint=endpoint, model_used_3d=agent)
    assert asyncio.run(recover_stale_generations(storage)) == 1
    row = read(storage, job)
    assert row['status'] == 'completed'
    assert row['generation_duration_seconds'] == 425.2
    assert asyncio.run(recover_stale_generations(storage)) == 0


@pytest.mark.parametrize('snapshot,error', [
    ({'status': 'failed', 'error': 'Provider disconnected'}, 'Provider disconnected'),
    ({'status': 'processing'}, INTERRUPTED),
    ({'status': 'completed'}, INTERRUPTED),
    (None, INTERRUPTED),
])
def test_recovery_fails_interrupted_or_incomplete_jobs_without_fabricating_completion(storage, snapshot, error):
    job = save(storage, snapshot)
    assert asyncio.run(recover_stale_generations(storage)) == 1
    row = read(storage, job)
    assert row['status'] == 'failed' and row['error_message'] == error


@pytest.mark.parametrize('change', [
    {'status': 'cancelled'}, {'status': 'completed'},
    {'updated_at': datetime.now(timezone.utc).isoformat()},
])
def test_recovery_does_not_overwrite_concurrent_worker_or_cancellation(storage, monkeypatch, change):
    job = save(storage, {'status': 'processing'})
    bucket = storage.client.storage.from_('generation-output')
    original = bucket.download
    def download(path):
        storage.client.table('generations').update(change).eq('id', job).execute()
        return original(path)
    monkeypatch.setattr(storage.client, 'storage', SimpleNamespace(from_=lambda _: SimpleNamespace(download=download)))
    assert asyncio.run(recover_stale_generations(storage)) == 0
    assert all(read(storage, job)[key] == value for key, value in change.items())


def test_storage_outage_does_not_fail_jobs(storage, monkeypatch):
    job = save(storage)
    monkeypatch.setattr(storage.client, 'storage', SimpleNamespace(from_=lambda _: SimpleNamespace(
        download=Mock(side_effect=ConnectionError('unavailable')))))
    assert asyncio.run(recover_stale_generations(storage)) == 0
    assert read(storage, job)['status'] == 'processing'


def test_recovery_ignores_other_pipelines_and_terminal_jobs(storage):
    jobs = [save(storage, endpoint='textToBricks'), save(storage, status='cancelled'),
            save(storage, status='resizing', user_id='other-owner'), save(storage, status='completed')]
    before = [read(storage, job) for job in jobs]
    assert asyncio.run(recover_stale_generations(storage)) == 0
    assert [read(storage, job) for job in jobs] == before


def test_recovery_preserves_live_worker_despite_stale_database_heartbeat(storage, monkeypatch):
    from src.utils import generation_tasks

    job = save(storage, {"status": "processing"})

    async def run():
        task = asyncio.create_task(asyncio.Event().wait())
        monkeypatch.setitem(generation_tasks._tasks, job, task)
        try:
            assert await recover_stale_generations(storage) == 0
            assert read(storage, job)["status"] == "processing"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        # Once the worker has actually stopped, normal recovery still applies.
        assert await recover_stale_generations(storage) == 1
        assert read(storage, job)["status"] == "failed"

    asyncio.run(run())


def test_shutdown_waits_for_publication_and_isolates_cancelled_jobs(monkeypatch):
    from src.utils import generation_tasks

    async def exercise():
        published = asyncio.Event()
        job = asyncio.create_task(published.wait())
        cancelled = asyncio.create_task(asyncio.sleep(60))
        monkeypatch.setattr(generation_tasks, "_tasks", {"build": job, "cancel": cancelled})
        shutdown = asyncio.create_task(generation_tasks.drain_generation_tasks())
        await asyncio.sleep(0)
        cancelled.cancel()
        await asyncio.sleep(0)
        assert not shutdown.done()
        published.set()
        await asyncio.wait_for(shutdown, timeout=1)
        assert job.result() and cancelled.cancelled()
        await generation_tasks.drain_generation_tasks()

    asyncio.run(exercise())


def test_shutdown_deadline_does_not_cancel_or_mark_jobs_failed(monkeypatch, caplog):
    from src.utils import generation_tasks

    async def exercise():
        job = asyncio.create_task(asyncio.sleep(60))
        monkeypatch.setattr(generation_tasks, "_tasks", {"build": job})
        await generation_tasks.drain_generation_tasks(timeout=0)
        assert not job.done() and "1 unfinished generations" in caplog.text
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)

    asyncio.run(exercise())


def test_retiring_server_keeps_health_checks_alive_until_publication(monkeypatch):
    import httpx
    from fastapi import FastAPI
    from src.server import BuildServer
    from src.utils import generation_tasks

    async def exercise():
        app = FastAPI()
        started, accepted, published = asyncio.Event(), asyncio.Event(), asyncio.Event()
        jobs = {}
        monkeypatch.setattr(generation_tasks, "_tasks", jobs)

        @app.post("/build")
        async def build():
            started.set()
            await accepted.wait()
            jobs["build"] = asyncio.create_task(published.wait())

        server = BuildServer(app, host="127.0.0.1", port=0)
        assert not server.config.proxy_headers
        serving = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if serving.done():
                    await serving
                    pytest.fail("Server exited before startup")
                await asyncio.sleep(0.01)
            port = server.servers[0].sockets[0].getsockname()[1]
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                request = asyncio.create_task(client.post("/build"))
                await started.wait()
                server.should_exit = True
                while not server.retiring:
                    await asyncio.sleep(0.01)
                assert (await client.post("/build")).status_code == 503
                accepted.set()
                assert (await request).status_code == 200
                for _ in range(3):
                    assert (await client.get("/", headers={"Connection": "close"})).status_code == 200
                assert not serving.done()
                published.set()
                await serving
                assert jobs["build"].result()
        finally:
            server.should_exit = True
            accepted.set()
            published.set()
            await serving

    asyncio.run(asyncio.wait_for(exercise(), timeout=10))
