import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import stripe

from src.utils import billing, credit_packs, purchase_email, stripe_accounts


def obj(data):
    return stripe.StripeObject.construct_from(data, None)


def test_confirmation_content_is_branded_and_escapes_values():
    content = purchase_email.purchase_email_content('plan', '<Builder>', 225, 299, '<invoice>')
    assert '&lt;Builder&gt;' in content['html']
    assert '<invoice>' not in content['html']
    assert '$2.99 USD' in content['text']
    assert 'renews monthly' in content['text']
    assert content['reply_to'] == 'support@brickbuilder.ai'
    assert '#f44336' in content['html']
    credits = purchase_email.purchase_email_content('credits', '753 credits', 753, 1000, 'pi_1')
    assert 'one-time' in credits['text']
    assert 'renews monthly' not in credits['text']


@pytest.mark.parametrize('status', [200, 429, 500])
def test_delivery_deduplicates_and_failure_remains_retryable(monkeypatch, status):
    monkeypatch.setenv('RESEND_API_KEY', 'test-key')
    purchase = {'id': 'pi_1', 'metadata': {}}
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(status, json={'id': 'email_1'})
    def mark(identifier, metadata, **kwargs):
        purchase['metadata'].update(metadata)
    resource = Mock()
    resource.modify.side_effect = mark
    async def send():
        await purchase_email.send_confirmation(resource, purchase, 'buyer@example.test',
            api_key='test', kind='credits', label='753 credits', credits=753,
            amount_cents=1000, transport=httpx.MockTransport(handler))
    if status != 200:
        with pytest.raises(RuntimeError, match='delivery failed'):
            asyncio.run(send())
        resource.modify.assert_not_called()
        assert not purchase['metadata']
    else:
        asyncio.run(send())
        asyncio.run(send())
        assert len(requests) == 1
        resource.modify.assert_called_once()
        assert requests[0].headers['Idempotency-Key'] == 'purchase-confirmation/pi_1'
        payload = json.loads(requests[0].content)
        assert payload['from'] == 'BrickBuilder <no-reply@info.brickbuilder.ai>'
        assert payload['to'] == ['buyer@example.test']
        assert payload['reply_to'] == 'support@brickbuilder.ai'


@pytest.mark.parametrize('delivery_key, reply_status, already_delivered', [
    ('purchase-confirmation/in_1', 200, False),
    ('purchase-confirmation/in_1', 200, True),
    ('purchase-confirmation/in_1', 500, False),
    ('payment-failure/event_1', 200, False),
])
def test_atlas_invoice_delivery_uses_database_without_stripe_write(
        monkeypatch, delivery_key, reply_status, already_delivered):
    monkeypatch.setenv('RESEND_API_KEY', 'test-key')
    table = Mock()
    db = Mock()
    db.table.return_value = table
    monkeypatch.setattr(billing, 'client', lambda: db)
    query = AsyncMock(side_effect=[SimpleNamespace(data=[{}] if already_delivered else []),
                                  SimpleNamespace(data=[]), SimpleNamespace(data=[{}])])
    monkeypatch.setattr(purchase_email, 'execute_query', query)
    write = Mock()
    monkeypatch.setattr(stripe.Invoice, 'modify', write)
    request = Mock(return_value=httpx.Response(reply_status, json={'id': 'email_1'}))

    async def send():
        await purchase_email.send_purchase_email(stripe.Invoice, {'id': 'in_1'}, 'buyer@example.test',
            {'subject': 'Confirmation'}, api_key='read-only', marker=purchase_email.SENT_KEY,
            delivery_key=delivery_key, transport=httpx.MockTransport(request))

    token = stripe_accounts.webhook_account.set(stripe_accounts.ATLAS)
    try:
        if reply_status != 200:
            with pytest.raises(RuntimeError, match='delivery failed'):
                asyncio.run(send())
            table.upsert.assert_not_called()
        else:
            asyncio.run(send())
            if already_delivered:
                request.assert_not_called()
                table.upsert.assert_not_called()
            else:
                asyncio.run(send())
                request.assert_called_once()
                assert request.call_args.args[0].headers['Idempotency-Key'] == delivery_key
                table.upsert.assert_called_once_with({'delivery_key': delivery_key, 'provider_id': 'email_1'},
                    on_conflict='delivery_key', ignore_duplicates=True)
        db.table.assert_called_with('atlas_invoice_email_delivery')
        table.select.return_value.eq.assert_called_with('delivery_key', delivery_key)
        write.assert_not_called()
    finally:
        stripe_accounts.webhook_account.reset(token)


