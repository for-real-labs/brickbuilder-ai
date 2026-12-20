import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pgserver
import psycopg
import pytest
from fastapi import HTTPException

from src.requests import generationEmail as endpoint
from src.utils import generation_email as mail


@pytest.fixture
def email_config(monkeypatch):
    monkeypatch.setenv('GENERATION_NOTIFICATION_FROM', 'BrickBuilder <no-reply@info.brickbuilder.ai>')
    monkeypatch.setenv('RESEND_API_KEY', 'test-only-key')
    monkeypatch.setenv('GENERATION_NOTIFICATION_ORIGIN', 'https://brickbuilder.ai')


@pytest.mark.parametrize('authenticated', [True, False])
def test_owner_enrollment_uses_account_email_or_guest_contact(monkeypatch, email_config, authenticated):
    profile_id = str(uuid4())
    row = {'id': str(uuid4()), 'status': 'processing', 'user_id': 'owner',
           'user_type': 'authenticated' if authenticated else 'anonymous'}
    client = Mock()
    def rpc(name, params):
        if name == 'subscribe_generation_email':
            row['notification_email'] = params['p_email']
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=True))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=None))
    client.rpc.side_effect = rpc
    client.auth.admin.create_user.return_value = SimpleNamespace(user=SimpleNamespace(id=profile_id))
    storage = SimpleNamespace(client=client, get_generation=AsyncMock(side_effect=lambda _: row))
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    auth = {'user_id': 'owner', 'authenticated': authenticated, 'user_email': 'account@example.com'}
    result = asyncio.run(endpoint.save_notification_email(row['id'], endpoint.NotificationEmailRequest(email='guest@example.com'), auth))
    assert result == {'subscribed': True, 'email': 'account@example.com' if authenticated else 'guest@example.com'}
    assert row['notification_email'] == ('account@example.com' if authenticated else 'guest@example.com')
    assert row['user_id'] == 'owner'  # Entering an email never grants/changes ownership.
    if not authenticated:
        client.auth.admin.create_user.assert_called_once_with({'email': 'guest@example.com', 'email_confirm': False})
        client.table.return_value.upsert.assert_called_once_with({'id': profile_id, 'email': 'guest@example.com'}, on_conflict='id', ignore_duplicates=True)
    else:
        client.auth.admin.create_user.assert_not_called()


@pytest.mark.parametrize('authenticated', [True, False])
def test_another_owner_cannot_enroll_or_read_subscription(monkeypatch, email_config, authenticated):
    storage = SimpleNamespace(client=Mock(), get_generation=AsyncMock(return_value={
        'user_id': 'other', 'user_type': 'authenticated' if authenticated else 'anonymous',
        'status': 'completed', 'is_community': True, 'notification_email': 'private@example.com'}))
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    auth = {'user_id': 'mine', 'authenticated': authenticated}
    for action in [endpoint.notification_status('id', auth), endpoint.save_notification_email('id', endpoint.NotificationEmailRequest(email='guest@example.com'), auth)]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(action)
        assert error.value.status_code == 404
    storage.client.rpc.assert_not_called()


def test_subscription_storage_failure_returns_a_retryable_error(monkeypatch, email_config):
    client = Mock()
    client.rpc.return_value.execute.side_effect = RuntimeError('private database error')
    monkeypatch.setattr(endpoint, 'generation_storage', SimpleNamespace(client=client,
        get_generation=AsyncMock(return_value={'user_id': 'owner', 'user_type': 'authenticated', 'status': 'processing'})))
    with pytest.raises(HTTPException) as error:
        asyncio.run(endpoint.save_notification_email('id', endpoint.NotificationEmailRequest(),
            {'user_id': 'owner', 'authenticated': True, 'user_email': 'account@example.com'}))
    assert error.value.status_code == 503
    assert error.value.detail == 'Could not save your notification. Please try again.'


@pytest.mark.parametrize('email', [None, 'saved@example.com'])
def test_owner_can_restore_the_actual_notification_recipient(monkeypatch, email):
    storage = SimpleNamespace(get_generation=AsyncMock(return_value={
        'user_id': 'mine', 'user_type': 'anonymous', 'notification_email': email}))
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    assert asyncio.run(endpoint.notification_status('id', {'user_id': 'mine'})) == {
        'subscribed': bool(email), 'email': email}


