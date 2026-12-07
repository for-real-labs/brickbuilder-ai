"""Exercise the subscription migration against real PostgreSQL."""

import psycopg
import pytest

from test_billing_credits import MIGRATION, db, generate, owner, paid, server, wallet
from test_guest_credits import guest, used
from test_monthly_plans_v4 import migrate


@pytest.fixture
def subscription_db(db):
    migrate(db)
    db.execute((MIGRATION.parent / '20261104010000_require_generation_subscription.sql').read_text())
    return db


def test_unsubscribed_and_guest_ai_requests_are_rejected_without_charges(subscription_db):
    conn = subscription_db
    user = owner(conn, bonus=5)
    conn.execute("UPDATE billing_accounts SET apple_remaining=123 WHERE user_id=%s", (user,))
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user, 'llmToBricks')
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        guest(conn, 'novaToBricks')
    assert wallet(conn, user)['monthly_credits'] == 0
    assert wallet(conn, user)['apple_remaining'] == 123
    assert used(conn) == 0
    assert conn.execute('SELECT count(*) AS n FROM generations').fetchone()['n'] == 0


def test_paid_periods_can_generate_and_charge_credits(subscription_db):
    conn = subscription_db
    web = owner(conn)
    paid(conn, web, amount=225, cancel=True)
    generate(conn, web, 'llmToBricks')
    assert wallet(conn, web)['monthly_remaining'] == 223
    apple = owner(conn)
    conn.execute("""UPDATE billing_accounts SET apple_plan='builder',
      apple_expires_at=now()+interval '1 day', apple_remaining=225 WHERE user_id=%s""", (apple,))
    generate(conn, apple, 'novaToBricks')
    assert wallet(conn, apple)['apple_remaining'] == 205
    paid(conn, web, invoice=None, amount=None, status='canceled', version=2)
    assert wallet(conn, web)['monthly_remaining'] == 0
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, web)


def test_non_ai_file_tools_still_work_without_a_subscription(subscription_db):
    conn = subscription_db
    user = owner(conn)
    for endpoint in ('uploadLdraw', 'glbToBricks', 'objToBricks', 'resizeModel', 'updateModel'):
        generate(conn, user, endpoint)
    assert wallet(conn, user)['monthly_remaining'] == 0
    assert conn.execute("SELECT count(*) AS n FROM billing_credit_history WHERE kind='generation'").fetchone()['n'] == 0


@pytest.fixture
def tester_db(subscription_db):
    subscription_db.execute((MIGRATION.parent / '20261104030000_external_testers.sql').read_text())
    return subscription_db


def test_external_tester_requires_verified_email_and_is_scoped_to_billing_mode(tester_db):
    conn = tester_db
    user = owner(conn)
    conn.execute("UPDATE auth.users SET email='Tester@Example.com' WHERE id=%s", (user,))
    conn.execute("INSERT INTO external_testers(email) VALUES ('tester@example.com')")
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user)

    conn.execute('UPDATE auth.users SET email_confirmed_at=now() WHERE id=%s', (user,))
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user, live=False)

    generate(conn, user)
    row = wallet(conn, user)
    assert row['external_tester']
    assert row['monthly_credits'] == 225
    assert row['monthly_remaining'] == 223
    assert row['stripe_subscription_id'] is None

    conn.execute("UPDATE billing_accounts SET period_end=now()-interval '1 second', apple_remaining=50 WHERE user_id=%s", (user,))
    assert wallet(conn, user)['monthly_remaining'] == 225
    assert wallet(conn, user)['apple_remaining'] == 50

    conn.execute("DELETE FROM external_testers WHERE email='tester@example.com'")
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user)
    row = wallet(conn, user)
    assert not row['external_tester']
    assert row['monthly_remaining'] == 0
    assert row['apple_remaining'] == 50