@pytest.mark.parametrize('account', [stripe_accounts.ATLAS, stripe_accounts.LEGACY])
def test_credit_confirmation_records_delivery_without_stripe_write(monkeypatch, account):
    monkeypatch.setenv('RESEND_API_KEY', 'test-key')
    db = Mock()
    table = db.table.return_value
    monkeypatch.setattr(billing, 'client', lambda: db)
    query = AsyncMock(side_effect=[SimpleNamespace(data=[]), RuntimeError('database unavailable'),
        SimpleNamespace(data=[]), SimpleNamespace(data=[]), SimpleNamespace(data=[{}])])
    monkeypatch.setattr(purchase_email, 'execute_query', query)
    write = Mock(side_effect=stripe.PermissionError('PaymentIntent write denied'))
    monkeypatch.setattr(stripe.PaymentIntent, 'modify', write)
    request = Mock(side_effect=lambda req: httpx.Response(200, json={'id': 'email_1'}))
    purchase = {'id': 'pi_1', 'metadata': {}}

    async def send():
        await purchase_email.send_confirmation(stripe.PaymentIntent, purchase, 'buyer@example.test',
            api_key='read-only', kind='credits', label='753 credits', credits=753,
            amount_cents=1000, transport=httpx.MockTransport(request))

    token = stripe_accounts.webhook_account.set(account)
    try:
        with pytest.raises(purchase_email.PurchaseConfirmationError):
            asyncio.run(send())
        asyncio.run(send())
        asyncio.run(send())
        purchase['metadata'][purchase_email.SENT_KEY] = 'previously-recorded-in-stripe'
        asyncio.run(send())
    finally:
        stripe_accounts.webhook_account.reset(token)

    write.assert_not_called()
    db.table.assert_called_with('credit_pack_email_delivery')
    assert query.await_count == 5
    assert request.call_count == 2
    first, retry = [call.args[0] for call in request.call_args_list]
    assert first.headers['Idempotency-Key'] == retry.headers['Idempotency-Key'] == 'purchase-confirmation/pi_1'
    assert first.content == retry.content
    table.upsert.assert_called_with({'delivery_key': 'purchase-confirmation/pi_1', 'provider_id': 'email_1'},
        on_conflict='delivery_key', ignore_duplicates=True)


def test_payment_intent_failure_email_keeps_its_stripe_delivery_marker(monkeypatch):
    monkeypatch.setenv('RESEND_API_KEY', 'test-key')
    db = Mock()
    monkeypatch.setattr(billing, 'client', db)
    write = Mock()
    monkeypatch.setattr(stripe.PaymentIntent, 'modify', write)
    request = Mock(return_value=httpx.Response(200, json={'id': 'email_1'}))

    asyncio.run(purchase_email.send_purchase_email(stripe.PaymentIntent, {'id': 'pi_1'}, 'buyer@example.test',
        {'subject': 'Payment failed'}, api_key='test', marker='bb_failure_test',
        delivery_key='payment-failure/test', transport=httpx.MockTransport(request)))

    db.assert_not_called()
    write.assert_called_once_with('pi_1', metadata={'bb_failure_test': 'email_1'}, api_key='test')


@pytest.mark.parametrize('reason,expected', [('subscription_create', 1), ('subscription_cycle', 0), ('subscription_update', 0)])
def test_only_new_plan_signup_sends_confirmation(monkeypatch, reason, expected):
    send = AsyncMock()
    monkeypatch.setattr(purchase_email, 'send_confirmation', send)
    monkeypatch.setattr(billing, 'stripe_key', lambda: 'test')
    receipt = {'invoice': {'id': 'in_1', 'billing_reason': reason, 'currency': 'usd',
        'amount_paid': 299, 'customer_email': 'buyer@example.test'}, 'plan': billing.PAID_PLANS['builder']}
    asyncio.run(purchase_email.send_plan_confirmation(receipt))
    assert send.await_count == expected