@pytest.mark.parametrize('status,expected', [(200,'sent'),(429,'pending'),(500,'pending'),(422,'failed')])
def test_durable_delivery_escapes_title_and_retries_only_transient_errors(email_config, status, expected):
    row={'generation_id': str(uuid4()), 'email':'delivered@resend.dev', 'origin':'https://brickbuilder.ai', 'title':'Ship <script>\nRed roof', 'attempts':1, 'lease_id':str(uuid4())}
    client=Mock()
    client.rpc.return_value.execute.return_value=SimpleNamespace(data=[row])
    seen=[]
    def respond(request):
        seen.append(request)
        return httpx.Response(status,json={'id':'resend-message'} if status==200 else {'error':'failure'})
    asyncio.run(mail.deliver_one(client,httpx.MockTransport(respond)))
    client.table.return_value.update.assert_called_once()
    update=client.table.return_value.update.call_args.args[0]
    assert update['state']==expected
    assert seen[0].headers['idempotency-key']=='generation-ready/'+row['generation_id']
    payload=mail.email_payload(row)
    assert '\n' not in payload['subject']
    assert '&lt;script&gt;' in payload['html']
    assert '<script>' not in payload['html']
    assert f"id={row['generation_id']}" in payload['text']
    assert 'exact=1' in payload['text']


def test_local_preview_does_not_deliver_shared_database_mail(monkeypatch,email_config):
    monkeypatch.delenv('RAILWAY_ENVIRONMENT_NAME',raising=False)
    monkeypatch.delenv('GENERATION_NOTIFICATION_WORKER',raising=False)
    assert mail.start_email_worker(Mock()) is None


@pytest.mark.parametrize(
    "environment", ["brickbuilder-ai-pr-244", "preview", "development"]
)
def test_railway_previews_do_not_poll_or_deliver_production_mail(
    monkeypatch, email_config, environment
):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", environment)
    monkeypatch.setenv(
        "GENERATION_NOTIFICATION_WORKER", "true"
    )  # inherited from production
    assert mail.start_email_worker(Mock()) is None


@pytest.mark.parametrize("environment", ["production", "staging"])
def test_persistent_environments_keep_the_completion_worker(
    monkeypatch, email_config, environment
):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", environment)
    monkeypatch.delenv("GENERATION_NOTIFICATION_WORKER", raising=False)

    async def run():
        worker = mail.start_email_worker(Mock())
        assert worker is not None
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)

    asyncio.run(run())


@pytest.mark.parametrize('preview', [None, '', 'javascript:alert(1)', 'http://example.com/model.png', 'https://[invalid'])
def test_missing_or_unsafe_preview_keeps_completion_link(email_config, preview):
    payload = mail.email_payload({'generation_id': str(uuid4()), 'email': 'delivered@resend.dev',
                                 'origin': 'https://brickbuilder.ai', 'title': 'Pirate ship',
                                 'preview_image_url': preview})
    assert '<img' not in payload['html']
    assert 'See your model' in payload['html']


def test_preview_is_responsive_escaped_and_links_to_exact_generation(email_config):
    id = str(uuid4())
    payload = mail.email_payload({'generation_id': id, 'email': 'delivered@resend.dev',
                                 'origin': 'https://brickbuilder.ai', 'title': 'Ship "Red" <roof>',
                                 'preview_image_url': 'https://example.com/model.png?size=560&view="front"'})
    assert '<img src="https://example.com/model.png?size=560&amp;view=&quot;front&quot;"' in payload['html']
    assert 'alt="Preview of Ship &quot;Red&quot; &lt;roof&gt;"' in payload['html']
    assert 'max-width:560px;height:auto' in payload['html']
    assert payload['html'].count(f'id={id}&amp;exact=1') == 2
    assert f'https://brickbuilder.ai/?id={id}&exact=1' in payload['text']
    assert payload['html'].count(f'https://brickbuilder.ai/?id={id}&amp;exact=1') == 2
    assert '/generated-model' not in payload['html']