def test_external_list_preserves_existing_paid_subscription_and_is_private(tester_db):
    conn = tester_db
    user = owner(conn)
    conn.execute("UPDATE auth.users SET email='paid@example.com',email_confirmed_at=now() WHERE id=%s", (user,))
    paid(conn, user, plan='creator', amount=1500)
    conn.execute("INSERT INTO external_testers(email) VALUES ('paid@example.com')")
    generate(conn, user)
    row = wallet(conn, user)
    assert not row['external_tester']
    assert row['plan_key'] == 'creator'
    assert row['monthly_remaining'] == 1498
    for role in ('anon', 'authenticated'):
        for privilege in ('SELECT', 'INSERT', 'DELETE'):
            assert not conn.execute("SELECT has_table_privilege(%s,'external_testers',%s) AS allowed",
                                    (role, privilege)).fetchone()['allowed']


@pytest.fixture
def promo_db(tester_db):
    tester_db.execute((MIGRATION.parent / '20261113010000_builder_promocodes.sql').read_text())
    tester_db.execute((MIGRATION.parent / '20261113020000_promo_trials.sql').read_text())
    tester_db.execute("UPDATE promocodes SET expires=now()+interval '2 days'")
    return tester_db


def redeem(conn, user, code='friday13', live=True):
    return conn.execute('SELECT redeem_promocode(%s,%s,%s) AS result', (user, live, code)).fetchone()['result']


def test_promo_redeems_verified_email_once_and_preserves_spent_credits(promo_db):
    conn = promo_db
    user = owner(conn)
    conn.execute("UPDATE auth.users SET email='Promo@Example.com' WHERE id=%s", (user,))
    assert redeem(conn, user) == 'verification_required'
    conn.execute('UPDATE auth.users SET email_confirmed_at=now() WHERE id=%s', (user,))
    assert redeem(conn, user, 'wrong') == 'invalid_code'
    assert conn.execute('SELECT count(*) n FROM external_testers').fetchone()['n'] == 0
    assert redeem(conn, user, ' FRIDAY13 ') == 'builder'
    assert wallet(conn, user)['monthly_remaining'] == 225
    generate(conn, user)
    assert redeem(conn, user) == 'builder'
    assert wallet(conn, user)['monthly_remaining'] == 223
    assert not wallet(conn, user, live=False)['external_tester']
    assert conn.execute('SELECT email FROM external_testers').fetchone()['email'] == 'promo@example.com'


def test_promos_are_private_and_do_not_replace_paid_plans(promo_db):
    conn = promo_db
    user = owner(conn)
    conn.execute("UPDATE auth.users SET email='paid@example.com',email_confirmed_at=now() WHERE id=%s", (user,))
    paid(conn, user, plan='creator', amount=1500)
    assert redeem(conn, user) == 'builder'
    assert wallet(conn, user)['plan_key'] == 'creator'
    assert wallet(conn, user)['monthly_remaining'] == 1500
    for role in ('anon', 'authenticated'):
        assert not conn.execute("SELECT has_table_privilege(%s,'promocodes','SELECT') allowed", (role,)).fetchone()['allowed']
        assert not conn.execute("SELECT has_function_privilege(%s,'redeem_promocode(uuid,boolean,text)','EXECUTE') allowed", (role,)).fetchone()['allowed']


def test_promo_expiry_and_trial_expiry_are_independent(promo_db):
    conn = promo_db
    user = owner(conn)
    conn.execute("UPDATE auth.users SET email='trial@example.com',email_confirmed_at=now() WHERE id=%s", (user,))
    assert redeem(conn, user) == 'builder'
    trial = conn.execute("SELECT expires,expires>now()+interval '29 days' AND expires<=now()+interval '30 days' correct FROM external_testers").fetchone()
    assert trial['correct']
    assert wallet(conn, user)['external_tester_expires_at'] == trial['expires']
    assert redeem(conn, user) == 'builder'
    assert conn.execute('SELECT expires FROM external_testers').fetchone()['expires'] == trial['expires']
    conn.execute("UPDATE promocodes SET expires=now()-interval '1 second'")
    assert redeem(conn, user) == 'invalid_code'
    generate(conn, user)  # Promo expiry does not end existing trials.
    conn.execute("UPDATE external_testers SET expires=now()-interval '1 second'")
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user)
    assert wallet(conn, user)['monthly_remaining'] == 0
    conn.execute("UPDATE promocodes SET expires=now()+interval '1 day'")
    assert redeem(conn, user) == 'trial_expired'
    assert not wallet(conn, user)['external_tester']


