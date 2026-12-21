import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import httpx
import pgserver
import psycopg
import pytest
import stripe

from src.requests import stripeWebhook as webhook
from src.utils import mypostcard, owner_alerts as alerts

MIGRATIONS = Path(__file__).resolve().parents[2] / 'supabase/migrations'


def test_failure_transitions_and_delivery_leases(tmp_path):
    server = pgserver.get_server(tmp_path / 'postgres', cleanup_mode='delete')
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            for role in ('anon', 'authenticated', 'service_role'):
                db.execute(f'create role {role}')
            db.execute('create table generations(id uuid primary key, status text, billing_livemode boolean default true)')
            db.execute('create table orders(id int primary key, cancelled boolean, fulfilled boolean)')
            db.execute((MIGRATIONS / '20261130020000_mypostcard_orders.sql').read_text())
            db.execute((MIGRATIONS / '20261130030000_owner_failure_alerts.sql').read_text())
            db.execute((MIGRATIONS / '20261220002001_pip_alert_attachments.sql').read_text())
            generation = uuid4()
            db.execute("insert into generations values (%s,'failed')", (generation,))
            db.execute("update generations set status='failed'")
            db.execute("update generations set status='processing'")
            db.execute("update generations set status='failed'")
            db.execute("insert into generations values (%s,'failed',false)", (uuid4(),))
            db.execute("insert into orders(id,postcard_status) values (1,'submitting')")
            db.execute("update orders set postcard_status='review'")
            db.execute("update orders set postcard_status='review'")
            db.execute("update orders set postcard_job_id=123")
            assert db.execute('select postcard_check_at is not null from orders').fetchone() == (True,)
            assert db.execute("select count(*) from owner_failure_alerts").fetchone() == (3,)
            first = db.execute("select incident,lease from claim_owner_failure_alert()").fetchone()
            assert first
            others = {db.execute("select incident from claim_owner_failure_alert()").fetchone()[0] for _ in range(2)}
            assert first[0] not in others and len(others) == 2
            assert not db.execute("select * from claim_owner_failure_alert()").fetchone()
            db.execute("update owner_failure_alerts set available_at=now() where incident=%s", (first[0],))
            again = db.execute("select incident,lease from claim_owner_failure_alert()").fetchone()
            assert first[0] == again[0] and first[1] != again[1]
            assert not db.execute("select has_table_privilege('anon','owner_failure_alerts','select')").fetchone()[0]
            db.execute("update owner_failure_alerts set sent_at=now()")
            db.execute("insert into owner_failure_alerts(incident,subject,detail,attachments) values('preview','Pip suggestions failed','prompt',%s)",
                       (json.dumps([{'filename': 'preview-1.png', 'content': 'AAAA'}]),))
            assert db.execute("select attachments from claim_owner_failure_alert()").fetchone()[0][0]['filename'] == 'preview-1.png'
    finally:
        server.cleanup()


@pytest.mark.parametrize('env', ['production', 'staging'])
def test_alert_falls_back_to_email_only_in_production(monkeypatch, env):
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_NAME', env)
    monkeypatch.setenv('API_MODE', 'production')
    monkeypatch.setattr(alerts.auth, 'supabase_client', None)
    send = AsyncMock()
    monkeypatch.setattr(alerts, 'send', send)
    asyncio.run(alerts.report('Order failed', 'Order 42', 'order/42'))
    assert send.await_count == int(env == 'production')


def test_email_failure_keeps_alert_outstanding(monkeypatch):
    client = MagicMock()
    row = {'incident': 'abc', 'detail': 'Order 42', 'subject': 'Order failed', 'lease': 'lease'}
    execute = AsyncMock(return_value=SimpleNamespace(data=[row]))
    monkeypatch.setattr(alerts, 'execute_query', execute)
    monkeypatch.setattr(alerts, 'send', AsyncMock(side_effect=httpx.ConnectError('unavailable')))
    with pytest.raises(httpx.ConnectError):
        asyncio.run(alerts.deliver_one(client))
    client.table.assert_not_called()
    monkeypatch.setattr(alerts, 'send', AsyncMock())
    assert asyncio.run(alerts.deliver_one(client))
    assert 'sent_at' in client.table.return_value.update.call_args.args[0]


