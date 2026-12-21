import asyncio
import json
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import stripe

from src.requests import stripeWebhook as webhook
from src.utils.instruction_links import instruction_key_hash
from src.utils.purchase_email import PurchaseConfirmationError


class EmailLinks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs).get('href'))


@pytest.mark.parametrize('error, alert', [
    (PurchaseConfirmationError('delivery failed'), 'Purchase confirmation email failed'),
    (RuntimeError('could not apply purchase'), 'Purchase processing failed'),
])
def test_webhook_distinguishes_confirmation_failures_from_billing_failures(monkeypatch, error, alert):
    from fastapi import HTTPException

    event = stripe.StripeObject.construct_from({
        'id': 'evt_1', 'type': 'invoice.paid', 'livemode': True, 'data': {'object': {'id': 'in_1'}},
    }, None)
    monkeypatch.setattr(webhook.stripe_accounts, 'verify_webhook',
                        Mock(return_value=(webhook.stripe_accounts.ATLAS, event)))
    monkeypatch.setattr(webhook, 'track_api_call', Mock())
    monkeypatch.setattr(webhook, 'track_error', Mock())
    monkeypatch.setattr(webhook, 'handle_billing_event', AsyncMock(side_effect=error))
    report = AsyncMock()
    monkeypatch.setattr(webhook.owner_alerts, 'report', report)
    request = SimpleNamespace(body=AsyncMock(return_value=b'{}'), headers={})

    with pytest.raises(HTTPException) as response:
        asyncio.run(webhook.stripe_webhook(request, {}))

    assert response.value.status_code == 500  # Stripe can retry the webhook.
    report.assert_awaited_once()
    assert report.await_args.args[0] == alert


def failure_event(event_id, event_type, **obj):
    return stripe.StripeObject.construct_from({
        'id': event_id, 'type': event_type, 'livemode': True, 'data': {'object': obj},
    }, None)


def test_owner_renewal_alert_deduplicates_by_account_and_invoice(monkeypatch):
    report = AsyncMock()
    monkeypatch.setattr(webhook.owner_alerts, 'report', report)
    for number, invoice in enumerate(['in_1', 'in_1', 'in_2']):
        event = failure_event(f'evt_{number}', 'invoice.payment_failed', id=invoice,
                              billing_reason='subscription_cycle')
        asyncio.run(webhook.report_payment_failure(event, webhook.stripe_accounts.ATLAS))

    first, retry, next_month = [call.args[2] for call in report.await_args_list]
    assert first == retry
    assert next_month != first


@pytest.mark.parametrize('invoice_first', [False, True])
def test_invoice_failure_is_the_only_owner_alert_for_its_charge_and_intent(monkeypatch, invoice_first):
    account = webhook.stripe_accounts.ATLAS
    monkeypatch.setenv('STRIPE_ATLAS_SECRET_KEY_LIVE', 'atlas-secret')
    invoice_payments = AsyncMock(return_value=SimpleNamespace(data=[{'invoice': 'in_1'}]))
    monkeypatch.setattr(stripe.InvoicePayment, 'list_async', invoice_payments)
    report = AsyncMock()
    monkeypatch.setattr(webhook.owner_alerts, 'report', report)

    charge = failure_event('evt_charge', 'charge.failed', id='ch_1', payment_intent='pi_1')
    intent = failure_event('evt_intent', 'payment_intent.payment_failed', id='pi_1', latest_charge='ch_1')
    invoice = failure_event('evt_invoice', 'invoice.payment_failed', id='in_1', attempt_count=1)
    retry = failure_event('evt_retry', 'invoice.payment_failed', id='in_1', attempt_count=2)
    events = (invoice, charge, intent) if invoice_first else (charge, intent, invoice)
    for event in (*events, retry):
        asyncio.run(webhook.report_payment_failure(event, account))

    assert [call.args[2] for call in report.await_args_list] == ['stripe/evt_invoice', 'stripe/evt_retry']
    assert invoice_payments.await_count == 2
    invoice_payments.assert_awaited_with(
        payment={'type': 'payment_intent', 'payment_intent': 'pi_1'}, limit=1, api_key='atlas-secret',
    )


