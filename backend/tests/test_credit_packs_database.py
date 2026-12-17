import pytest
import psycopg
from test_billing_credits import db, server, owner, wallet, generate, MIGRATION
from test_apple_billing_database import migrate


def grant(db, uid, version=1, amount=800):
    db.execute("SELECT billing_apply_credit_pack(%s,true,'stripe:pi_test','builder',%s,%s)",(uid,version,amount))


def test_purchases_replay_refund_debt_reversal_and_generation(db):
    migrate(db)
    db.execute((MIGRATION.parent/'20261027010000_credit_packs.sql').read_text())
    uid=owner(db)
    grant(db,uid); grant(db,uid)
    assert wallet(db,uid)['apple_remaining']==800
    assert wallet(db,uid)['apple_plan'] is None
    db.execute('UPDATE billing_accounts SET monthly_remaining=0')
    gid=generate(db,uid)
    grant(db,uid,3,0); grant(db,uid,2)
    assert wallet(db,uid)['apple_remaining']==-1
    grant(db,uid,4); grant(db,uid,5)
    assert wallet(db,uid)['apple_remaining']==799
    db.execute("UPDATE generations SET status='failed' WHERE id=%s",(gid,))
    assert wallet(db,uid)['apple_remaining']==800
    other=owner(db)
    with pytest.raises(psycopg.errors.RaiseException,match='OWNER_MISMATCH'): grant(db,other,6)
    db.execute('GRANT USAGE ON SCHEMA public TO authenticated; SET ROLE authenticated')
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege): grant(db,uid,7)
        with pytest.raises(psycopg.errors.InsufficientPrivilege): db.execute('SELECT * FROM billing_credit_purchases')
    finally: db.execute('RESET ROLE')


def test_custom_purchase_limit_replay_and_refund_preserve_the_ledger(db):
    migrate(db)
    db.execute((MIGRATION.parent/'20261027010000_credit_packs.sql').read_text())
    db.execute((MIGRATION.parent/'20261102010000_custom_credit_purchases.sql').read_text())
    uid=owner(db)
    def custom(version, amount, transaction='stripe:pi_custom'):
        db.execute("SELECT billing_apply_credit_pack(%s,true,%s,'custom',%s,%s)",(uid,transaction,version,amount))
    custom(1,753); custom(1,753)
    assert wallet(db,uid)['apple_remaining']==753
    custom(2,376)
    assert wallet(db,uid)['apple_remaining']==376
    custom(1,753)
    assert wallet(db,uid)['apple_remaining']==376
    custom(3,753)
    assert wallet(db,uid)['apple_remaining']==753
    with pytest.raises(psycopg.errors.RaiseException,match='INVALID_CREDIT_PURCHASE'): custom(4,752509)
    with pytest.raises(psycopg.errors.RaiseException,match='INVALID_CREDIT_PURCHASE'): custom(4,753,'apple:production:123')


@pytest.mark.parametrize('key,credits', [('100', 100), ('600', 600)])
def test_tiered_purchase_limits_for_both_providers(db, key, credits):
    migrate(db)
    for migration in ('20261027010000_credit_packs.sql', '20261102010000_custom_credit_purchases.sql',
                      '20261119010000_tiered_credit_packs.sql'):
        db.execute((MIGRATION.parent / migration).read_text())
    uid = owner(db)
    for transaction in ('stripe:pi_pack', 'apple:production:123'):
        def apply(version, amount):
            db.execute('SELECT billing_apply_credit_pack(%s,true,%s,%s,%s,%s)',
                       (uid, transaction, key, version, amount))

        apply(1, credits)
        apply(1, credits)
        assert wallet(db, uid)['apple_remaining'] == credits
        with pytest.raises(psycopg.errors.RaiseException, match='INVALID_CREDIT_PURCHASE'):
            apply(2, credits + 1)
        apply(3, 0)
        assert wallet(db, uid)['apple_remaining'] == 0


def test_credit_email_delivery_records_once_and_is_service_only(db):
    db.execute((MIGRATION.parent / '20261217100000_credit_pack_email_delivery.sql').read_text())
    db.execute('GRANT USAGE ON SCHEMA public TO service_role, anon, authenticated')
    db.execute('SET ROLE service_role')
    try:
        for provider_id in ('email_1', 'email_2'):
            db.execute('INSERT INTO credit_pack_email_delivery (delivery_key, provider_id) '
                       'VALUES (%s, %s) ON CONFLICT (delivery_key) DO NOTHING',
                       ('purchase-confirmation/pi_test', provider_id))
        assert db.execute('SELECT provider_id FROM credit_pack_email_delivery').fetchone()['provider_id'] == 'email_1'
    finally:
        db.execute('RESET ROLE')

    for role in ('anon', 'authenticated'):
        db.execute(psycopg.sql.SQL('SET ROLE {}').format(psycopg.sql.Identifier(role)))
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute('SELECT * FROM credit_pack_email_delivery')
        finally:
            db.execute('RESET ROLE')