def test_permanent_testers_remain_permanent_and_paid_conversion_preserves_access(promo_db):
    conn = promo_db
    user = owner(conn)
    conn.execute("UPDATE auth.users SET email='permanent@example.com',email_confirmed_at=now() WHERE id=%s", (user,))
    conn.execute("INSERT INTO external_testers(email) VALUES('permanent@example.com')")
    assert redeem(conn, user) == 'builder'
    assert wallet(conn, user)['external_tester_expires_at'] is None
    conn.execute("UPDATE external_testers SET expires=now()+interval '30 days'")
    assert wallet(conn, user)['external_tester']
    paid(conn, user, plan='builder', amount=225)
    conn.execute("UPDATE external_testers SET expires=now()-interval '1 second'")
    generate(conn, user)
    row = wallet(conn, user)
    assert row['plan_key'] == 'builder' and not row['external_tester']
    assert row['monthly_remaining'] == 448  # Existing credits carry over on purchase.


def test_instruction_generator_reserves_twenty_and_refunds_a_failed_plan(subscription_db):
    conn = subscription_db
    conn.execute("""ALTER TABLE generations ADD COLUMN saved_from_id uuid,
                 ADD COLUMN entry_page text CONSTRAINT generations_entry_page_valid CHECK (entry_page IN ('/'))""")
    conn.execute((MIGRATION.parent / '20261206010000_instruction_generator.sql').read_text())
    user = owner(conn)
    endpoint = 'generateInstructions'
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user, endpoint)
    paid(conn, user, amount=225)
    conn.execute('UPDATE billing_accounts SET monthly_remaining=20 WHERE user_id=%s', (user,))
    job = generate(conn, user, endpoint)
    assert wallet(conn, user)['monthly_remaining'] == 0
    with pytest.raises(psycopg.errors.RaiseException, match='BB_CREDITS_EXHAUSTED'):
        generate(conn, user, endpoint)
    conn.execute("UPDATE generations SET status='failed' WHERE id=%s", (job,))
    assert wallet(conn, user)['monthly_remaining'] == 20


def test_uploaded_voxel_grids_convert_for_free_but_ai_edits_require_subscription(subscription_db):
    conn = subscription_db
    conn.execute("ALTER TABLE generations ADD COLUMN saved_from_id uuid")
    conn.execute((MIGRATION.parent / '20261207010000_voxel_grid_conversion.sql').read_text())
    user = owner(conn)
    guest(conn, 'voxelsToBricks')
    generate(conn, user, 'voxelsToBricks')
    assert used(conn) == 0
    assert conn.execute('SELECT count(*) AS n FROM billing_credit_history').fetchone()['n'] == 0
    with pytest.raises(psycopg.errors.RaiseException, match='BB_SUBSCRIPTION_REQUIRED'):
        generate(conn, user, 'llmToBricks')


def test_existing_generations_can_store_the_packed_model_after_migration(subscription_db):
    conn = subscription_db
    job = generate(conn, owner(conn), 'glbToBricks')
    migration = (MIGRATION.parent / '20261207020000_packed_model_url.sql').read_text()
    conn.execute(migration)
    conn.execute(migration)
    url = 'https://example.test/build.mpd'
    conn.execute('UPDATE generations SET mpd_url=%s WHERE id=%s', (url, job))
    assert conn.execute('SELECT mpd_url FROM generations WHERE id=%s', (job,)).fetchone()['mpd_url'] == url
