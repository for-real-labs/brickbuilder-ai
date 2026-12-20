"""Retry cost controls use the same PostgreSQL admission path as real builds."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from uuid import uuid4

import psycopg
import pytest

from test_billing_credits import db, server, owner, wallet, paid, generate, MIGRATION
from test_guest_credits import migrate as migrate_guest, guest, used, NETWORK
from src.utils.generation_retry_guard import retry_guard_error

RETRY_MIGRATION = MIGRATION.parent / '20261023030000_generation_retry_guard.sql'


def migrate(db):
    migrate_guest(db)
    db.execute(RETRY_MIGRATION.read_text())
    db.execute((MIGRATION.parent / '20261022010000_generation_concurrency_limit_1.sql').read_text())


def finish(db, gid, status='failed'):
    db.execute('UPDATE generations SET status=%s WHERE id=%s', (status, gid))


@pytest.mark.parametrize('plan', ['guest', 'free', 'builder', 'creator', 'master'])
@pytest.mark.parametrize('endpoint', ['llmToBricks', 'novaToBricks'])
def test_five_failures_or_cancellations_pause_every_plan_without_revoking_refunds(db, plan, endpoint):
    migrate(db)
    uid = owner(db)
    if plan not in ('guest', 'free'):
        paid(db, uid, plan=plan, amount={'builder': 500, 'creator': 750, 'master': 1000}[plan])
    allowance = wallet(db, uid)['monthly_remaining']
    build = lambda: guest(db, endpoint) if plan == 'guest' else generate(db, uid, endpoint)
    for status in ['failed', 'cancelled', 'failed', 'cancelled', 'failed']:
        finish(db, build(), status)
    with pytest.raises(psycopg.errors.RaiseException, match=r'BB_GENERATION_RETRY_LIMIT:\d+'):
        build()
    assert wallet(db, uid)['monthly_remaining'] == allowance
    assert used(db) == used(db, 'network:' + NETWORK) == 0
    assert db.execute('SELECT count(*) n FROM generations').fetchone()['n'] == 5
    assert db.execute('SELECT sum(amount) n FROM billing_ai_reservations').fetchone()['n'] == 105


def test_guest_claims_deletion_and_status_replays_do_not_reset_or_extend_the_pause(db):
    migrate(db)
    uid = owner(db)
    for _ in range(5):
        gid = guest(db)
        finish(db, gid)
        for state in ['processing', 'failed', 'cancelled']:
            finish(db, gid, state)
        db.execute("UPDATE generations SET user_id=%s,user_type='authenticated' WHERE id=%s", (uid, gid))
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts').fetchone()['n'] == 15
    timestamps = db.execute('SELECT failed_at FROM generation_retry_attempts ORDER BY failed_at').fetchall()
    db.execute('DELETE FROM generations')
    assert db.execute('SELECT failed_at FROM generation_retry_attempts ORDER BY failed_at').fetchall() == timestamps
    for build in [lambda: generate(db, uid), lambda: guest(db, session='new_browser'),
                  lambda: guest(db, network='ip_v1_' + 'b' * 64)]:
        with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
            build()
    # Failed guest claims still leave all 300 Free credits available.
    assert wallet(db, uid)['monthly_remaining'] == 300


def test_cooldown_uses_the_exact_rolling_window_and_blocked_requests_do_not_extend_it(db):
    migrate(db)
    uid = owner(db)
    ids = [generate(db, uid)]
    finish(db, ids[0])
    for _ in range(4):
        ids.append(generate(db, uid))
        finish(db, ids[-1])
    db.execute("UPDATE generation_retry_attempts SET failed_at=now()-interval '23 hours' WHERE generation_id=%s", (ids[0],))
    expected = db.execute("SELECT ceil(extract(epoch FROM min(failed_at)+interval '24 hours')) n FROM generation_retry_attempts").fetchone()['n']
    for _ in range(2):
        with pytest.raises(psycopg.errors.RaiseException, match=f'BB_GENERATION_RETRY_LIMIT:{expected}'):
            generate(db, uid)
    db.execute("UPDATE generation_retry_attempts SET failed_at=now()-interval '25 hours' WHERE generation_id=%s", (ids[0],))
    gid = generate(db, uid)
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_PENDING'):
        generate(db, uid)
    finish(db, gid, 'completed')
    finish(db, generate(db, uid), 'cancelled')
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, uid)


def test_parallel_browser_identities_cannot_spend_more_than_remaining_retry_slots(db, server):
    migrate(db)
    def attempt(i):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            try:
                return guest(conn, session=f'new_browser_{i}')
            except psycopg.errors.RaiseException as error:
                assert 'BB_GENERATION_RETRY_PENDING' in str(error)
                return None
    with ThreadPoolExecutor(max_workers=12) as pool:
        ids = [gid for gid in pool.map(attempt, range(12)) if gid]
    assert len(ids) == 5
    assert db.execute('SELECT sum(amount) n FROM billing_ai_reservations').fetchone()['n'] == 105
    for gid in ids:
        finish(db, gid)
    assert used(db, 'network:' + NETWORK) == 0
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        guest(db, session='another_browser')


def test_successful_builds_release_slots_and_deleting_running_builds_keeps_a_strike(db):
    migrate(db)
    uid = owner(db)
    for _ in range(8):
        finish(db, generate(db, uid), 'completed')
    for _ in range(5):
        gid = generate(db, uid)
        db.execute('DELETE FROM generations WHERE id=%s', (gid,))
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, uid)
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts WHERE failed_at IS NOT NULL').fetchone()['n'] == 5


def test_personal_keys_and_free_tools_work_during_a_pause_and_never_add_strikes(db):
    migrate(db)
    uid = owner(db)
    for _ in range(5):
        finish(db, generate(db, uid))
    for _ in range(4):
        gid = str(uuid4())
        db.execute("""INSERT INTO generations(id,user_id,user_type,endpoint,status,personal_billing,billing_policy_version)
            VALUES(%s,%s,'authenticated','novaToBricks','started',true,2)""", (gid, uid))
        finish(db, gid, 'cancelled')
    for endpoint in ['resizeModel', 'updateModel', 'uploadLdraw', 'glbToBricks', 'objToBricks']:
        finish(db, generate(db, uid, endpoint))
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts').fetchone()['n'] == 5
    assert wallet(db, uid)['monthly_remaining'] == 300


def test_quota_capacity_and_concurrency_rejections_leave_no_retry_reservation(db):
    migrate(db)
    uid = owner(db)
    db.execute('UPDATE billing_settings SET generation_budget_usd=1')
    with pytest.raises(psycopg.errors.RaiseException, match='BB_AI_CAPACITY'):
        guest(db)
    db.execute('UPDATE billing_settings SET generation_budget_usd=100000')
    db.execute('UPDATE billing_accounts SET monthly_remaining=0 WHERE user_id=%s', (uid,))
    with pytest.raises(psycopg.errors.RaiseException, match='BB_CREDITS_EXHAUSTED'):
        generate(db, uid)
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts').fetchone()['n'] == 0
    guest(db)
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_CONCURRENCY_LIMIT'):
        guest(db)
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts').fetchone()['n'] == 2


def test_upgrade_and_monthly_reset_cannot_bypass_pause_but_live_and_sandbox_are_isolated(db):
    migrate(db)
    uid = owner(db)
    for _ in range(5):
        finish(db, generate(db, uid))
    paid(db, uid)
    db.execute("UPDATE billing_accounts SET period_start=now()-interval '1 month' WHERE user_id=%s", (uid,))
    db.execute('UPDATE billing_settings SET enabled=false')
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, uid)
    generate(db, uid, live=False)


@pytest.mark.parametrize('missing_timestamp', [False, True])
def test_migration_backfills_known_history_and_ledger_is_private(db, missing_timestamp):
    migrate_guest(db)
    uid = owner(db)
    ids = []
    for _ in range(5):
        gid = guest(db)
        finish(db, gid)
        db.execute("UPDATE generations SET user_id=%s,user_type='authenticated' WHERE id=%s", (uid, gid))
        ids.append(gid)
    if missing_timestamp:
        db.execute('UPDATE generations SET created_at=NULL')
    db.execute(RETRY_MIGRATION.read_text())
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts').fetchone()['n'] == 15
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, uid)
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        guest(db, session='new_browser')
    for role in ('anon', 'authenticated'):
        assert not db.execute("SELECT has_table_privilege(%s,'generation_retry_attempts','SELECT,INSERT,UPDATE,DELETE') p", (role,)).fetchone()['p']
        assert not db.execute("SELECT has_function_privilege(%s,'enforce_generation_retry_guard()','EXECUTE') p", (role,)).fetchone()['p']


def test_public_error_exposes_exact_retry_time_without_private_state():
    expected = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=1)
    error = retry_guard_error(ValueError(f'BB_GENERATION_RETRY_LIMIT:{int(expected.timestamp())} private database context'))
    assert error.status_code == 429
    assert parsedate_to_datetime(error.headers['Retry-After']) == expected
    assert '5 failed or canceled attempts within 24 hours' in error.detail
    assert 'Upgrading does not remove this pause.' in error.detail
    assert 'private' not in error.detail
    pending = retry_guard_error(ValueError('BB_GENERATION_RETRY_PENDING'))
    assert pending.status_code == 429 and not pending.headers
    assert retry_guard_error(ValueError('unrelated')) is None


def test_a_cooldown_that_expires_in_transit_does_not_show_an_extra_day_of_waiting():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    expired = int((before - timedelta(minutes=1)).timestamp())
    error = retry_guard_error(ValueError(f'BB_GENERATION_RETRY_LIMIT:{expired}'))
    assert before <= parsedate_to_datetime(error.headers['Retry-After']) <= before + timedelta(seconds=2)


@pytest.mark.parametrize('suffix', ['', ':bad', ':999999999999', ':1'])
def test_malformed_retry_dates_fall_back_to_a_safe_24_hour_message(suffix):
    before = datetime.now(timezone.utc).replace(microsecond=0)
    error = retry_guard_error(ValueError('BB_GENERATION_RETRY_LIMIT' + suffix))
    reset = parsedate_to_datetime(error.headers['Retry-After'])
    assert before + timedelta(hours=24) <= reset <= before + timedelta(hours=24, seconds=2)


def migrate_pip_retry_guard(db):
    migrate(db)
    migrations = MIGRATION.parent
    apple = (migrations / '20261024010000_apple_subscriptions.sql').read_text()
    db.execute(apple.split('CREATE TABLE public.billing_apple_transactions')[0])
    billing = (migrations / '20261126020000_pip_model_call.sql').read_text()
    db.execute(billing.split('CREATE OR REPLACE FUNCTION public.billing_generation_spend')[0])
    cost = (migrations / '20261207010000_voxel_grid_conversion.sql').read_text()
    db.execute(cost.split('CREATE OR REPLACE FUNCTION public.billing_reserve_generation')[0])
    db.execute('ALTER TABLE generations ADD COLUMN validation_source_id uuid')
    validation = (migrations / '20261205210000_pip_draft_notifications_and_validation.sql').read_text()
    db.execute(validation.split('alter table public.generation_email_outbox')[0])
    db.execute((migrations / '20261212230000_pip_validation_per_draft.sql').read_text())


def test_verify_is_once_per_draft_even_during_the_build_cooldown(db):
    migrate_pip_retry_guard(db)
    uid = owner(db)
    drafts = []
    for _ in range(5):
        draft = generate(db, uid, 'pipModelCall')
        finish(db, draft)
        drafts.append(draft)

    def verify(source):
        gid = str(uuid4())
        db.execute("""
            INSERT INTO generations(id,user_id,user_type,endpoint,status,billing_livemode,
                                    billing_policy_version,validation_source_id)
            VALUES(%s,%s,'authenticated','pipModelCall','started',true,2,%s)
        """, (gid, uid, source))
        return gid

    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, uid, 'pipModelCall')
    db.execute('UPDATE billing_settings SET generation_budget_usd=1')
    with pytest.raises(psycopg.errors.RaiseException, match='BB_AI_CAPACITY'):
        verify(drafts[0])
    db.execute('UPDATE billing_settings SET generation_budget_usd=100000')

    first = verify(drafts[0])
    with pytest.raises(psycopg.errors.UniqueViolation, match='already has a validation attempt'):
        verify(drafts[0])
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_CONCURRENCY_LIMIT'):
        verify(drafts[1])
    finish(db, first)
    for draft in drafts[1:]:
        finish(db, verify(draft))
        with pytest.raises(psycopg.errors.UniqueViolation, match='already has a validation attempt'):
            verify(draft)
    assert db.execute('SELECT count(*) n FROM generation_retry_attempts').fetchone()['n'] == 5
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, uid, 'pipModelCall')

    db.execute("UPDATE generation_retry_attempts SET failed_at=now()-interval '25 hours' WHERE generation_id=%s",
               (drafts[0],))
    # Validation failures did not extend the ordinary build cooldown.
    finish(db, generate(db, uid, 'pipModelCall'), 'completed')



def test_fifteen_failures_pause_builds_except_for_explicitly_exempt_accounts(db):
    migrate_pip_retry_guard(db)
    db.execute((MIGRATION.parent / '20261212233000_generation_retry_limit_15.sql').read_text())
    regular, exempt = owner(db), owner(db)

    for uid in (regular, exempt):
        for attempt in range(15):
            finish(db, generate(db, uid, 'pipModelCall'), 'failed' if attempt % 2 else 'cancelled')
        with pytest.raises(psycopg.errors.RaiseException, match=r'BB_GENERATION_RETRY_LIMIT:\d+:15') as error:
            generate(db, uid, 'pipModelCall')
        assert '15 failed or canceled attempts' in retry_guard_error(error.value).detail

    db.execute('INSERT INTO generation_retry_exempt_accounts(user_id) VALUES(%s)', (exempt,))
    reported = db.execute("SELECT count(*) n FROM generation_retry_attempts WHERE identity=%s AND failed_at IS NOT NULL",
                          ('account:' + exempt,)).fetchone()
    assert reported['n'] == 15
    exempt_job = generate(db, exempt, 'pipModelCall')
    assert wallet(db, exempt)['monthly_remaining'] == 280
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_CONCURRENCY_LIMIT'):
        generate(db, exempt, 'pipModelCall')
    finish(db, exempt_job)
    with pytest.raises(psycopg.errors.RaiseException, match='BB_GENERATION_RETRY_LIMIT'):
        generate(db, regular, 'pipModelCall')
    for role in ('anon', 'authenticated'):
        assert not db.execute("SELECT has_table_privilege(%s,'generation_retry_exempt_accounts','SELECT,INSERT,DELETE') p",
                              (role,)).fetchone()['p']


def test_admin_validation_keeps_the_regular_attempt_and_cancellation_refund(db):
    migrate_pip_retry_guard(db)
    alerts = (MIGRATION.parent / '20261130030000_owner_failure_alerts.sql').read_text()
    db.execute(alerts.split('create function public.alert_postcard_review')[0])
    db.execute((MIGRATION.parent / '20261220120000_admin_draft_validation.sql').read_text())
    customer, admin = owner(db), owner(db)
    db.execute("UPDATE auth.users SET email = 'jakejohnson3700@gmail.com' WHERE id = %s", (admin,))
    draft = generate(db, customer, 'pipModelCall')
    finish(db, draft)

    def verify(account, source, claimed_admin=False):
        gid = str(uuid4())
        db.execute("""
            INSERT INTO generations(id,user_id,user_type,endpoint,status,billing_livemode,
                                    billing_policy_version,validation_source_id,admin_validation)
            VALUES(%s,%s,'authenticated','pipModelCall','started',true,2,%s,%s)
        """, (gid, account, source, claimed_admin))
        return gid

    first = verify(admin, draft, claimed_admin=True)
    finish(db, first, 'failed')
    with pytest.raises(psycopg.errors.UniqueViolation, match='already has a validation attempt'):
        verify(admin, draft)
    db.execute("UPDATE auth.users SET email_confirmed_at = now() WHERE id = %s", (admin,))
    with pytest.raises(psycopg.errors.UniqueViolation, match='already has a validation attempt'):
        verify(admin, draft)

    for source in (draft, first, draft):
        attempt = verify(admin, source, claimed_admin=True)
        finish(db, attempt, 'failed')
    assert db.execute('SELECT count(*) AS n FROM generations WHERE admin_validation').fetchone()['n'] == 3

    another_draft = generate(db, customer, 'pipModelCall')
    finish(db, another_draft)
    finish(db, verify(admin, another_draft, claimed_admin=True), 'failed')
    attempt = verify(customer, another_draft, claimed_admin=True)
    assert wallet(db, customer)['monthly_remaining'] == 280
    finish(db, attempt, 'cancelled')
    finish(db, attempt, 'cancelled')
    assert wallet(db, customer)['monthly_remaining'] == 300
    with pytest.raises(psycopg.errors.UniqueViolation, match='already has a validation attempt'):
        verify(customer, another_draft, claimed_admin=True)
    notifications = db.execute("SELECT subject FROM owner_failure_alerts WHERE incident = %s",
                               (f'validation/{attempt}',)).fetchall()
    assert notifications == [{'subject': 'Pip validation cancelled'}]