def test_completion_email_has_order_branding_support_and_plain_text(email_config):
    payload = mail.email_payload({'generation_id': str(uuid4()), 'email': 'delivered@resend.dev',
                                 'origin': 'https://brickbuilder.ai', 'title': 'Orange Tabby Cat'})
    assert '<html lang="en">' in payload['html']
    assert 'name="viewport"' in payload['html']
    assert '>BRICK</span><span style="color:#1e293b;">BUILDER</span>' in payload['html']
    assert 'background-color:#ef4444;color:#ffffff' in payload['html']
    assert 'mailto:support@brickbuilder.ai' in payload['html']
    assert 'You asked us to let you know when this model was ready.' in payload['html']
    assert 'Happy building!' in payload['text']
    assert 'support@brickbuilder.ai' in payload['text']
    assert payload['subject'] == 'Orange Tabby Cat is ready!'
    assert payload['reply_to'] == 'support@brickbuilder.ai'


def test_database_completion_race_privacy_unlimited_notifications_and_lease_recovery(tmp_path):
    server=pgserver.get_server(tmp_path/'mail-db',cleanup_mode='delete')
    try:
        with psycopg.connect(server.get_uri(),autocommit=True) as db:
            for role in ['anon','authenticated','service_role']:
                db.execute(f'CREATE ROLE {role}')
            db.execute('CREATE SCHEMA auth; CREATE TABLE auth.users(id uuid,email text)')
            db.execute("CREATE TABLE public.generations(id uuid PRIMARY KEY,user_id text,status text,name text,preview_image_url text,updated_at timestamptz DEFAULT now())")
            db.execute('GRANT SELECT,INSERT,UPDATE ON public.generations TO anon,authenticated')
            # Supabase grants new functions explicitly to API roles by default.
            db.execute('ALTER DEFAULT PRIVILEGES GRANT EXECUTE ON FUNCTIONS TO anon,authenticated')
            db.execute((Path(__file__).resolve().parents[2]/'supabase/migrations/20261005010000_generation_notification_email.sql').read_text())
            db.execute((Path(__file__).resolve().parents[2]/'supabase/migrations/20261005140000_generation_email_preview.sql').read_text())
            db.execute((Path(__file__).resolve().parents[2]/'supabase/migrations/20261009223807_unlimited_generation_notifications.sql').read_text())
            id=uuid4()
            db.execute("INSERT INTO generations(id,user_id,status,name) VALUES (%s,'owner','processing','Pirate ship')",(id,))
            assert db.execute("SELECT subscribe_generation_email(%s,'guest@example.com','https://brickbuilder.ai')",(id,)).fetchone()[0]
            assert db.execute('SELECT count(*) FROM generation_email_outbox').fetchone()[0]==0
            db.execute("UPDATE generations SET status='completed' WHERE id=%s",(id,))
            db.execute("UPDATE generations SET status='completed' WHERE id=%s",(id,))
            assert db.execute('SELECT count(*) FROM generation_email_outbox').fetchone()[0]==1
            # Concurrent/repeated clicks cannot change the recipient or send twice.
            db.execute("SELECT subscribe_generation_email(%s,'other@example.com','https://brickbuilder.ai')",(id,))
            assert db.execute('SELECT notification_email FROM generations').fetchone()[0]=='guest@example.com'
            assert db.execute("SELECT count(*) FROM claim_generation_email('other-origin')").fetchone()[0]==0
            # The preview can arrive after completion, before the first worker claim.
            db.execute("UPDATE generations SET preview_image_url='https://example.com/finished.png' WHERE id=%s",(id,))
            claimed=db.execute("SELECT attempts,preview_image_url FROM claim_generation_email('https://brickbuilder.ai')").fetchone()
            assert claimed==(1,'https://example.com/finished.png')
            assert db.execute("SELECT count(*) FROM claim_generation_email('https://brickbuilder.ai')").fetchone()[0]==0
            db.execute("UPDATE generation_email_outbox SET available_at=now()-interval '1 minute'")
            db.execute("UPDATE generations SET preview_image_url='https://example.com/edited.png' WHERE id=%s",(id,))
            assert db.execute("SELECT attempts,preview_image_url FROM claim_generation_email('https://brickbuilder.ai')").fetchone()==(2,'https://example.com/finished.png')
            for status in ['completed','cancelled','failed']:
                next_id=uuid4()
                db.execute('INSERT INTO generations(id,user_id,status,name) VALUES (%s,%s,%s,%s)',(next_id,'owner',status,'Other model'))
                db.execute("SELECT subscribe_generation_email(%s,'guest@example.com','https://brickbuilder.ai')",(next_id,))
            assert db.execute('SELECT count(*) FROM generation_email_outbox').fetchone()[0]==2
            third=uuid4()
            db.execute("INSERT INTO generations(id,status) VALUES (%s,'processing')",(third,))
            db.execute("SELECT subscribe_generation_email(%s,'guest@example.com','https://brickbuilder.ai')",(third,))
            fourth=uuid4()
            db.execute("INSERT INTO generations(id,status) VALUES (%s,'processing')",(fourth,))
            assert db.execute("SELECT subscribe_generation_email(%s,'guest@example.com','https://brickbuilder.ai')",(fourth,)).fetchone()[0]
            # Many builds can subscribe on the same day; each completed build
            # gets one outbox row even when its owner clicks repeatedly.
            for _ in range(10):
                next_id=uuid4()
                db.execute("INSERT INTO generations(id,status) VALUES (%s,'completed')",(next_id,))
                for _ in range(2):
                    assert db.execute("SELECT subscribe_generation_email(%s,'guest@example.com','https://brickbuilder.ai')",(next_id,)).fetchone()[0]
            assert db.execute('SELECT count(*) FROM generation_email_outbox').fetchone()[0]==12
            db.execute("UPDATE generation_email_outbox SET first_attempt_at=now()-interval '21 hours',available_at=now()-interval '1 minute' WHERE generation_id=%s",(id,))
            db.execute("SELECT count(*) FROM claim_generation_email('https://brickbuilder.ai')")
            assert db.execute('SELECT state FROM generation_email_outbox WHERE generation_id=%s',(id,)).fetchone()[0]=='failed'
            for role in ['anon','authenticated']:
                db.execute(f'SET ROLE {role}')
                db.execute('SELECT id,status FROM public.generations')
                for sql in ['SELECT notification_email FROM public.generations','SELECT * FROM generation_email_outbox',"SELECT notification_profile_id('guest@example.com')", "SELECT subscribe_generation_email(gen_random_uuid(),'guest@example.com','https://brickbuilder.ai')"]:
                    with pytest.raises(psycopg.errors.InsufficientPrivilege):db.execute(sql)
                db.execute('RESET ROLE')
    finally:server.cleanup()