def test_preview_failure_uses_gmail_and_removes_queued_files_only_after_receipt(monkeypatch):
    client, http = MagicMock(), httpx.AsyncClient
    files = [{'filename': 'preview-1.png', 'content': 'AAAA'}]
    row = {'incident': 'ideas/1', 'detail': 'Prompt: tower', 'subject': alerts.PIP_PREVIEW_FAILURE,
           'lease': 'lease', 'attachments': files}
    sent = []
    def capture(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'id': 'receipt'})
    monkeypatch.setenv('RESEND_API_KEY', 'test')
    monkeypatch.setattr(alerts.httpx, 'AsyncClient', lambda **kw: http(transport=httpx.MockTransport(capture)))
    monkeypatch.setattr(alerts, 'execute_query', AsyncMock(return_value=SimpleNamespace(data=[row])))
    assert asyncio.run(alerts.deliver_one(client))
    assert sent[0]['to'] == ['jakejohnson3700@gmail.com']
    assert sent[0]['text'] == 'Prompt: tower' and sent[0]['attachments'] == files
    update = client.table.return_value.update.call_args.args[0]
    assert update['attachments'] is None and 'tower' not in update['detail']
    asyncio.run(alerts.send({'incident': 'build', 'subject': 'Generation failed', 'detail': 'model'}))
    assert sent[1]['to'] == ['jake@brickbuilder.ai'] and 'attachments' not in sent[1]


@pytest.mark.parametrize('kind,live,count', [('payment_intent.payment_failed', True, 1),
    ('charge.failed', True, 1), ('invoice.payment_failed', True, 1),
    ('checkout.session.async_payment_failed', True, 1), ('invoice.payment_failed', False, 0),
    ('invoice.paid', True, 0)])
def test_verified_payment_failure_alert_before_billing_dispatch(monkeypatch, kind, live, count):
    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET', 'test')
    monkeypatch.setenv('STRIPE_SECRET_KEY_LIVE', 'test')
    monkeypatch.setenv('API_MODE', 'local')
    event = stripe.Event.construct_from({'id': 'evt_1', 'type': kind, 'livemode': live,
        'data': {'object': {'id': 'ch_1' if kind == 'charge.failed' else 'pi_1', 'latest_charge': 'ch_1'}}}, None)
    monkeypatch.setattr(stripe.Webhook, 'construct_event', Mock(return_value=event))
    monkeypatch.setattr(stripe.InvoicePayment, 'list_async', AsyncMock(return_value=SimpleNamespace(data=[])))
    monkeypatch.setattr(webhook, 'track_api_call', Mock())
    report = AsyncMock()
    monkeypatch.setattr(alerts, 'report', report)

    async def billing_dispatch(event):
        assert report.await_count == count
        return True

    monkeypatch.setattr(webhook, 'handle_billing_event', billing_dispatch)
    asyncio.run(webhook.stripe_webhook(SimpleNamespace(body=AsyncMock(return_value=b''), headers={}), {}))
    assert report.await_count == count
    if kind in ('charge.failed', 'payment_intent.payment_failed') and live:
        assert report.call_args.args[-1] == 'stripe-charge/ch_1'


def test_postage_monitor_alerts_only_for_matching_problem_jobs(monkeypatch):
    client, http = MagicMock(), AsyncMock()
    for name in ('API_KEY', 'USERNAME', 'PASSWORD'):
        monkeypatch.setenv('MYPOSTCARD_' + name, 'test')
    rows = [{'id': i, 'postcard_job_id': i, 'postcard_available_at': '2026-11-20T00:00:00+00:00'}
            for i in (1, 2, 3)]
    monkeypatch.setattr(mypostcard, 'execute_query', AsyncMock(return_value=SimpleNamespace(data=rows)))
    http.post.return_value = httpx.Response(200, request=httpx.Request('POST', mypostcard.API), json={
        'orders': [{'job_id': 1, 'status': 'success'}, {'job_id': '2', 'status': 'undeliverable'},
                   {'job_id': 9, 'status': 'failed'}]})
    report = AsyncMock()
    monkeypatch.setattr(alerts, 'report', report)
    asyncio.run(mypostcard.check_postage(client, http))
    assert [c.args[-1] for c in report.call_args_list] == ['postcard-status/2/undeliverable', 'postcard-status/3/missing']
    http.post.assert_awaited_once()


