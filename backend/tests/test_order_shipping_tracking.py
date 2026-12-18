from pathlib import Path

import pgserver
import psycopg
import pytest

MIGRATION = (Path(__file__).resolve().parents[2] / 'supabase/migrations/20261218170000_order_shipping_tracking.sql').read_text()
SUPPLIER = '202612120604484006'
LINK = 'https://t.17track.net/en#nums=YT2634601001266753'
TUESDAY = '2026-12-15T12:00:00Z'
WEDNESDAY = '2026-12-16T12:00:00Z'
THURSDAY = '2026-12-17T12:00:00Z'


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    instance = pgserver.get_server(tmp_path_factory.mktemp('order-shipping'), cleanup_mode='delete')
    yield instance
    instance.cleanup()


@pytest.fixture
def db(server):
    with psycopg.connect(server.get_uri()) as connection:
        for role in ('anon', 'authenticated', 'service_role'):
            connection.execute(f'CREATE ROLE {role}')
        connection.execute('''CREATE TABLE public.orders (
            id bigint PRIMARY KEY, cancelled boolean NOT NULL DEFAULT false,
            supplier_used text, supplier_order_id text, fulfilled boolean NOT NULL DEFAULT true)''')
        connection.execute(MIGRATION)
        connection.execute('INSERT INTO orders(id, supplier_used, supplier_order_id) VALUES (1, %s, %s), (2, NULL, NULL)',
                           ('Brickwith', SUPPLIER))
        yield connection
        connection.rollback()


def record(db, status, date, url=LINK, *, order=1, supplier=SUPPLIER):
    return db.execute('SELECT public.record_brickwith_shipping(%s, %s, %s, %s, %s)',
                      (order, supplier, status, url, date)).fetchone()[0]


def test_tracking_persists_verified_stages_without_regressing_or_touching_fulfillment(db):
    assert record(db, 'shipped', TUESDAY) == 'updated'
    assert record(db, 'out_for_delivery', WEDNESDAY) == 'updated'
    assert record(db, 'delivered', THURSDAY) == 'updated'
    assert record(db, 'delivered', THURSDAY) == 'unchanged'
    assert record(db, 'shipped', WEDNESDAY) == 'stale'
    assert record(db, 'out_for_delivery', THURSDAY) == 'stale'
    row = db.execute('SELECT shipping_status, tracking_url, fulfilled FROM orders WHERE id = 1').fetchone()
    assert row == ('delivered', LINK, True)


def test_delivery_notice_can_precede_a_verified_link(db):
    assert record(db, 'delivered', THURSDAY, None, order=2) == 'updated'
    assert record(db, 'tracking_available', TUESDAY, order=2) == 'updated'
    row = db.execute('SELECT shipping_status, tracking_url, shipping_supplier_order_id FROM orders WHERE id = 2').fetchone()
    assert row == ('delivered', LINK, SUPPLIER)
    assert record(db, 'delivered', THURSDAY, order=2, supplier='202612120551344951') == 'supplier_mismatch'


def test_rejects_supplier_mismatches_conflicting_parcels_and_cancelled_orders(db):
    assert record(db, 'shipped', TUESDAY, supplier='202612120551344951') == 'supplier_mismatch'
    assert record(db, 'shipped', TUESDAY) == 'updated'
    assert record(db, 'delivered', THURSDAY, 'https://t.17track.net/en#nums=YT2634601001236863') == 'tracking_conflict'
    db.execute('UPDATE orders SET cancelled = true WHERE id = 1')
    assert record(db, 'delivered', THURSDAY) == 'order_not_found'
    assert db.execute('SELECT shipping_status FROM orders WHERE id = 1').fetchone() == ('shipped',)


def test_rejects_merchant_order_urls_and_blocks_customer_rpc_access(db):
    with pytest.raises(psycopg.errors.InvalidParameterValue), db.transaction():
        record(db, 'shipped', TUESDAY, 'https://www.brickwith.com/en/account/orders/1')
    signature = 'public.record_brickwith_shipping(bigint,text,text,text,timestamptz)'
    for role in ('anon', 'authenticated', 'service_role'):
        value = db.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (role, signature)).fetchone()
        assert value == (role == 'service_role',)


def test_script_sends_only_rpc_fields_and_continues_after_an_independent_failure():
    from types import SimpleNamespace
    from unittest.mock import Mock, call

    from scripts.record_order_shipping import record_observations

    client = Mock()
    client.rpc.side_effect = [Mock(execute=Mock(side_effect=RuntimeError('untrusted details'))),
                              Mock(execute=Mock(return_value=SimpleNamespace(data='updated')))]
    first = dict(order_id=1, supplier_order_id=SUPPLIER, status='shipped',
                 tracking_url=LINK, observed_at=TUESDAY, buyer_email='private')
    second = dict(first, order_id=2, tracking_url=None)
    assert record_observations(client, [first, second]) == [
        {'order_id': 1, 'result': 'database_error'}, {'order_id': 2, 'result': 'updated'},
    ]
    expected = dict(p_order_id=1, p_supplier_order_id=SUPPLIER, p_status='shipped',
                    p_tracking_url=LINK, p_observed_at=TUESDAY)
    assert client.rpc.call_args_list == [
        call('record_brickwith_shipping', expected),
        call('record_brickwith_shipping', dict(expected, p_order_id=2, p_tracking_url=None)),
    ]