@pytest.mark.parametrize('status', ['requires_payment_method', 'succeeded'])
def test_non_invoice_charge_intent_and_async_checkout_share_an_alert_key(monkeypatch, status):
    intent = failure_event('evt_intent', 'payment_intent.payment_failed', id='pi_1', latest_charge='ch_1')
    monkeypatch.setattr(stripe.InvoicePayment, 'list_async', AsyncMock(return_value=SimpleNamespace(data=[])))
    monkeypatch.setattr(stripe.PaymentIntent, 'retrieve_async', AsyncMock(return_value={**intent.data.object, 'status': status}))
    report = AsyncMock()
    monkeypatch.setattr(webhook.owner_alerts, 'report', report)

    for event in (
        failure_event('evt_charge', 'charge.failed', id='ch_1', payment_intent='pi_1'),
        intent,
        failure_event('evt_checkout', 'checkout.session.async_payment_failed', id='cs_1', payment_intent='pi_1'),
    ):
        asyncio.run(webhook.report_payment_failure(event, webhook.stripe_accounts.LEGACY))

    expected = 2 if status == 'succeeded' else 3
    assert [call.args[2] for call in report.await_args_list] == ['stripe-charge/ch_1'] * expected


def test_legacy_invoice_reference_skips_lookup_and_charge_alert(monkeypatch):
    lookup = AsyncMock()
    monkeypatch.setattr(stripe.InvoicePayment, 'list_async', lookup)
    report = AsyncMock()
    monkeypatch.setattr(webhook.owner_alerts, 'report', report)
    event = failure_event('evt_charge', 'charge.failed', id='ch_1', payment_intent='pi_1', invoice='in_1')
    asyncio.run(webhook.report_payment_failure(event, webhook.stripe_accounts.LEGACY))
    lookup.assert_not_awaited()
    report.assert_not_awaited()


@pytest.fixture(autouse=True)
def stripe_configuration(monkeypatch):
    monkeypatch.setenv('API_MODE', 'local')
    monkeypatch.setenv('STRIPE_SECRET_KEY', 'test-secret')
    monkeypatch.setenv('STRIPE_SECRET_KEY_LIVE', 'live-secret')
    monkeypatch.setattr(webhook.stripe, 'api_key', None)
    purchased = {'quantity': 1, 'currency': 'usd', 'amount_total': 399,
                 'price': {'product': {'metadata': {'brickbuilder_item': 'instructions_postcard'}}}}
    monkeypatch.setattr(stripe.checkout.Session, 'list_line_items_async', AsyncMock(
        return_value=SimpleNamespace(data=[purchased], has_more=False)))


@pytest.mark.parametrize('quantity', [None, '3'])
@pytest.mark.parametrize('selected,expected', [('true', True), ('false', False), (None, False)])
def test_paid_order_saves_postcard_choice_and_instructions_link(monkeypatch, selected, expected, quantity):
    metadata = {'generationId': 'g/123', 'partsListCsvUrl': 'https://storage.example/original-parts.csv'}
    if quantity is not None:
        metadata['quantity'] = quantity
    if selected is not None:
        metadata['shipInstructionsPostcard'] = selected
    session = stripe.StripeObject.construct_from({
        'id': 'cs', 'metadata': metadata, 'payment_status': 'paid', 'amount_total': 2500, 'payment_intent': 'pi',
        'customer_details': {'email': 'buyer@example.com'},
        'collected_information': {'shipping_details': {'name': 'Builder', 'address': {'line1': '123 Main', 'city': 'Chicago', 'country': 'US'}}},
    }, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    save = AsyncMock(return_value='order-1')
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    monkeypatch.setenv('RESEND_API_KEY', 'test-only')
    send = Mock()
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)
    asyncio.run(webhook.handle_checkout_session_completed(session))
    info = save.call_args.kwargs['shipping_info']
    assert save.call_args.kwargs['parts_list_csv_url'] == metadata['partsListCsvUrl']
    assert info['model_quantity'] == (int(quantity) if quantity else 1)
    assert info['instructions_postcard'] is expected
    if expected:
        assert info['instructions_postcard_size'] == '6x4in'
    else:
        assert 'instructions_postcard_size' not in info
    assert 'instructions_url' not in info
    customer_links = EmailLinks(send.call_args_list[0].args[0]['html']).links
    instructions = next(url for url in customer_links if parse_qs(urlparse(url).query).get('instructions') == ['1'])
    key = parse_qs(urlparse(instructions).fragment)['access'][0]
    assert instruction_key_hash(key) == save.call_args.kwargs['instructions_key_hash']
    assert key not in str(save.call_args)
    owner_message = send.call_args.args[0]['html']
    assert EmailLinks(owner_message).links == ['https://brickbuilder.ai/?id=g%2F123&exact=1']
    assert key not in owner_message
    assert 'shipping_method' not in info