@pytest.mark.parametrize('billing_purchase', [True, False])
def test_paid_checkout_failure_alerts_and_preserves_webhook_retry(monkeypatch, billing_purchase):
    from fastapi import HTTPException
    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET', 'test')
    monkeypatch.setenv('API_MODE', 'local')
    event = stripe.Event.construct_from({'id': 'evt_retry', 'type': 'checkout.session.completed',
        'livemode': True, 'data': {'object': {'id': 'cs_1'}}}, None)
    monkeypatch.setattr(stripe.Webhook, 'construct_event', Mock(return_value=event))
    failure = HTTPException(503, 'Could not record purchase')
    monkeypatch.setattr(webhook, 'handle_billing_event', AsyncMock(
        side_effect=failure if billing_purchase else None, return_value=False))
    monkeypatch.setattr(webhook, 'handle_checkout_session_completed', AsyncMock(side_effect=failure))
    monkeypatch.setattr(webhook, 'track_api_call', Mock())
    report = AsyncMock()
    monkeypatch.setattr(alerts, 'report', report)
    with pytest.raises(HTTPException) as error:
        asyncio.run(webhook.stripe_webhook(SimpleNamespace(body=AsyncMock(return_value=b''), headers={}), {}))
    assert error.value.status_code == 503
    assert report.call_args.args[-1] == ('billing-processing/evt_retry' if billing_purchase else 'order-processing/cs_1')


