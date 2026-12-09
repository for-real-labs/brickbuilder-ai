from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest

from test_apple_billing_database import migrate
from test_billing_credits import MIGRATION, db, owner, server, wallet


def setup_wallet(db, monthly, purchased):
    migrate(db)
    db.execute((MIGRATION.parent / '20261208010000_viewer_reply_credit.sql').read_text())
    uid = owner(db)
    db.execute('update billing_accounts set monthly_remaining=%s, apple_remaining=%s where user_id=%s',
               (monthly, purchased, uid))
    return uid


def charge(conn, uid, model, request):
    return conn.execute('select billing_viewer_reply(%s,true,%s,%s) as cost', (uid, model, request)).fetchone()


def test_retried_viewer_reply_costs_one_credit_and_does_not_start_a_job(db, server):
    uid, model, request = setup_wallet(db, 1, 1), uuid4(), uuid4()

    def retry(_):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            return charge(conn, uid, model, request)[0]

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(retry, range(8))) == [1] * 8
    assert wallet(db, uid)['monthly_remaining'] == 0
    assert wallet(db, uid)['apple_remaining'] == 1
    assert charge(db, uid, model, uuid4())['cost'] == 1
    assert wallet(db, uid)['apple_remaining'] == 0
    with pytest.raises(psycopg.errors.RaiseException, match='BB_CREDITS_EXHAUSTED'):
        charge(db, uid, model, uuid4())
    assert db.execute("select sum(amount) n from billing_credit_history where kind='viewer_reply'").fetchone()['n'] == -2
    assert db.execute('select count(*) n from generations').fetchone()['n'] == 0


def test_concurrent_distinct_requests_cannot_overdraw_and_rpc_is_private(db, server):
    uid, model = setup_wallet(db, 1, 0), uuid4()

    def attempt(_):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            try:
                return charge(conn, uid, model, uuid4())[0]
            except psycopg.errors.RaiseException as exc:
                assert 'BB_CREDITS_EXHAUSTED' in str(exc)
                return 0

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(attempt, range(8))) == 1
    for role in ('anon', 'authenticated'):
        assert not db.execute("select has_function_privilege(%s,'billing_viewer_reply(uuid,boolean,uuid,uuid)','EXECUTE') as allowed",
                              (role,)).fetchone()['allowed']