@pytest.mark.parametrize('expanded', [True, False])
@pytest.mark.parametrize('mode,key', [('production', 'live-secret'), ('local', 'test-secret')])
def test_international_payment_intent_shipping_reaches_the_paid_order(monkeypatch, expanded, mode, key):
    monkeypatch.setenv('API_MODE', mode)
    shipping = {'name': 'Builder', 'phone': '+971501234567', 'address': {'line1': '123 Main', 'city': 'Abu Dhabi', 'postal_code': '0', 'country': 'AE'}}
    intent = stripe.StripeObject.construct_from({'id': 'pi', 'shipping': shipping}, None)
    session = stripe.StripeObject.construct_from({
        'id': 'cs', 'metadata': {'generationId': 'g', 'shippingAddressProvided': 'true'}, 'payment_status': 'paid', 'amount_total': 2500,
        'payment_intent': intent if expanded else 'pi', 'customer_details': {'email': 'buyer@example.com', 'phone': '+12025550100'},
        'collected_information': None,
    }, None)
    retrieve = Mock(return_value=session)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', retrieve)
    retrieve_intent = Mock(return_value=intent)
    monkeypatch.setattr(webhook.stripe.PaymentIntent, 'retrieve', retrieve_intent)
    save = AsyncMock(return_value='order-1')
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    monkeypatch.setenv('RESEND_API_KEY', 'test-only')
    send = Mock()
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)
    asyncio.run(webhook.handle_checkout_session_completed(session))
    retrieve.assert_called_once_with('cs', expand=['payment_intent.latest_charge', 'line_items'], api_key=key)
    if expanded:
        retrieve_intent.assert_not_called()
    else:
        retrieve_intent.assert_called_once_with('pi', api_key=key)
    assert save.call_args.kwargs['stripe_payment_intent'] == 'pi'
    assert save.call_args.kwargs['shipping_info']['address']['country'] == 'AE'
    assert save.call_args.kwargs['shipping_info']['phone'] == '+971501234567'
    assert save.call_args.kwargs['shipping_info']['name'] == 'Builder'
    assert send.call_count == 2
    assert send.call_args_list[0].args[0]['to'] == ['buyer@example.com']
    assert send.call_args_list[1].args[0]['to'] == ['jakejohnson3700@gmail.com']
    assert webhook.stripe.api_key is None