def test_customer_notice_runs_after_billing_sync_and_webhook_retries_on_delivery_error(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setenv('API_MODE', 'production')
    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET_LIVE', 'test')
    event = stripe.Event.construct_from({'id': 'evt_failed', 'type': 'invoice.payment_failed',
        'livemode': True, 'data': {'object': {'id': 'in_1'}}}, None)
    monkeypatch.setattr(stripe.Webhook, 'construct_event', Mock(return_value=event))
    monkeypatch.setattr(webhook, 'track_api_call', Mock())
    monkeypatch.setattr(webhook, 'track_error', Mock())
    report = AsyncMock(return_value=True)
    sync = AsyncMock(return_value=True)
    monkeypatch.setattr(alerts, 'report', report)
    monkeypatch.setattr(webhook, 'handle_billing_event', sync)

    async def delivery_error(failed):
        assert failed == event
        report.assert_awaited_once()
        sync.assert_awaited_once_with(event)
        raise RuntimeError('email temporarily unavailable')

    monkeypatch.setattr(webhook.payment_failure_email, 'handle_failure', delivery_error)
    with pytest.raises(HTTPException) as error:
        asyncio.run(webhook.stripe_webhook(SimpleNamespace(body=AsyncMock(return_value=b''), headers={}), {}))
    assert error.value.status_code == 500


def test_validation_failure_queues_one_specific_email_and_exposes_source_in_list(tmp_path):
    server = pgserver.get_server(tmp_path / 'postgres', cleanup_mode='delete')
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            for role in ('authenticated', 'anon', 'service_role'):
                db.execute(f'create role {role}')
            db.execute('create table generations(id uuid primary key, generation_id uuid, user_id text, user_type text, '
                       'version int, deleted_at timestamptz, status text, billing_livemode boolean default true, '
                       'error_message text, updated_at timestamptz)')
            db.execute('create view latest_generations as select id, status from generations')
            db.execute('create table owner_failure_alerts(incident text primary key, subject text, detail text)')
            db.execute((MIGRATIONS / '20261205000000_pip_validation.sql').read_text())
            db.execute((MIGRATIONS / '20261205200000_generation_failure_reasons.sql').read_text())
            db.execute('create trigger failure after insert or update of status on generations '
                       'for each row execute function alert_generation_failure()')
            job, source = uuid4(), uuid4()
            db.execute("insert into generations(id,status,validation_source_id) values (%s,'processing',%s)", (job, source))
            db.execute("select record_generation_failure(%s, 'Unverified draft', 'overlap: deck plates intersect')", (job,))
            assert db.execute('select error_message from generations where id=%s', (job,)).fetchone() == ('Unverified draft',)
            db.execute("update generations set status='failed' where id=%s", (job,))
            assert db.execute('select validation_source_id from latest_generations').fetchone() == (source,)
            [(subject, detail)] = db.execute('select subject,detail from owner_failure_alerts').fetchall()
            assert subject == 'Pip validation failed' and detail.startswith('Reason: overlap: deck plates intersect')
            assert str(job) in detail and str(source) in detail and '24 hours' in detail
            for message in ('Build timed out', None):
                model = uuid4()
                db.execute("insert into generations(id,status,error_message) values (%s,'failed',%s)", (model, message))
                [(detail,)] = db.execute("select detail from owner_failure_alerts where subject='Generation failed' "
                                         "and incident like %s", (f'generation/{model}/%',)).fetchall()
                assert detail.startswith('Reason: ' + (message or 'The worker did not record a cause.'))
                assert str(model) in detail
            assert not db.execute("select has_function_privilege('authenticated', "
                                  "'record_generation_failure(uuid,text,text)', 'execute')").fetchone()[0]
    finally:
        server.cleanup()


def test_failure_email_omits_secrets_from_provider_error_and_keeps_model_link():
    detail = ("Reason: HTTP 403 from https://storage.example/signed?token=hidden "
              "Bearer credential api_key=another-secret sk-test-value\n\nModel: https://brickbuilder.ai/?id=123")
    text = alerts.email_detail({'subject': 'Generation failed', 'detail': detail})
    assert 'HTTP 403' in text and 'https://brickbuilder.ai/?id=123' in text
    assert not any(secret in text for secret in ('hidden', 'credential', 'another-secret', 'sk-test-value'))


def test_validation_status_save_failure_keeps_the_checker_reason_and_validation_subject(monkeypatch):
    from src.utils.generation_storage import GenerationStorage

    storage = object.__new__(GenerationStorage)
    storage.client = MagicMock()
    monkeypatch.setattr('src.utils.generation_storage.execute_query', AsyncMock(side_effect=ConnectionError))
    report = AsyncMock()
    monkeypatch.setattr(alerts, 'report', report)
    asyncio.run(storage.record_failure('job', 'Unverified draft', 'overlap in Deck', validation=True))
    storage.client.rpc.assert_called_once_with('record_generation_failure', {
        'p_id': 'job', 'p_error_message': 'Unverified draft', 'p_reason': 'overlap in Deck'})
    subject, body, incident = report.await_args.args
    assert subject == 'Pip validation failed' and incident == 'generation-status/job'
    assert body.startswith('Reason: overlap in Deck') and 'ConnectionError' in body


def test_offline_generation_failure_still_marks_the_model_failed():
    from src.utils.generation_storage import GenerationStorage
    from src.utils.local_db import LocalSupabaseClient

    storage = object.__new__(GenerationStorage)
    storage.client = Mock(spec=LocalSupabaseClient)
    storage.update_status = AsyncMock()
    asyncio.run(storage.record_failure('job', 'Unverified draft', 'overlap in Deck'))
    storage.update_status.assert_awaited_once_with('job', 'failed', 'Unverified draft')


def test_admin_validation_completion_is_private_and_queued_once(tmp_path):
    server = pgserver.get_server(tmp_path / 'validation-mail-db', cleanup_mode='delete')
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            for role in ('anon', 'authenticated', 'service_role'):
                db.execute(f'create role {role}')
            db.execute("""create schema auth;
                create table auth.users(id uuid primary key, email text, email_confirmed_at timestamptz, is_anonymous boolean);
                create table generations(id uuid primary key, user_id text, user_type text, status text, endpoint text,
                  name text, error_message text, billing_livemode boolean default true, admin_validation boolean default false,
                  validation_source_id uuid, deleted_at timestamptz)""")
            owner_alerts = (MIGRATIONS / '20261130030000_owner_failure_alerts.sql').read_text()
            db.execute(owner_alerts.split('create function public.alert_postcard_review')[0])
            db.execute((MIGRATIONS / '20261005010000_generation_notification_email.sql').read_text())
            db.execute((MIGRATIONS / '20261104020000_generation_email_only_for_ai_builds.sql').read_text())
            pip_mail = (MIGRATIONS / '20261126020000_pip_model_call.sql').read_text()
            db.execute(pip_mail[pip_mail.index('CREATE OR REPLACE FUNCTION public.generation_can_send_ready_email'):])
            draft_emails = (MIGRATIONS / '20261205210000_pip_draft_notifications_and_validation.sql').read_text()
            db.execute(draft_emails[draft_emails.index('alter table public.generation_email_outbox'):
                                     draft_emails.index('-- Refund validation')])
            db.execute((MIGRATIONS / '20261220210000_admin_validation_success_email.sql').read_text())

            admin, customer, source = uuid4(), uuid4(), uuid4()
            db.execute("""insert into auth.users values
                (%s,'jakejohnson3700@gmail.com',now(),false), (%s,'customer@example.com',now(),false)""", (admin, customer))
            db.execute("""insert into generations(id,user_id,user_type,status,endpoint,notification_email)
                values (%s,%s,'authenticated','failed','pipModelCall','customer@example.com')""", (source, str(customer)))

            def complete(owner, admin_validation, live=True, draft=source):
                job = uuid4()
                db.execute("""insert into generations(id,user_id,user_type,status,endpoint,admin_validation,billing_livemode,
                                    validation_source_id,notification_email,notification_origin)
                    values (%s,%s,'authenticated','processing','pipModelCall',%s,%s,%s,'customer@example.com','https://brickbuilder.ai')""",
                           (job, str(owner), admin_validation, live, draft))
                db.execute("update generations set status='completed' where id=%s", (job,))
                return job

            complete(customer, False)
            complete(customer, True)
            complete(admin, True, live=False)
            job = complete(admin, True)
            db.execute("update generations set status='processing' where id=%s", (job,))
            db.execute("update generations set status='completed' where id=%s", (job,))

            assert db.execute('select count(*) from generation_email_outbox').fetchone() == (0,)
            assert db.execute('select subject from claim_owner_failure_alert()').fetchall() == [('Generation failed',)]
            assert db.execute('select count(*) from claim_owner_failure_alert()').fetchone() == (0,)
            delivery = db.execute('select incident, subject, detail from claim_owner_failure_alert(true)').fetchall()
            assert delivery == [(f'validation-success/{job}', 'Pip validation succeeded',
                                 f'Your Pip validation passed. Open the validated model: https://brickbuilder.ai/?id={job}&exact=1')]
            assert db.execute('select count(*) from claim_owner_failure_alert(true)').fetchone() == (0,)
    finally:
        server.cleanup()


def test_validation_success_email_has_only_the_admin_as_recipient(monkeypatch):
    http = httpx.AsyncClient
    sent = []

    def capture(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'id': 'receipt'})

    monkeypatch.setenv('RESEND_API_KEY', 'test')
    monkeypatch.setattr(alerts.httpx, 'AsyncClient', lambda **kw: http(transport=httpx.MockTransport(capture)))
    asyncio.run(alerts.send({'incident': 'validation-success/123', 'subject': alerts.PIP_VALIDATION_SUCCESS,
                             'detail': 'Open the validated model: https://brickbuilder.ai/?id=123&exact=1'}))
    assert sent[0]['to'] == ['jakejohnson3700@gmail.com']
    assert sent[0]['subject'] == 'BrickBuilder: Pip validation succeeded'
    assert 'https://brickbuilder.ai/?id=123&exact=1' in sent[0]['text']
    assert not sent[0].get('cc') and not sent[0].get('bcc')