def test_automatic_registration_is_atomic_and_queues_each_completed_edit(tmp_path):
    server = pgserver.get_server(tmp_path / 'automatic-mail', cleanup_mode='delete')
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            db.execute('CREATE SCHEMA auth; CREATE TABLE auth.users(id uuid,email text,email_confirmed_at timestamptz)')
            db.execute('CREATE TABLE public.generations(id uuid PRIMARY KEY,user_id text,user_type text,status text,name text,endpoint text)')
            for role in ('anon', 'authenticated', 'service_role'):
                db.execute(f'CREATE ROLE {role}')
            migrations = Path(__file__).resolve().parents[2] / 'supabase/migrations'
            db.execute((migrations / '20261005010000_generation_notification_email.sql').read_text())
            db.execute((migrations / '20261102000000_automatic_generation_emails.sql').read_text())
            owner = str(uuid4())
            db.execute("INSERT INTO auth.users VALUES (%s,'owner@example.com',now())", (owner,))
            stale = str(uuid4())
            db.execute("INSERT INTO public.generations(id,user_id,user_type,status,endpoint) VALUES (%s,%s,'authenticated','started','uploadLdraw')", (stale, owner))
            db.execute("UPDATE public.generations SET status='completed' WHERE id=%s", (stale,))
            db.execute((migrations / '20261104020000_generation_email_only_for_ai_builds.sql').read_text())
            assert db.execute("SELECT state FROM public.generation_email_outbox WHERE generation_id=%s", (stale,)).fetchone()[0] == 'failed'
            for endpoint in ('uploadLdraw', 'updateModel', 'resizeModel', 'glbToBricks'):
                job = str(uuid4())
                db.execute("INSERT INTO public.generations(id,user_id,user_type,status,endpoint) VALUES (%s,%s,'authenticated','started',%s)", (job, owner, endpoint))
                assert db.execute('SELECT notification_email FROM public.generations WHERE id=%s', (job,)).fetchone()[0] is None
                assert not db.execute("SELECT subscribe_generation_email(%s,'owner@example.com','https://staging.example')", (job,)).fetchone()[0]
                db.execute("UPDATE public.generations SET status='completed' WHERE id=%s", (job,))
                assert db.execute("SELECT state FROM public.generation_email_outbox WHERE generation_id=%s", (job,)).fetchone() is None
            for title, endpoint in (('Original build', 'textToBricks'), ('Edited build', 'novaToBricks')):
                job = str(uuid4())
                db.execute("INSERT INTO public.generations(id,user_id,user_type,status,name,notification_origin,endpoint) VALUES (%s,%s,'authenticated','started',%s,'https://staging.example',%s)", (job, owner, title, endpoint))
                assert db.execute('SELECT notification_email FROM public.generations WHERE id=%s', (job,)).fetchone()[0] == 'owner@example.com'
                db.execute("UPDATE public.generations SET status='completed' WHERE id=%s", (job,))
                db.execute("UPDATE public.generations SET status='completed' WHERE id=%s", (job,))
            assert db.execute("SELECT count(*) FROM public.generation_email_outbox WHERE email='owner@example.com' AND origin='https://staging.example'").fetchone()[0] == 2
            db.execute("INSERT INTO public.generations(id,user_id,user_type,status) VALUES (%s,%s,'anonymous','started')", (str(uuid4()), owner))
            assert db.execute("SELECT notification_email FROM public.generations WHERE user_type='anonymous'").fetchone()[0] is None
    finally:
        server.cleanup()