def test_missing_preprovided_address_requires_a_webhook_retry(monkeypatch):
    from fastapi import HTTPException
    session = stripe.StripeObject.construct_from({'id': 'cs', 'metadata': {'shippingAddressProvided': 'true'}, 'payment_status': 'paid', 'payment_intent': {'id': 'pi'}}, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    save = AsyncMock()
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    with pytest.raises(HTTPException) as error:
        asyncio.run(webhook.handle_checkout_session_completed(session))
    assert error.value.status_code == 500
    save.assert_not_called()



@pytest.mark.parametrize('mode,key', [('production', 'live-secret'), ('local', 'test-secret')])
def test_shipping_can_be_recovered_from_the_event_after_session_fetch_fails(monkeypatch, mode, key):
    monkeypatch.setenv('API_MODE', mode)
    shipping = {'name': 'Builder', 'address': {'line1': '123 Main', 'city': 'Tokyo', 'postal_code': '100-0001', 'country': 'JP'}}
    session = stripe.StripeObject.construct_from({'id': 'cs', 'metadata': {'generationId': 'g', 'shippingAddressProvided': 'true'}, 'payment_status': 'paid', 'payment_intent': 'pi', 'collected_information': None}, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(side_effect=RuntimeError('Temporary failure')))
    retrieve_intent = Mock(return_value={'id': 'pi', 'shipping': shipping})
    monkeypatch.setattr(webhook.stripe.PaymentIntent, 'retrieve', retrieve_intent)
    save = AsyncMock(return_value='order-1')
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    asyncio.run(webhook.handle_checkout_session_completed(session))
    retrieve_intent.assert_called_once_with('pi', api_key=key)
    assert save.call_args.kwargs['shipping_info']['address']['country'] == 'JP'


@pytest.mark.parametrize('mode,missing_key', [('production', 'STRIPE_SECRET_KEY_LIVE'), ('local', 'STRIPE_SECRET_KEY')])
def test_missing_mode_specific_key_requires_retry_before_order_or_email(monkeypatch, mode, missing_key):
    from fastapi import HTTPException
    monkeypatch.setenv('API_MODE', mode)
    monkeypatch.delenv(missing_key)
    # A stale global key must never substitute for the configured mode's key.
    monkeypatch.setattr(webhook.stripe, 'api_key', 'wrong-mode-secret')
    retrieve = Mock()
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', retrieve)
    save = AsyncMock()
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    send = Mock()
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)
    with pytest.raises(HTTPException) as error:
        asyncio.run(webhook.handle_checkout_session_completed(SimpleNamespace(id='cs')))
    assert error.value.status_code == 500
    retrieve.assert_not_called()
    save.assert_not_called()
    send.assert_not_called()


def test_repeated_paid_checkout_sends_each_confirmation_only_once(monkeypatch):
    session = stripe.StripeObject.construct_from({
        'id': 'cs_repeat', 'metadata': {'generationId': 'g'}, 'payment_status': 'paid', 'amount_total': 2017,
        'payment_intent': 'pi_repeat', 'customer_details': {'email': 'buyer@example.com'},
        'collected_information': {'shipping_details': {'name': 'Builder', 'address': {'line1': '123 Main'}}},
    }, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    save = AsyncMock(side_effect=[95, None, None])
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    monkeypatch.setenv('RESEND_API_KEY', 'test-only')
    send = Mock()
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)
    for _ in range(3):
        asyncio.run(webhook.handle_checkout_session_completed(session))
    assert save.await_count == 3
    assert send.call_count == 2
    assert send.call_args_list[0].args[0]['to'] == ['buyer@example.com']
    assert send.call_args_list[1].args[0]['to'] == ['jakejohnson3700@gmail.com']
    assert send.call_args_list[1].args[0]['subject'] == 'New Order #95 - $20.17'


@pytest.mark.parametrize('generation_id', ['castle', 'g/123 &instructions=0"<>'])
def test_order_emails_link_to_landing_model_and_instructions_dialog(monkeypatch, generation_id):
    session = stripe.StripeObject.construct_from({
        'id': 'cs_links', 'metadata': {'generationId': generation_id, 'petId': 'nib'}, 'payment_status': 'paid', 'amount_total': 2500,
        'payment_intent': 'pi_links', 'customer_details': {'email': 'buyer@example.com'},
        'collected_information': {'shipping_details': {'name': 'Builder', 'address': {'line1': '123 Main'}}},
    }, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=AsyncMock(return_value=95), get_generation=AsyncMock(return_value={'name': 'Castle', 'preview_image_url': 'https://example.com/castle.png'})))
    monkeypatch.setenv('RESEND_API_KEY', 'test-only')
    send = Mock()
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)
    asyncio.run(webhook.handle_checkout_session_completed(session))
    assert send.call_count == 2
    for call, recipient, instructions in zip(send.call_args_list, ['buyer@example.com', 'jakejohnson3700@gmail.com'], [True, False]):
        message = call.args[0]
        assert message['to'] == [recipient]
        if instructions:
            assert '/pets/email/nib.png' in message['html']
            assert 'https://example.com/castle.png' in message['html']
        else:
            assert 'castle.png' not in message['html']
        links = [urlparse(link) for link in EmailLinks(message['html']).links]
        model_links = [link for link in links if link.netloc == 'brickbuilder.ai']
        assert len(model_links) == (2 if instructions else 1)
        assert model_links[0].scheme == 'https'
        assert model_links[0].path == '/'
        expected = {'id': [generation_id], 'exact': ['1']}
        assert parse_qs(model_links[0].query) == expected
        if instructions:
            assert model_links[1].path == '/'
            assert parse_qs(model_links[1].query) == {**expected, 'instructions': ['1']}
            assert len(parse_qs(model_links[1].fragment)['access'][0]) == 43