@pytest.mark.parametrize('event_type,expected', [('invoice.paid', 1), ('invoice.payment_failed', 0),
    ('checkout.session.completed', 0), ('checkout.session.async_payment_succeeded', 0), ('customer.subscription.updated', 0)])
def test_paid_invoice_is_the_only_plan_confirmation_trigger(monkeypatch, event_type, expected):
    receipt = {'invoice': {'id': 'in_1'}}
    sync = AsyncMock(return_value=receipt)
    monkeypatch.setattr(billing, 'sync_subscription', sync)
    send = AsyncMock()
    monkeypatch.setattr(purchase_email, 'send_plan_confirmation', send)
    event = obj({'type': event_type, 'livemode': False, 'data': {'object': {
        'id': 'in_1', 'mode': 'subscription', 'subscription': 'sub_1',
        'parent': {'subscription_details': {'subscription': 'sub_1'}}}}})
    monkeypatch.setattr(billing, 'live_mode', lambda: False)
    asyncio.run(billing.handle_billing_event(event))
    sync.assert_awaited_once()
    assert send.await_count == expected


@pytest.mark.parametrize('error_name, attempts, succeeds', [
    ('concurrent_idempotent_requests', 2, True),
    ('concurrent_idempotent_requests', 3, False),
    ('invalid_idempotent_request', 1, False),
])
def test_resend_retries_only_concurrent_conflicts(monkeypatch, error_name, attempts, succeeds):
    monkeypatch.setenv('RESEND_API_KEY', 'test-key')
    monkeypatch.setattr(purchase_email, 'CONCURRENT_RETRY_DELAYS', (0, 0))
    responses = [httpx.Response(409, json={'name': error_name}) for _ in range(attempts)]
    if succeeds:
        responses[-1] = httpx.Response(200, json={'id': 'email_1'})
    request = Mock(side_effect=responses)
    resource = Mock()
    send = purchase_email.send_confirmation(resource, {'id': 'pi_1'}, 'buyer@example.test',
        api_key='test', kind='credits', label='Builder', credits=225, amount_cents=299,
        transport=httpx.MockTransport(request))

    if succeeds:
        asyncio.run(send)
        resource.modify.assert_called_once_with('pi_1',
            metadata={purchase_email.SENT_KEY: 'email_1'}, api_key='test')
    else:
        with pytest.raises(purchase_email.PurchaseConfirmationError, match='delivery failed'):
            asyncio.run(send)
        resource.modify.assert_not_called()

    assert request.call_count == attempts
    sent = [call.args[0] for call in request.call_args_list]
    assert {r.headers['Idempotency-Key'] for r in sent} == {'purchase-confirmation/pi_1'}
    assert len({r.content for r in sent}) == 1


@pytest.mark.parametrize('status,refund,notify,expected', [('succeeded', 0, True, 1),
    ('processing', 0, True, 0), ('succeeded', 100, True, 0), ('succeeded', 0, False, 0)])
def test_credit_confirmation_requires_paid_unrefunded_webhook(monkeypatch, status, refund, notify, expected):
    user = '00000000-0000-4000-8000-000000000001'
    monkeypatch.setattr(billing, 'stripe_key', lambda: 'test')
    monkeypatch.setattr(billing, 'live_mode', lambda: False)
    grant = AsyncMock()
    monkeypatch.setattr(billing, 'rpc', grant)
    payment = obj({'id': 'pi_1', 'metadata': {'integration': credit_packs.TAG,
        'brickbuilder_user_id': user, 'pack_key': 'builder'}, 'livemode': False,
        'currency': 'usd', 'amount': 1080, 'status': status,
        'latest_charge': {'paid': True, 'amount_refunded': refund}})
    monkeypatch.setattr(stripe.PaymentIntent, 'retrieve', lambda *a, **kw: payment)
    async def after_grant(*args, **kwargs):
        grant.assert_awaited_once()
    send = AsyncMock(side_effect=after_grant)
    monkeypatch.setattr(purchase_email, 'send_confirmation', send)
    asyncio.run(credit_packs.reconcile('pi_1', user,
        confirmation_email='buyer@example.test' if notify else None))
    assert send.await_count == expected