def test_validation_review_email_links_to_the_customer_revision_and_copies_support(email_config):
    id, customer_revision = str(uuid4()), str(uuid4())
    row = {'generation_id': id, 'review_revision_id': customer_revision, 'email': 'customer@example.com', 'origin': 'https://brickbuilder.ai',
           'title': 'Brick tower', 'preview_image_url': 'https://example.com/tower.png',
           'validation_review': True, 'attempts': 1, 'lease_id': str(uuid4())}
    client = Mock()
    client.rpc.return_value.execute.return_value = SimpleNamespace(data=[row])

    def respond(request):
        payload = json.loads(request.content)
        assert payload['to'] == ['customer@example.com']
        assert payload['bcc'] == ['support@brickbuilder.ai']
        assert payload['subject'] == 'Brick tower passed validation'
        assert 'https://example.com/tower.png' in payload['html']
        assert payload['html'].count(f'https://brickbuilder.ai/?id={customer_revision}&amp;exact=1') == 2
        assert 'The BrickBuilder AI team reviewed your draft.' in payload['text']
        assert 'You asked us' not in payload['html']
        assert request.headers['idempotency-key'] == 'validation-review/' + id
        return httpx.Response(200, json={'id': 'review-receipt'})

    assert asyncio.run(mail.deliver_one(client, httpx.MockTransport(respond)))
    assert client.table.return_value.update.call_args.args[0]['state'] == 'sent'