@pytest.mark.parametrize('payment_status', ['unpaid', 'no_payment_required', None])
def test_unpaid_checkout_cannot_issue_an_order_key_or_confirmation(monkeypatch, payment_status):
    session = stripe.StripeObject.construct_from({'id': 'cs_pending', 'payment_status': payment_status}, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    save, send = AsyncMock(), Mock()
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)
    asyncio.run(webhook.handle_checkout_session_completed(session))
    save.assert_not_called()
    send.assert_not_called()


def test_database_failure_requests_a_stripe_retry_instead_of_losing_order_access(monkeypatch):
    from fastapi import HTTPException
    session = stripe.StripeObject.construct_from({'id': 'cs_db_failure', 'payment_status': 'paid',
                                                  'metadata': {'generationId': 'g'}}, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=AsyncMock(side_effect=RuntimeError('database unavailable'))))
    with pytest.raises(HTTPException) as error:
        asyncio.run(webhook.handle_checkout_session_completed(session))
    assert error.value.status_code == 503


@pytest.mark.parametrize('live,selected,environment,queued', [
    (True, True, 'production', True), (False, True, 'production', False),
    (True, False, 'production', False), (True, True, 'staging', False),
])
def test_queue_only_requested_live_postcards(monkeypatch, live, selected, environment, queued):
    monkeypatch.setenv('API_MODE', 'production')
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_NAME', environment)
    monkeypatch.setenv('MYPOSTCARD_ENABLED', 'true')
    for key in ('LINK_SECRET', 'USERNAME', 'PASSWORD', 'API_KEY'):
        monkeypatch.setenv('MYPOSTCARD_' + key, 'x' * 32)
    session = stripe.StripeObject.construct_from({
        'id': 'cs_order', 'livemode': live, 'payment_status': 'paid', 'payment_intent': 'pi',
        'metadata': {'generationId': 'g', 'shipInstructionsPostcard': str(selected).lower()},
    }, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    save = AsyncMock(return_value=None)
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save))
    asyncio.run(webhook.handle_checkout_session_completed(session))
    assert save.call_args.kwargs['queue_postcard'] is queued
    if queued:
        assert save.call_args.kwargs['instructions_key_hash'] == instruction_key_hash(webhook.postcard_key('cs_order'))


@pytest.mark.parametrize('selected,paid,item,amount,expected', [
    (True, True, None, 0, False),
    (True, True, 'unrelated', 399, False),
    (True, True, 'instructions_postcard', 0, False),
    (False, True, 'instructions_postcard', 399, False),
    (True, False, 'instructions_postcard', 399, False),
    (True, True, 'instructions_postcard', 499, True),
    (True, True, 'instructions_postcard', 400, True),
    (True, True, 'instructions_postcard', 200, True),
    (True, True, 'legacy', 399, True),
])
def test_postcard_requires_both_selection_and_payment(monkeypatch, selected, paid, item, amount, expected):
    session = stripe.StripeObject.construct_from({'id': 'cs', 'payment_status': 'paid' if paid else 'unpaid',
             'metadata': {'shipInstructionsPostcard': str(selected).lower()}}, None)
    # A customer's kit can itself be named "Instructions postcard".
    lines = [{'price': {'product': {'name': 'Instructions postcard'}, 'unit_amount': 6000},
              'currency': 'usd', 'quantity': 1, 'amount_total': 6000}]
    if item:
        lines.append({'price': {'product': {'name': 'Instructions postcard',
                      'metadata': {} if item == 'legacy' else {'brickbuilder_item': item}}, 'unit_amount': amount if amount >= 399 else 400},
                      'currency': 'usd', 'quantity': 1, 'amount_total': amount})
    lookup = AsyncMock(return_value=SimpleNamespace(data=lines, has_more=False))
    monkeypatch.setattr(stripe.checkout.Session, 'list_line_items_async', lookup)
    assert asyncio.run(webhook.purchased_postcard(session, 'test-key')) is expected
    assert lookup.await_count == int(selected and paid)


