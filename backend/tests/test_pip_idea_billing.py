from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from test_apple_billing_database import migrate
from test_billing_credits import MIGRATION, db, owner, server, wallet


def setup_wallet(db, monthly, purchased):
    migrate(db)
    db.execute((MIGRATION.parent / '20261219234500_pip_idea_sets.sql').read_text())
    db.execute((MIGRATION.parent / '20261220002000_partial_pip_ideas.sql').read_text())
    uid = owner(db)
    db.execute('update billing_accounts set monthly_remaining=%s, apple_remaining=%s where user_id=%s',
               (monthly, purchased, uid))
    return uid


def ideas(conn, uid, req, count=9, expected=9):
    result = None if count is None else Jsonb([dict(prompt=str(i), png='image', ldr='model') for i in range(count)])
    return conn.execute('select billing_pip_ideas(%s,true,%s,%s,%s) as ideas', (uid, req, expected, result)).fetchone()


def test_preflight_failed_round_and_concurrent_retries(db, server):
    user, request = setup_wallet(db, 6, 4), uuid4()
    assert ideas(db, user, request, None)['ideas'] == []
    with pytest.raises(psycopg.errors.RaiseException, match='BB_IDEAS_INCOMPLETE'):
        ideas(db, user, request, 0)
    assert wallet(db, user)['monthly_remaining'] == 6

    def retry(_):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            return len(ideas(conn, user, request, 8)[0])

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(retry, range(6))) == [8] * 6
    assert len(ideas(db, user, request, None)['ideas']) == 8
    assert wallet(db, user)['monthly_remaining'] == wallet(db, user)['apple_remaining'] == 0
    assert db.execute("select amount,apple_amount from billing_credit_history where kind='pip_ideas'").fetchall() == [
        {'amount': -10, 'apple_amount': 4}]
    with pytest.raises(psycopg.errors.RaiseException, match='BB_CREDITS_EXHAUSTED'):
        ideas(db, user, uuid4(), None)
    assert db.execute('select count(*) n from generations').fetchone()['n'] == 0


@pytest.mark.parametrize('count,expected,price', [(1, 3, 5), (2, 3, 5), (1, 9, 10), (3, 9, 10), (9, 9, 10)])
def test_partial_ideas_keep_the_original_price_and_tier(db, count, expected, price):
    user, request = setup_wallet(db, 15, 0), uuid4()
    with pytest.raises(psycopg.errors.RaiseException, match='BB_IDEAS_INCOMPLETE'):
        ideas(db, user, request, expected + 1, expected)
    with pytest.raises(psycopg.errors.RaiseException, match='BB_IDEAS_INCOMPLETE'):
        db.execute('select billing_pip_ideas(%s,true,%s,%s,%s)', (user, request, expected, Jsonb([{'ldr': 'model'}])))
    result = ideas(db, user, request, count, expected)
    assert len(result['ideas']) == count
    assert ideas(db, user, request, None, expected) == result
    with pytest.raises(psycopg.errors.RaiseException, match='BB_IDEAS_INCOMPLETE'):
        ideas(db, user, request, None, 12 - expected)
    assert wallet(db, user)['monthly_remaining'] == 15 - price


def test_idea_receipts_are_private_and_expired_ids_cannot_be_recharged(db):
    user, request = setup_wallet(db, 20, 0), uuid4()
    ideas(db, user, request)
    other = owner(db)
    db.execute('update billing_accounts set monthly_remaining=0 where user_id=%s', (other,))
    with pytest.raises(psycopg.errors.RaiseException, match='BB_CREDITS_EXHAUSTED'):
        ideas(db, other, request, None)
    db.execute('delete from pip_idea_sets')
    with pytest.raises(psycopg.errors.RaiseException, match='BB_IDEAS_EXPIRED'):
        ideas(db, user, request)
    assert wallet(db, user)['monthly_remaining'] == 10
    for role in ('anon', 'authenticated'):
        assert not db.execute("select has_function_privilege(%s,'billing_pip_ideas(uuid,boolean,uuid,integer,jsonb)','EXECUTE') as allowed",
                              (role,)).fetchone()['allowed']


def test_only_charge_with_a_complete_preview_and_replay_failed_briefs(db):
    user, request = setup_wallet(db, 5, 0), uuid4()
    failed = {'preview_failed': True, 'prompt': 'Build a house', 'ldr': 'incomplete'}
    sql = 'select billing_pip_ideas(%s,true,%s,3,%s) as ideas'
    with pytest.raises(psycopg.errors.RaiseException, match='BB_IDEAS_INCOMPLETE'):
        db.execute(sql, (user, request, Jsonb([failed] * 3)))
    assert wallet(db, user)['monthly_remaining'] == 5
    mixed = [failed, {'png': 'png', 'prompt': 'Build a boat', 'ldr': 'model'}, failed]
    assert db.execute(sql, (user, request, Jsonb(mixed))).fetchone()['ideas'] == mixed
    assert ideas(db, user, request, None, 3)['ideas'] == mixed
    assert wallet(db, user)['monthly_remaining'] == 0


def test_regular_price_is_five_and_concurrent_sets_cannot_overdraw(db, server):
    user = setup_wallet(db, 3, 2)

    def attempt(_):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            try:
                return len(ideas(conn, user, uuid4(), 3, 3)[0])
            except psycopg.errors.RaiseException as exc:
                assert 'BB_CREDITS_EXHAUSTED' in str(exc)
                return 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(attempt, range(5))) == 3
    assert db.execute("select amount,apple_amount from billing_credit_history where kind='pip_ideas'").fetchall() == [
        {'amount': -5, 'apple_amount': 2}]