def test_credit_webhook_uses_verified_checkout_recipient(monkeypatch):
    monkeypatch.setattr(billing, 'live_mode', lambda: False)
    monkeypatch.setattr(billing, 'stripe_key', lambda: 'test')
    session = obj({'id': 'cs_1', 'livemode': False, 'payment_intent': 'pi_1',
        'client_reference_id': 'user_1', 'metadata': {'integration': credit_packs.TAG},
        'customer_details': {'email': 'verified@example.test'}})
    monkeypatch.setattr(stripe.checkout.Session, 'retrieve', lambda *a, **kw: session)
    reconcile = AsyncMock()
    monkeypatch.setattr(credit_packs, 'reconcile', reconcile)
    event = obj({'type': 'checkout.session.completed', 'livemode': False,
        'data': {'object': {'id': 'cs_1', 'metadata': {'integration': credit_packs.TAG}}}})
    assert asyncio.run(credit_packs.event(event))
    reconcile.assert_awaited_once_with('pi_1', 'user_1', confirmation_email='verified@example.test')
    session.livemode = True
    with pytest.raises(ValueError, match='mode mismatch'):
        asyncio.run(credit_packs.event(event))


@pytest.mark.parametrize('reason,kind', [('subscription_create', 'plan'), ('subscription_cycle', 'renewal')])
def test_failed_invoice_uses_stripe_decline_reason(monkeypatch, reason, kind):
    from src.utils import payment_failure_email as failure

    failed = {'id': 'in_1', 'billing_reason': reason, 'attempt_count': 7, 'parent': {
        'subscription_details': {'metadata': {'integration': billing.BILLING_TAG}}}}
    event = obj({'id': 'evt_7', 'type': 'invoice.payment_failed', 'livemode': True,
                 'data': {'object': failed}})
    invoice = obj({**failed, 'status': 'open', 'livemode': True, 'customer_email': 'buyer@example.test',
        'payments': {'data': [{'is_default': True, 'payment': {'payment_intent': {
            'last_payment_error': {'code': 'card_declined', 'decline_code': 'insufficient_funds'}
        }}}]}})
    monkeypatch.setattr(billing, 'live_mode', lambda: True)
    monkeypatch.setattr(billing, 'stripe_key', lambda: 'test')
    monkeypatch.setattr(stripe.Invoice, 'retrieve', Mock(return_value=invoice))
    send = AsyncMock()
    monkeypatch.setattr(failure, 'notify', send)
    asyncio.run(failure.handle_failure(event))
    send.assert_awaited_once_with(stripe.Invoice, invoice, 'buyer@example.test', kind,
        {'code': 'card_declined', 'decline_code': 'insufficient_funds'}, 'in_1' if kind == 'renewal' else 'evt_7', 'test')

    for status, attempt in [('paid', 7), ('open', 8)]:
        invoice.status = status
        invoice.attempt_count = attempt
        send.reset_mock()
        asyncio.run(failure.handle_failure(event))
        send.assert_not_awaited()


def test_renewal_retries_share_delivery_key_until_next_invoice(monkeypatch):
    from src.utils import payment_failure_email as failure

    monkeypatch.setattr(billing, 'live_mode', lambda: True)
    monkeypatch.setattr(billing, 'stripe_key', lambda: 'test')
    retrieve = Mock()
    monkeypatch.setattr(stripe.Invoice, 'retrieve', retrieve)
    send = AsyncMock()
    monkeypatch.setattr(failure, 'send_purchase_email', send)
    for number, (invoice_id, attempt) in enumerate([('in_1', 1), ('in_1', 2), ('in_2', 1)]):
        invoice = {'id': invoice_id, 'billing_reason': 'subscription_cycle', 'attempt_count': attempt,
                   'parent': {'subscription_details': {'metadata': {'integration': billing.BILLING_TAG}}}}
        retrieve.return_value = obj({**invoice, 'status': 'open', 'livemode': True,
                                     'customer_email': 'buyer@example.test'})
        event = obj({'id': f'evt_{number}', 'type': 'invoice.payment_failed', 'livemode': True,
                     'data': {'object': invoice}})
        asyncio.run(failure.handle_failure(event))

    for field in ('marker', 'delivery_key'):
        first, retry, next_month = [call.kwargs[field] for call in send.await_args_list]
        assert first == retry
        assert next_month != first


