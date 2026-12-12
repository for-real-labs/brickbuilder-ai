"""Local development uses JSONB tables and must match hosted version behavior."""
import asyncio
from uuid import uuid4

import pgserver
import psycopg
import pytest

from src.utils.local_db import LocalSupabaseClient, _create_schema
from src.utils.generation_storage import GenerationStorage
from src.requests import restoreGeneration as restore


@pytest.fixture(scope="module")
def local_server(tmp_path_factory):
    instance = pgserver.get_server(tmp_path_factory.mktemp("local-versions"), cleanup_mode="delete")
    yield instance
    instance.cleanup()


@pytest.fixture
def local_db(local_server, tmp_path):
    with psycopg.connect(local_server.get_uri(), autocommit=True) as conn:
        conn.execute('DROP TABLE IF EXISTS generations CASCADE; DROP TABLE IF EXISTS generation_daily_usage; DROP TABLE IF EXISTS generation_daily_limit_overrides')
        _create_schema(conn)
        # Version-history fixtures intentionally contain more than one day's free quota.
        conn.execute("INSERT INTO generation_daily_limit_overrides(user_id,user_type,daily_limit,unlimited) VALUES ('account','authenticated',10,true)")
        yield conn, LocalSupabaseClient(conn, tmp_path, 'http://localhost:8002')


def save(client, *, id=None, model_id=None, legacy_parent=None, owner='account', date='2026-10-01', image=None):
    return client.table('generations').insert({
        'id': id or str(uuid4()), 'generation_id': model_id, 'source_generation_id': legacy_parent, 'user_id': owner,
        'user_type': 'authenticated', 'status': 'completed', 'created_at': date,
        'processed_image_url': image,
    }).execute().data[0]


def test_embedded_generations_share_versions_and_latest_dashboard_queries(local_db):
    _conn, client = local_db
    root = save(client, image='same')
    independent = save(client, image='same')
    for version in range(2, 13):
        latest = save(client, model_id=root['id'])
        assert latest['generation_id'] == root['id'] and latest['version'] == version
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = client
    history = asyncio.run(storage.get_generation_versions(root['id'], 'account', 'authenticated'))
    assert [row['version'] for row in history] == list(range(12, 0, -1))
    assert all('source_generation_id' not in row for row in history)
    assert asyncio.run(storage.count_user_generations('account', 'authenticated')) == 2
    dashboard = asyncio.run(storage.get_user_generations('account', 'authenticated'))
    assert {row['id'] for row in dashboard} == {latest['id'], independent['id']}
    assert [row['version'] for row in client.table('generations').select('*')
            .eq('generation_id', root['id']).gt('version', 9).order('version', desc=True).execute().data] == [12, 11, 10]
    with pytest.raises(psycopg.errors.RaiseException):
        save(client, model_id=root['id'], owner='other')


def test_local_guest_can_restore_after_using_build_allowance(local_db, monkeypatch):
    _conn, client = local_db
    model_id = str(uuid4())
    for index in range(3):
        client.table('generations').insert({
            'id': model_id if index == 0 else str(uuid4()), 'generation_id': model_id,
            'user_id': 'guest_test', 'user_type': 'anonymous', 'guest_ip_hash': 'ip_v1_' + 'a' * 64,
            'status': 'completed', 'endpoint': 'llmToBricks', 'ldr_url': f'artifact-{index}',
        }).execute()

    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = client
    monkeypatch.setattr(restore, 'generation_storage', storage)
    request = restore.RestoreGenerationRequest(request_id=uuid4())
    result = asyncio.run(restore.restore_generation(model_id, request, {'user_id': 'guest_test'}))
    restored = asyncio.run(storage.get_generation(result.generation_id))
    assert (restored['version'], restored['endpoint'], restored['ldr_url']) == (4, 'llmToBricks', 'artifact-0')
    assert restored['restored_from_id'] == model_id
    assert asyncio.run(restore.restore_generation(model_id, request, {'user_id': 'guest_test'})) == result
    assert len(asyncio.run(storage.get_generation_versions(model_id, 'guest_test', 'anonymous'))) == 4