def test_validation_review_queues_email_and_appends_one_customer_revision_atomically(tmp_path):
    migrations = Path(__file__).resolve().parents[2] / 'supabase/migrations'
    server = pgserver.get_server(tmp_path / 'review-mail-db', cleanup_mode='delete')
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as db:
            for role in ['anon', 'authenticated', 'service_role']:
                db.execute(f'CREATE ROLE {role}')
            db.execute("""create schema auth;
                create table auth.users(id uuid primary key, email text, email_confirmed_at timestamptz, is_anonymous boolean);
                create table public.generations(id uuid primary key, generation_id uuid, user_id text, user_type text,
                  status text, endpoint text, name text, preview_image_url text, deleted_at timestamptz,
                  version integer, saved_from_id uuid, notification_seen boolean, billing_policy_version integer,
                  billing_livemode boolean, prompt text, detail_level real, mode text, max_parts integer,
                  max_parts_configured boolean, model_used_3d text, input_type text, input_format text,
                  entry_page text, ldr_url text, mpd_url text, parts_list_csv_url text, brick_count integer,
                  admin_validation boolean default false, validation_source_id uuid)""")
            for migration in ('20261005010000_generation_notification_email.sql',
                              '20261005140000_generation_email_preview.sql', '20261220180000_validation_review_email.sql'):
                db.execute((migrations / migration).read_text())

            guard = (migrations / '20261130010000_save_model_to_profile.sql').read_text()
            db.execute(guard[guard.index('create function public.guard_saved_generation'):
                             guard.index('create or replace function public.enforce_generation_daily_limit')])
            versions = (migrations / '20261118020000_delete_generation_revision.sql').read_text()
            db.execute(versions[versions.index('create or replace view public.latest_generations'):
                                versions.index('create function public.delete_generation_revision')])
            db.execute("create trigger generations_assign_version before insert on public.generations "
                       "for each row execute function public.assign_generation_version()")
            db.execute((migrations / '20261220183000_validation_review_profile.sql').read_text())

            admin, customer, draft, previous, result, own_draft, own_result, later = [uuid4() for _ in range(8)]
            db.execute("""insert into auth.users values
                (%s,'jakejohnson3700@gmail.com',now(),false), (%s,'customer@example.com',now(),false)""", (admin, customer))
            db.execute("""insert into generations(id,user_id,user_type,status,endpoint,name,preview_image_url,
                                                admin_validation,validation_source_id)
                values (%s,%s,'authenticated','failed','pipModelCall','Draft',null,false,null),
                       (%s,%s,'authenticated','failed','pipModelCall','First try',null,true,%s),
                       (%s,%s,'authenticated','completed','pipModelCall','Brick tower',null,true,%s),
                       (%s,%s,'authenticated','failed','pipModelCall','Own draft',null,false,null),
                       (%s,%s,'authenticated','completed','pipModelCall','Own result',null,true,%s)""",
                       (draft, str(customer), previous, str(admin), draft, result, str(admin), previous,
                        own_draft, str(admin), own_result, str(admin), own_draft))

            def review(job, operator, queue=False):
                return db.execute("select validation_review_email(%s,%s,'https://brickbuilder.ai',%s)",
                                  (job, operator, queue)).fetchone()[0]

            db.execute("update generations set ldr_url='https://example.com/model.ldr' where id in (%s,%s)", (result, own_result))
            db.execute("insert into generations(id,generation_id,user_id,user_type,status,endpoint)"
                       " values (%s,%s,%s,'authenticated','completed','updateModel')", (later, draft, str(customer)))
            assert review(result, customer, True) is None
            assert review(previous, admin, True) is None
            assert review(own_result, admin, True) is None
            assert review(result, admin) == 'ready'
            assert review(result, admin, True) == 'preview_missing'
            assert db.execute('select count(*) from generation_email_outbox').fetchone() == (0,)

            db.execute("update generations set preview_image_url='https://example.com/tower.png' where id=%s", (result,))
            with pytest.raises(psycopg.errors.RaiseException, match='BB_SAVED_SOURCE_FORBIDDEN'):
                db.execute("insert into generations(id,generation_id,saved_from_id,user_id,user_type,status,endpoint)"
                           " values (%s,%s,%s,%s,'authenticated','completed','updateModel')",
                           (uuid4(), draft, result, str(customer)))
            with db.transaction(force_rollback=True):
                assert review(result, admin, True) == 'pending'
                assert db.execute('select count(*) from generation_email_outbox').fetchone() == (1,)
            assert db.execute('select count(*) from generation_email_outbox').fetchone() == (0,)
            assert db.execute("select id from latest_generations where generation_id=%s", (draft,)).fetchone() == (later,)
            assert review(result, admin, True) == 'pending'
            assert review(result, admin, True) == 'pending'
            revision = db.execute("select review_revision_id from generation_email_outbox").fetchone()[0]
            latest = db.execute("""select id, version, endpoint, mode, saved_from_id, ldr_url, name, validation_source_id
                from latest_generations where generation_id=%s and user_id=%s""", (draft, str(customer))).fetchone()
            assert latest == (revision, 3, 'pipModelCall', 'all_parts', result, 'https://example.com/model.ldr', 'Draft', None)
            assert db.execute("select count(*) from generations where saved_from_id=%s", (result,)).fetchone() == (1,)
            db.execute("update generations set preview_image_url='https://example.com/later.png' where id=%s", (result,))
            assert db.execute("select count(*) from claim_generation_email('https://brickbuilder.ai')").fetchone() == (0,)
            assert db.execute("select count(*) from claim_generation_email_for_delivery('https://brickbuilder.ai',true)").fetchone() == (0,)
            queued = db.execute("""select email,title,preview_image_url,validation_review
                from claim_generation_email_for_delivery('https://brickbuilder.ai',true,true)""").fetchall()
            assert queued == [('customer@example.com', 'Draft', 'https://example.com/tower.png', True)]
            assert review(result, admin, True) == 'pending'
            db.execute("update generation_email_outbox set state='sent'")
            assert review(result, admin, True) == 'sent'

            guest_draft, guest_result = uuid4(), uuid4()
            db.execute("insert into generations(id,user_id,user_type,status,endpoint,notification_email)"
                       " values (%s,'guest-session','anonymous','failed','pipModelCall','guest@example.com')", (guest_draft,))
            db.execute("""insert into generations(id,user_id,user_type,status,endpoint,preview_image_url,ldr_url,
                                                admin_validation,validation_source_id)
                values (%s,%s,'authenticated','completed','pipModelCall','https://example.com/guest.png',
                        'https://example.com/guest.ldr',true,%s)""", (guest_result, str(admin), guest_draft))
            assert review(guest_result, admin, True) == 'pending'
            assert db.execute("select review_revision_id from generation_email_outbox where generation_id=%s",
                              (guest_result,)).fetchone() == (guest_result,)
            assert db.execute("select count(*) from generations where generation_id=%s", (guest_draft,)).fetchone() == (1,)

            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute('set local role authenticated')
                    review(result, admin, True)
    finally:
        server.cleanup()


