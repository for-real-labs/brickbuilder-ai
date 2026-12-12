from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import stripe
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.requests import orderReceipt as module
from src.utils.auth import get_optional_identity
from src.utils.order_receipt import checkout_receipt


@pytest.fixture
def purchase(monkeypatch):
    identity = {'user_id': 'buyer', 'user_email': 'buyer@example.com', 'authenticated': True}
    shipping = {'buyer_account_id': 'buyer', 'email': 'buyer@example.com', 'name': 'Example Buyer',
                'model_quantity': 2, 'address': {'line1': '12 Example St', 'country': 'US'},
                'receipt': {'postcard_included': True, 'postcard_cents': 350, 'payment_method': 'Visa ending in 4242'}}
    row = {'id': 42, 'amount_paid': '71.60', 'shipping_info': shipping, 'stripe_session_id': 'cs_example'}
    table = Mock()
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(client=table))
    monkeypatch.setattr(module, 'execute_query', AsyncMock(return_value=SimpleNamespace(data=[row])))
    monkeypatch.setattr(module, 'stripe_key', lambda: 'test')
    retrieve = Mock()
    monkeypatch.setattr(module.stripe.checkout.Session, 'retrieve', retrieve)
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_optional_identity] = lambda: identity
    return TestClient(app), identity, row, retrieve


def test_buyer_receives_minimal_uncached_snapshot_without_stripe(purchase):
    client, _, row, retrieve = purchase
    response = client.get('/orders/42/receipt')
    assert response.headers['cache-control'] == 'private, no-store'
    assert response.json() == {'amount_paid': '71.60', 'payment_method': 'Visa ending in 4242',
        'recipient': 'Example Buyer', 'address': {'line1': '12 Example St', 'line2': None, 'city': None,
        'state': None, 'postal_code': None, 'country': 'US'}, 'quantity': 2, 'postcard_included': True,
        'postcard_cents': 350, 'payment_lookup_failed': False}
    retrieve.assert_not_called()


@pytest.mark.parametrize('actor,status', [
    ({'user_id': 'model-creator'}, 404), ({'user_id': None}, 401), ({'is_developer': True}, 401),
    ({'user_id': 'buyer', 'authenticated': False}, 404)])
def test_other_identities_cannot_read_receipt_even_with_matching_email(purchase, actor, status):
    client, identity, _, retrieve = purchase
    identity.update(actor)
    assert client.get('/orders/42/receipt').status_code == status
    retrieve.assert_not_called()


def test_guest_proof_and_signed_email_for_legacy_purchase(purchase):
    client, identity, row, _ = purchase
    shipping = row['shipping_info']
    del shipping['buyer_account_id']
    shipping['buyer_guest_id'] = 'guest-proof'
    identity.update(user_id='guest-proof', authenticated=False)
    assert client.get('/orders/42/receipt').status_code == 200
    identity.update(user_id='different-guest')
    assert client.get('/orders/42/receipt').status_code == 404
    identity.update(user_id='verified-account', authenticated=True, user_email='BUYER@example.com')
    assert client.get('/orders/42/receipt').status_code == 200
    identity['user_email'] = 'b%r@example.com'
    assert client.get('/orders/42/receipt').status_code == 404


def test_old_checkout_reads_actual_discounted_line_and_payment_wallet(purchase):
    client, _, row, retrieve = purchase
    row['shipping_info'].pop('receipt')
    row['shipping_info']['address'] = {'line1': 'Shipping details not found. Check stripe'}
    retrieve.return_value = {'metadata': {'shipInstructionsPostcard': 'true'}, 'line_items': {'data': [
        {'description': 'Kit'}, {'description': 'Instructions postcard', 'amount_total': 125}]},
        'payment_intent': {'latest_charge': {'payment_method_details': {'type': 'card',
        'card': {'brand': 'visa', 'last4': '1234', 'wallet': {'type': 'apple_pay'}}}},
        'shipping': {'name': 'Recipient', 'address': {'line1': '22 Main St'}}}}
    data = client.get('/orders/42/receipt').json()
    assert (data['postcard_cents'], data['payment_method']) == (125, 'Apple Pay · Visa ending in 1234')
    assert data['address']['line1'] == '22 Main St' and data['recipient'] == 'Recipient'


def test_stripe_unavailable_keeps_saved_total_and_marks_missing_fields(purchase):
    client, _, row, retrieve = purchase
    row['shipping_info'].pop('receipt')
    row['shipping_info']['instructions_postcard'] = True
    retrieve.side_effect = stripe.APIConnectionError('offline')
    data = client.get('/orders/42/receipt').json()
    assert data['payment_lookup_failed'] and data['amount_paid'] == '71.60'
    assert data['postcard_included'] and data['postcard_cents'] is None and data['payment_method'] is None


def test_kit_title_cannot_create_a_postcard_and_free_postcard_is_recorded():
    lines = [{'description': 'Instructions postcard', 'amount_total': 500}]
    session = {'line_items': {'data': lines}}
    assert checkout_receipt(session)['postcard_included'] is False
    lines.append({'description': 'Instructions postcard', 'amount_total': 0})
    assert checkout_receipt(session) == {'payment_method': None, 'postcard_included': True, 'postcard_cents': 0}
    assert checkout_receipt({})['postcard_included'] is None


def test_minifig_receipt_shows_purchased_accessory_price_and_face_sheet(purchase, monkeypatch):
    client, _, row, _ = purchase
    items = [{"name": "Red baseball cap", "sku": "GDS-2029-010", "cents": 80}]
    row["shipping_info"].update(product="custom_minifig", items=items)
    monkeypatch.setattr(module, "execute_query", AsyncMock(side_effect=[
        SimpleNamespace(data=[row]), SimpleNamespace(data=[{"sheet": "test-png"}])]))
    result = client.get("/orders/42/receipt").json()
    assert result["items"] == items and result["custom_minifig"]
    assert result["sticker_sheet"] == "data:image/png;base64,test-png"