def test_embedded_schema_backfills_explicit_parent_prompt_and_image_free_edits(local_db):
    conn, client = local_db
    conn.execute('DROP TRIGGER generations_assign_local_version ON generations')
    root = save(client, image='same', date='2026-09-01')
    independent = save(client, image='same', date='2026-09-02')
    manual = save(client, date='2026-09-03')
    client.table('generations').update({'prompt': f"Updated model from {root['id']}", 'endpoint': 'updateModel', 'processed_image_url': 'same'}).eq('id', manual['id']).execute()
    llm = save(client, legacy_parent=manual['id'], date='2026-09-04')
    _create_schema(conn)
    rows = client.table('generations').select('*').eq('generation_id', root['id']).order('version').execute().data
    assert [row['id'] for row in rows] == [root['id'], manual['id'], llm['id']]
    assert [row['version'] for row in rows] == [1, 2, 3]
    assert client.table('generations').select('*').eq('id', independent['id']).execute().data[0]['version'] == 1
    assert all('source_generation_id' not in row for row in client.table('generations').select('*').execute().data)
    _create_schema(conn)  # reinitializing must preserve assigned versions
    assert save(client, model_id=root['id'])['version'] == 4


def test_embedded_dashboard_orders_by_time_then_id_after_selecting_latest(local_db):
    _conn, client = local_db
    save(client, id='ffffffff-ffff-ffff-ffff-ffffffffffff', date='2026-09-01')
    newer = save(client, id='00000000-0000-0000-0000-000000000000', date='2026-10-01')
    # Make the older ID sort after the newer ID, so ordering solely by ID fails.
    rows = client.table('latest_generations').select('*').order('created_at', desc=True).order('id', desc=True).execute().data
    assert rows[0]['id'] == newer['id']


def test_previous_completed_revision_skips_cancelled_failed_active_and_other_models(local_db):
    _conn, client = local_db
    root = save(client)
    completed = save(client, model_id=root['id'])
    for status in ['failed', 'cancelled', 'processing']:
        row = save(client, model_id=root['id'])
        client.table('generations').update({'status': status}).eq('id', row['id']).execute()
    current = save(client, model_id=root['id'])
    save(client)  # unrelated completed model must not be the fallback
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = client
    assert asyncio.run(storage.get_previous_completed_generation(current))['id'] == completed['id']
    assert asyncio.run(storage.get_previous_completed_generation(root)) is None


def test_local_completion_duration_is_saved_and_not_changed_by_later_metadata_or_resize(local_db):
    from datetime import datetime, timezone, timedelta
    _conn, client = local_db
    row = client.table('generations').insert({'user_id': 'owner', 'user_type': 'authenticated', 'status': 'processing',
        'created_at': (datetime.now(timezone.utc) - timedelta(seconds=90)).isoformat()}).execute().data[0]
    assert row.get('generation_duration_seconds') is None
    completed = client.table('generations').update({'status': 'completed'}).eq('id', row['id']).execute().data[0]
    duration = completed['generation_duration_seconds']
    assert 90 <= duration < 95
    client.table('generations').update({'status': 'resizing', 'example_edit_prompt': 'Make it blue'}).eq('id', row['id']).execute()
    resumed = client.table('generations').update({'status': 'completed'}).eq('id', row['id']).execute().data[0]
    assert resumed['generation_duration_seconds'] == duration


def test_local_minifig_paid_order_receipt_and_replay(local_db):
    _, client = local_db
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = client
    order = dict(generation_id=None, amount_paid=3000, stripe_session_id=str(uuid4()),
                 shipping_info={"product": "custom_minifig", "buyer_guest_id": "minifig-owner"})
    order_id = asyncio.run(storage.update_payment_status(**order))
    assert isinstance(order_id, int)
    assert asyncio.run(storage.update_payment_status(**order)) is None
    history = asyncio.run(storage.get_user_orders({"user_id": "minifig-owner"}))
    assert history[0]["id"] == order_id and history[0]["generation_id"] is None