def test_webhook_account_comes_from_the_signing_secret(monkeypatch):
    from src.utils import stripe_accounts

    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET_LIVE", "legacy-signature")
    monkeypatch.setenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE", "atlas-signature")
    event = {"id": "evt_atlas", "livemode": True}

    def verify(payload, signature, secret):
        assert payload == b"webhook"
        if secret != signature:
            raise stripe.SignatureVerificationError("Invalid signature", signature)
        return event

    monkeypatch.setattr(stripe.Webhook, "construct_event", verify)
    assert stripe_accounts.verify_webhook(b"webhook", "atlas-signature") == ("atlas", event)
    assert stripe_accounts.verify_webhook(b"webhook", "legacy-signature") == ("legacy", event)


def test_paid_cart_stores_models_and_emails_one_set_of_instruction_links(monkeypatch):
    manifest = [['first-model', 2], ['second-model', 3]]
    session = stripe.StripeObject.construct_from({
        'id': 'cs_cart', 'metadata': {'generationId': 'first-model', 'quantity': '2',
            'partsListCsvUrl': 'https://example.com/combined.csv', 'cartKits': json.dumps(manifest),
            'shippingMethod': 'fast', 'shippingCents': '500', 'fullPartsCents': '10000',
            'memberDiscountCents': '2000', 'kitPriceWeights': '[4, 6]'},
        'payment_status': 'paid', 'amount_total': 7500, 'payment_intent': 'pi_cart',
        'customer_details': {'email': 'buyer@example.com'},
        'collected_information': {'shipping_details': {'name': 'Builder', 'address': {'line1': '123 Main'}}},
    }, None)
    monkeypatch.setattr(webhook.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    save = AsyncMock(return_value=95)
    monkeypatch.setattr(webhook, 'generation_storage', SimpleNamespace(update_payment_status=save,
        get_generation=AsyncMock(side_effect=[
            {'name': 'Frog', 'preview_image_url': 'https://example.com/frog.png'},
            {'name': 'Castle', 'preview_image_url': 'https://example.com/castle.png'},
        ])))
    monkeypatch.setenv('RESEND_API_KEY', 'test-only')
    send = Mock()
    monkeypatch.setattr(webhook.resend.Emails, 'send', send)

    asyncio.run(webhook.handle_checkout_session_completed(session))

    save.assert_awaited_once()
    assert save.call_args.kwargs['parts_list_csv_url'].endswith('/combined.csv')
    assert save.call_args.kwargs['shipping_info']['cart_kits'] == [
        {'generation_id': 'first-model', 'quantity': 2}, {'generation_id': 'second-model', 'quantity': 3},
    ]
    assert send.call_count == 2
    customer, owner = [call.args[0]['html'] for call in send.call_args_list]
    assert '2 × Frog' in customer and '3 × Castle' in customer
    assert '3 × Castle' in owner and 'combined.csv' not in owner
    assert save.call_args.kwargs['shipping_info']['shipping_method'] == 'fast'
    for text in ['$28.00', '$42.00', '$40.00 less $12.00', '$60.00 less $18.00', '$14.00 each', '$20.00 member savings', '$10.00 promo savings',
                 'Fast shipping', '$5.00', '$75.00']:
        assert text in owner
    links = [urlparse(url) for url in EmailLinks(customer).links]
    purchased = [link for link in links if parse_qs(link.query).get('instructions') == ['1']]
    assert [parse_qs(link.query)['id'][0] for link in purchased] == ['first-model', 'second-model']
    assert len({link.fragment for link in purchased}) == 1
    owner_links = EmailLinks(owner).links
    assert owner_links == ['https://brickbuilder.ai/?id=first-model&exact=1',
                           'https://brickbuilder.ai/?id=second-model&exact=1']