def test_validation_review_endpoint_prepares_a_missing_preview_and_does_not_accept_a_recipient(monkeypatch, email_config):
    from src.requests import validationReviewEmail as review

    id, admin = str(uuid4()), str(uuid4())
    row = {'id': id, 'status': 'completed', 'admin_validation': True,
           'user_type': 'authenticated', 'user_id': admin}
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=row), client=Mock(), ensure_generation_preview=AsyncMock())
    rpc = storage.client.rpc
    rpc.return_value.execute.side_effect = [SimpleNamespace(data=state) for state in ('ready', 'preview_missing', 'pending')]
    monkeypatch.setattr(review, 'generation_storage', storage)
    admin_auth = {'authenticated': True, 'user_id': admin, 'user_email': 'jakejohnson3700@gmail.com'}
    with pytest.raises(HTTPException) as denied:
        asyncio.run(review.validation_review_email(id, {**admin_auth, 'user_email': 'customer@example.com'}, queue=True))
    assert denied.value.status_code == 404
    rpc.assert_not_called()
    assert asyncio.run(review.validation_review_email(id, admin_auth, queue=True)) == {'status': 'pending'}
    storage.ensure_generation_preview.assert_awaited_once_with(row)
    assert [call.args[1] for call in rpc.call_args_list] == [
        {'p_id': id, 'p_admin_id': admin, 'p_origin': 'https://brickbuilder.ai', 'p_queue': queue}
        for queue in (False, True, True)
    ]