@pytest.mark.parametrize('metadata,kind', [({'generationId': 'kit_1'}, 'kit'),
    ({'integration': credit_packs.TAG}, 'credits'), ({'integration': 'unrelated'}, None)])
def test_failed_checkout_routes_only_brickbuilder_one_time_purchases(monkeypatch, metadata, kind):
    from src.utils import payment_failure_email as failure

    event = obj({'id': 'evt_failed', 'type': 'payment_intent.payment_failed', 'livemode': True,
        'data': {'object': {'id': 'pi_1', 'latest_charge': 'ch_1',
            'last_payment_error': {'code': 'expired_card'}}}})
    session = obj({'mode': 'payment', 'livemode': True, 'payment_status': 'unpaid',
                   'customer_email': 'buyer@example.test', 'metadata': metadata})
    charge = obj({'id': 'ch_1'})
    monkeypatch.setattr(billing, 'live_mode', lambda: True)
    monkeypatch.setattr(billing, 'stripe_key', lambda: 'test')
    sessions = Mock(return_value=obj({'data': [session]}))
    monkeypatch.setattr(stripe.checkout.Session, 'list', sessions)
    monkeypatch.setattr(stripe.Charge, 'retrieve', Mock(return_value=charge))
    send = AsyncMock()
    monkeypatch.setattr(failure, 'notify', send)

    asyncio.run(failure.handle_failure(event))
    sessions.assert_called_once_with(payment_intent='pi_1', limit=1, api_key='test')
    if kind:
        send.assert_awaited_once_with(stripe.Charge, charge, 'buyer@example.test', kind,
            {'code': 'expired_card'}, 'ch_1', 'test')
    else:
        send.assert_not_awaited()

    send.reset_mock()
    session.mode = 'subscription'
    asyncio.run(failure.handle_failure(event))
    send.assert_not_awaited()

    sessions.reset_mock()
    event.livemode = False
    asyncio.run(failure.handle_failure(event))
    sessions.assert_not_called()


@pytest.mark.parametrize('kind', ['plan', 'renewal', 'kit', 'credits'])
def test_failure_email_shares_purchase_branding_and_uses_customer_safe_reasons(kind):
    from src.utils import payment_failure_email as failure

    content = failure.failure_content(kind, {'decline_code': 'fraudulent', 'code': 'card_declined',
                                               'message': 'private processor message'})
    assert content['reply_to'] == 'support@brickbuilder.ai'
    for body in (content['html'], content['text']):
        assert 'The card was declined.' in body
        assert 'private processor message' not in body
        assert 'fraudulent' not in body
        assert 'support@brickbuilder.ai' in body
    assert '#f44336' in content['html']
    assert ('brickbuilder.ai/billing' in content['text']) is (kind != 'kit')


def test_failed_charge_uses_a_distinct_delivery_marker_per_attempt(monkeypatch):
    from src.utils import payment_failure_email as failure

    send = AsyncMock()
    monkeypatch.setattr(failure, 'send_purchase_email', send)
    for attempt in ('ch_1', 'ch_1', 'ch_2'):
        asyncio.run(failure.notify(stripe.Charge, {'id': attempt}, 'buyer@example.test',
                                   'kit', {}, attempt, 'test'))
    first, duplicate, later = [call.kwargs for call in send.await_args_list]
    assert first == duplicate
    assert first['marker'] != later['marker']
    assert first['delivery_key'] != later['delivery_key']
