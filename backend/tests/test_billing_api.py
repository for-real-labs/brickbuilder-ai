import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
import stripe
from fastapi import HTTPException
from pydantic import ValidationError

from src.utils import billing
from src.utils.auth import deduct_credits
from src.utils.generation_storage import GenerationStorage
from src.requests.billing import CheckoutRequest, PortalRequest, SyncRequest


def obj(data):
    return stripe.StripeObject.construct_from(data, None)


@pytest.fixture
def identity():
    return {'authenticated':True,'user_id':str(uuid4()),'user_email':'builder@example.test'}


@pytest.fixture
def subscription(identity):
    now=int(datetime.now(timezone.utc).timestamp())
    return obj({'id':'sub_test','livemode':False,'customer':'cus_test','status':'active',
        'metadata':{'integration':billing.BILLING_TAG,'brickbuilder_user_id':identity['user_id']},
        'cancel_at_period_end':False,
        'items':{'data':[{'id':'si_test','quantity':1,'current_period_start':now-60,'current_period_end':now+3600,
            'price':{'id':'price_test','lookup_key':billing.lookup_key('builder'),'unit_amount':299,'currency':'usd','recurring':{'interval':'month','interval_count':1}}}]},
        'latest_invoice':{'id':'in_test','status':'paid','livemode':False,
            'parent':{'subscription_details':{'subscription':'sub_test'}},
            'lines':{'data':[{'pricing':{'price_details':{'price':'price_test'}}}]}}})


@pytest.fixture(autouse=True)
def test_mode(monkeypatch):
    monkeypatch.setenv('API_MODE','local')
    monkeypatch.setenv('STRIPE_SECRET_KEY','test-only')


@pytest.mark.parametrize('identity',[{}, {'authenticated':True,'is_anonymous':True}, {'authenticated':True,'is_developer':True}, {'authenticated':True,'user_id':'bad'}])
def test_account_requires_verified_identity(identity):
    with pytest.raises(HTTPException) as error:
        billing.account_id(identity)
    assert error.value.status_code==401


def test_client_cannot_override_price_owner_redirect_or_cancel_mode():
    for extras in ({'price':1},{'user_id':str(uuid4())},{'return_url':'https://evil.test'}):
        with pytest.raises(ValidationError): CheckoutRequest(plan_key='builder',**extras)
    with pytest.raises(ValidationError): CheckoutRequest(plan_key='unknown')
    with pytest.raises(ValidationError): PortalRequest(action='immediately')
    with pytest.raises(ValidationError): SyncRequest(session_id='https://evil.test')


@pytest.mark.parametrize('change', [None,'unpaid','different_price','wrong_mode','wrong_customer'])
def test_only_verified_paid_matching_invoices_grant_credits(monkeypatch,identity,subscription,change):
    if change=='unpaid': subscription.latest_invoice.status='open'
    if change=='different_price': subscription.latest_invoice.lines.data[0].pricing.price_details.price='other'
    if change=='wrong_mode': subscription.livemode=True
    if change=='wrong_customer': subscription.customer='cus_other'
    monkeypatch.setattr(billing.stripe.Subscription,'retrieve',Mock(return_value=subscription))
    monkeypatch.setattr(billing,'wallet',AsyncMock(return_value={'stripe_customer_id':'cus_test','stripe_subscription_id':'sub_test'}))
    grant=AsyncMock(); monkeypatch.setattr(billing,'rpc',grant)
    if change in ('wrong_mode','wrong_customer'):
        with pytest.raises(ValueError): asyncio.run(billing.sync_subscription('sub_test'))
        grant.assert_not_called()
    else:
        asyncio.run(billing.sync_subscription('sub_test'))
        assert grant.call_args.kwargs['p_invoice']==('in_test' if change is None else None)
        assert grant.call_args.kwargs['p_allowance']==(225 if change is None else None)


def test_subscription_checkout_never_reaches_physical_order_processing(monkeypatch):
    sync=AsyncMock();monkeypatch.setattr(billing,'sync_subscription',sync)
    event=obj({'type':'checkout.session.completed','livemode':False,'data':{'object':{'id':'cs_1','mode':'subscription','subscription':'sub_1'}}})
    assert asyncio.run(billing.handle_billing_event(event))
    sync.assert_awaited_once_with('sub_1')
    event.data.object.mode='payment'
    assert not asyncio.run(billing.handle_billing_event(event))


def test_foreign_checkout_cannot_be_synced(monkeypatch,identity):
    monkeypatch.setattr(billing.stripe.checkout.Session,'retrieve',Mock(return_value=obj({'client_reference_id':str(uuid4()),'metadata':{'integration':billing.BILLING_TAG},'livemode':False})))
    sync=AsyncMock();monkeypatch.setattr(billing,'sync_subscription',sync)
    with pytest.raises(HTTPException) as error: asyncio.run(billing.sync_checkout(identity,'cs_foreign'))
    assert error.value.status_code==403
    sync.assert_not_called()


@pytest.mark.parametrize('change, confirmed, converted', [
    (None, True, True), ('open_session', False, False), ('unpaid_session', False, False),
    ('unpaid_invoice', False, False), ('free_invoice', True, False),
    ('renewal', True, False), ('different_invoice', True, False),
])
def test_checkout_conversion_requires_the_first_paid_subscription_invoice(
        monkeypatch, identity, subscription, change, confirmed, converted):
    session = obj({
        'client_reference_id': identity['user_id'], 'metadata': {'integration': billing.BILLING_TAG},
        'livemode': False, 'mode': 'subscription', 'subscription': subscription.id,
        'status': 'complete', 'payment_status': 'paid', 'invoice': subscription.latest_invoice.id,
    })
    invoice = subscription.latest_invoice
    invoice.billing_reason = 'subscription_create'
    invoice.amount_paid = 299
    if change == 'open_session': session.status = 'open'
    if change == 'unpaid_session': session.payment_status = 'unpaid'
    if change == 'unpaid_invoice': invoice.status = 'open'
    if change == 'free_invoice': invoice.amount_paid = 0
    if change == 'renewal': invoice.billing_reason = 'subscription_cycle'
    if change == 'different_invoice': session.invoice = 'in_other'

    monkeypatch.setattr(billing.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    monkeypatch.setattr(billing.stripe.Subscription, 'retrieve', Mock(return_value=subscription))
    monkeypatch.setattr(billing, 'wallet', AsyncMock(return_value={'stripe_customer_id': subscription.customer}))
    monkeypatch.setattr(billing, 'rpc', AsyncMock())
    monkeypatch.setattr(billing, 'account', AsyncMock(return_value={'has_subscription': True}))

    result = asyncio.run(billing.sync_checkout(identity, 'cs_test'))
    assert result['subscription_checkout_confirmed'] is confirmed
    assert result.get('subscription_transaction_id') == (invoice.id if converted else None)


def test_duplicate_checkout_requests_are_rejected_before_stripe(monkeypatch,identity):
    monkeypatch.setattr(billing,'require_enabled',AsyncMock())
    monkeypatch.setattr(billing,'capacity',AsyncMock(return_value={'checkout_available':True}))
    monkeypatch.setattr(billing,'rpc',AsyncMock(return_value=False))
    create=Mock();monkeypatch.setattr(billing.stripe.checkout.Session,'create',create)
    with pytest.raises(HTTPException) as error: asyncio.run(billing.checkout(identity,'builder'))
    assert error.value.status_code==409
    create.assert_not_called()


def test_cancellation_uses_customer_bound_stripe_confirmation(monkeypatch,identity):
    monkeypatch.setattr(billing,'wallet',AsyncMock(return_value={'stripe_customer_id':'cus_owner','stripe_subscription_id':'sub_owner'}))
    monkeypatch.setattr(billing,'settings',AsyncMock(return_value={'test_portal_id':'bpc_test'}))
    create=Mock(return_value=SimpleNamespace(url='https://billing.stripe.com/p/session/test'))
    monkeypatch.setattr(billing.stripe.billing_portal.Session,'create',create)
    asyncio.run(billing.portal(identity,cancel=True))
    assert create.call_args.kwargs['customer']=='cus_owner'
    assert create.call_args.kwargs['flow_data']=={'type':'subscription_cancel','subscription_cancel':{'subscription':'sub_owner'}}


def test_expired_monthly_credits_do_not_appear_spendable():
    row={'period_start':'2026-01-01T00:00:00Z','period_end':(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),
        'plan_key':'creator','monthly_credits':100,'monthly_remaining':20,'bonus_remaining':3,
        'subscription_status':'past_due','cancel_at_period_end':False}
    result=billing.public_wallet(row)
    assert result['credits_remaining']==3 and result['monthly_remaining']==0


def test_exhausted_wallet_returns_actionable_payment_required():
    class Table:
        def insert(self,data):return self
        def execute(self):raise ValueError('BB_CREDITS_EXHAUSTED')
    storage=GenerationStorage.__new__(GenerationStorage)
    storage.client=SimpleNamespace(table=lambda _:Table())
    with pytest.raises(HTTPException) as error:
        asyncio.run(storage.create_generation(str(uuid4()),'authenticated','cube',40))
    assert error.value.status_code==402 and 'monthly plan' in error.value.detail


def test_provider_success_does_not_charge_a_second_time():
    identity={'is_anonymous':False,'is_developer':False,'user_email':'builder@example.test'}
    assert asyncio.run(deduct_credits(identity,identity)) is identity


def test_capacity_blocks_new_checkout_before_any_stripe_mutation(monkeypatch,identity):
    monkeypatch.setattr(billing,'require_enabled',AsyncMock())
    monkeypatch.setattr(billing,'capacity',AsyncMock(return_value={'checkout_available':False}))
    create=Mock();monkeypatch.setattr(billing.stripe.checkout.Session,'create',create)
    with pytest.raises(HTTPException) as error: asyncio.run(billing.checkout(identity,'builder'))
    assert error.value.status_code==503
    create.assert_not_called()


def test_preserved_bonus_total_is_not_the_spendable_balance():
    row={'period_start':'2026-01-01T00:00:00Z','period_end':'2099-01-01T00:00:00Z',
         'plan_key':'free','monthly_credits':300,'monthly_remaining':2,'bonus_remaining':100,
         'bonus_used':4,'subscription_status':'none','cancel_at_period_end':False}
    result=billing.public_wallet(row)
    assert result['bonus_remaining']==100 and result['bonus_available']==1
    assert result['credits_remaining']==3


@pytest.mark.parametrize('code,status', [('BB_SIGN_IN_REQUIRED',403),('BB_AI_CAPACITY',503),('BB_BILLING_VERSION',503)])
def test_admission_errors_are_safe_and_actionable(code,status):
    class Table:
        def insert(self,data):return self
        def execute(self):raise ValueError(code)
    storage=GenerationStorage.__new__(GenerationStorage)
    storage.client=SimpleNamespace(table=lambda _:Table())
    with pytest.raises(HTTPException) as error: asyncio.run(storage.create_generation(str(uuid4()),'authenticated','cube',40))
    assert error.value.status_code==status


@pytest.mark.parametrize('plan,status,remaining_days,allowed', [
    ('free','none',30,False), ('builder','active',30,True), ('creator','active',30,True),
    ('master','active',30,True), ('builder','active',-1,False),
    ('creator','canceled',30,False), ('builder','past_due',1,True), ('builder','unpaid',1,False),
])
def test_paid_features_follow_paid_period_not_credit_balance(plan,status,remaining_days,allowed):
    row={'plan_key':plan,'subscription_status':status,'monthly_remaining':0,
         'cancel_at_period_end':True,
         'period_end':(datetime.now(timezone.utc)+timedelta(days=remaining_days)).isoformat()}
    assert billing.has_paid_features(row) is allowed


def test_retired_master_cannot_be_selected_but_existing_invoices_still_reconcile(monkeypatch,identity,subscription):
    assert [p['key'] for p in billing.PLANS]==['builder','creator']
    with pytest.raises(ValidationError): CheckoutRequest(plan_key='master')
    with pytest.raises(HTTPException) as error: asyncio.run(billing.price_for('master'))
    assert error.value.status_code==400
    subscription['items'].data[0].price.lookup_key=billing.lookup_key('master')
    subscription['items'].data[0].price.unit_amount=3900
    monkeypatch.setattr(billing.stripe.Subscription,'retrieve',Mock(return_value=subscription))
    monkeypatch.setattr(billing,'wallet',AsyncMock(return_value={'stripe_customer_id':'cus_test','stripe_subscription_id':'sub_test'}))
    grant=AsyncMock();monkeypatch.setattr(billing,'rpc',grant)
    asyncio.run(billing.sync_subscription('sub_test'))
    assert grant.call_args.kwargs['p_plan']=='master'
    assert grant.call_args.kwargs['p_allowance']==1000


@pytest.mark.parametrize('caller,plan', [('guest','free'),('member','free'),('member','builder'),('member','creator')])
def test_instruction_endpoint_is_free_without_billing_lookups(monkeypatch,identity,caller,plan):
    from fastapi.testclient import TestClient
    from fastapi.responses import Response
    from src import api
    from src.utils import auth
    monkeypatch.setattr(billing,'local_unmetered',lambda:False)
    monkeypatch.setattr(billing,'ordered_instruction_models',AsyncMock(return_value=[]))
    monkeypatch.setattr(billing,'settings',AsyncMock(return_value={'enabled':True}))
    wallet=AsyncMock(return_value={'plan_key':plan,'subscription_status':'active' if plan!='free' else 'none',
        'period_end':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()})
    monkeypatch.setattr(billing,'wallet',wallet)
    steps=AsyncMock(return_value=Response('steps',headers={'Cache-Control':'private, no-store'}))
    monkeypatch.setattr(api,'get_build_instructions',steps)
    who=identity if caller=='member' else {'authenticated':False,'is_anonymous':True}
    api.app.dependency_overrides[auth.get_optional_identity]=lambda:who
    try:
        response=TestClient(api.app).get(f'/generation/{uuid4()}/build-instructions.ldr')
        assert response.status_code == 200
        steps.assert_awaited_once()
        wallet.assert_not_called()
    finally: api.app.dependency_overrides.clear()


def test_plan_configuration_errors_do_not_grant_unmetered_features(monkeypatch):
    from src.requests.billing import plans
    monkeypatch.setattr(billing,'local_unmetered',lambda:False)
    monkeypatch.setattr(billing,'settings',AsyncMock(side_effect=RuntimeError('offline')))
    result=asyncio.run(plans())
    assert result['ready'] is False and result['enabled'] is False
    with pytest.raises(RuntimeError): asyncio.run(billing.require_paid_features({'authenticated':False}))


def test_local_and_deliberately_disabled_billing_preserve_unmetered_features(monkeypatch):
    monkeypatch.setattr(billing,'local_unmetered',lambda:True)
    config=AsyncMock(side_effect=AssertionError('local development has no database'))
    monkeypatch.setattr(billing,'settings',config)
    asyncio.run(billing.require_paid_features({}))
    config.assert_not_called()
    monkeypatch.setattr(billing,'local_unmetered',lambda:False)
    monkeypatch.setattr(billing,'settings',AsyncMock(return_value={'enabled':False}))
    asyncio.run(billing.require_paid_features({}))


@pytest.fixture
def order_database(monkeypatch):
    """Filter order fixtures using the same ownership fields as PostgREST."""
    rows = []

    class Query:
        def __init__(self):
            self.filters = {}
            self.max_rows = None

        def select(self, columns):
            assert 'generations!inner(user_id,user_type)' in columns
            return self

        def eq(self, field, value):
            self.filters[field] = value
            return self

        def limit(self, count):
            self.max_rows = count
            return self

        def execute(self):
            matching = [row for row in rows if all(row.get(key) == value for key, value in self.filters.items())]
            return SimpleNamespace(data=matching[:self.max_rows])

    monkeypatch.setattr(billing, 'client', lambda: SimpleNamespace(table=lambda name: Query()))
    return rows


def test_instruction_endpoint_survives_billing_outage(monkeypatch):
    from fastapi.testclient import TestClient
    from fastapi.responses import Response
    from src import api

    config = AsyncMock(side_effect=RuntimeError('offline'))
    monkeypatch.setattr(billing, 'settings', config)
    steps = AsyncMock(return_value=Response('steps'))
    monkeypatch.setattr(api, 'get_build_instructions', steps)
    model_id = str(uuid4())
    response = TestClient(api.app).get(f'/generation/{model_id}/build-instructions.ldr')
    assert response.status_code == 200
    steps.assert_awaited_once_with(model_id)
    config.assert_not_called()


def test_ordered_model_list_deduplicates_active_orders_and_ignores_other_accounts(identity, order_database):
    model_id = str(uuid4())
    order = {'generation_id': model_id, 'generations.user_id': identity['user_id'],
             'generations.user_type': 'authenticated', 'cancelled': False}
    order_database.extend([order, order.copy(), {**order, 'generation_id': str(uuid4()), 'cancelled': True},
                          {**order, 'generation_id': str(uuid4()), 'generations.user_id': str(uuid4())}])
    assert asyncio.run(billing.ordered_instruction_models(identity['user_id'])) == [model_id]


def test_account_exposes_order_access_independently_of_subscription(monkeypatch, identity):
    row = {'period_start': '2026-01-01T00:00:00Z', 'period_end': '2026-02-01T00:00:00Z',
           'plan_key': 'free', 'monthly_credits': 300, 'monthly_remaining': 0, 'bonus_remaining': 0,
           'subscription_status': 'none', 'cancel_at_period_end': False}
    monkeypatch.setattr(billing, 'wallet', AsyncMock(return_value=row))
    monkeypatch.setattr(billing, 'client', Mock())
    monkeypatch.setattr(billing, 'execute_query', AsyncMock(return_value=SimpleNamespace(data=[])))
    monkeypatch.setattr(billing, 'settings', AsyncMock(return_value={'enabled': True, 'policy_version': 2}))
    monkeypatch.setattr(billing, 'capacity', AsyncMock(return_value={}))
    orders = AsyncMock(return_value=[str(uuid4())])
    monkeypatch.setattr(billing, 'ordered_instruction_models', orders)
    result = asyncio.run(billing.account(identity))
    assert result['ordered_instruction_models'] == orders.return_value
    assert result['paid_features'] is False
    orders.assert_awaited_once_with(identity['user_id'])


@pytest.mark.parametrize('plan,cents', [('builder',900), ('creator',1900)])
def test_retired_prices_still_reconcile(monkeypatch, subscription, plan, cents):
    subscription['items'].data[0].price.lookup_key=f'brickbuilder_{plan}_monthly_v3'
    subscription['items'].data[0].price.unit_amount=cents
    monkeypatch.setattr(billing.stripe.Subscription,'retrieve',Mock(return_value=subscription))
    monkeypatch.setattr(billing,'wallet',AsyncMock(return_value={'stripe_customer_id':'cus_test'}))
    grant=AsyncMock(); monkeypatch.setattr(billing,'rpc',grant)
    asyncio.run(billing.sync_subscription('sub_test'))
    assert grant.call_args.kwargs['p_allowance'] == billing.PAID_PLANS[plan]['credits']

@pytest.fixture
def plan_checkout(monkeypatch):
    monkeypatch.setattr(billing, 'require_enabled', AsyncMock())
    monkeypatch.setattr(billing, 'capacity', AsyncMock(return_value={'checkout_available': True}))
    monkeypatch.setattr(billing, 'rpc', AsyncMock(return_value=True))
    monkeypatch.setattr(billing, 'wallet', AsyncMock(return_value={'stripe_customer_id': 'cus_owner'}))
    monkeypatch.setattr(billing.stripe.Subscription, 'list', Mock(return_value=obj({'data': []})))
    monkeypatch.setattr(billing.stripe.checkout.Session, 'list', Mock(return_value=obj({'data': []})))
    monkeypatch.setattr(billing, 'price_for', AsyncMock(return_value=obj({'id': 'price_builder'})))
    create = Mock(return_value=obj({'id': 'cs_new', 'client_secret': 'cs_secret', 'url': 'https://checkout.stripe.com/test'}))
    monkeypatch.setattr(billing.stripe.checkout.Session, 'create', create)
    return create


def test_custom_subscription_checkout_uses_owned_server_price_without_shipping(plan_checkout, identity):
    result = asyncio.run(billing.checkout(identity, 'builder', 'elements'))
    assert result == {'session_id': 'cs_new', 'client_secret': 'cs_secret'}
    params = plan_checkout.call_args.kwargs
    assert params['ui_mode'] == 'elements' and params['mode'] == 'subscription'
    assert params['stripe_version'] == '2026-09-30.endive'
    assert params['allowed_payment_method_types'] == ['card']
    assert 'payment_method_types' not in params
    assert params['customer'] == 'cus_owner' and params['client_reference_id'] == identity['user_id']
    assert params['line_items'] == [{'price': 'price_builder', 'quantity': 1}]
    assert params['return_url'].endswith('/billing?checkout=success&session_id={CHECKOUT_SESSION_ID}')
    assert not {'success_url', 'cancel_url', 'shipping_address_collection', 'customer_update'} & params.keys()
    billing.rpc.assert_awaited_with('billing_checkout_lock', p_user_id=identity['user_id'], p_live=False, p_acquire=False)


@pytest.mark.parametrize('old_mode', ['hosted', 'elements'])
def test_custom_checkout_reuses_only_matching_mode(plan_checkout, monkeypatch, identity, old_mode):
    old = obj({'id': 'cs_old', 'client_secret': 'old_secret', 'url': 'https://checkout.stripe.com/old',
        'mode': 'subscription', 'ui_mode': old_mode, 'metadata': {'integration': billing.BILLING_TAG, 'plan_key': 'builder'}})
    monkeypatch.setattr(billing.stripe.checkout.Session, 'list', Mock(return_value=obj({'data': [old]})))
    expire = Mock(); monkeypatch.setattr(billing.stripe.checkout.Session, 'expire', expire)
    result = asyncio.run(billing.checkout(identity, 'builder', 'elements'))
    if old_mode == 'elements':
        assert result == {'session_id': 'cs_old', 'client_secret': 'old_secret'}
        plan_checkout.assert_not_called(); expire.assert_not_called()
    else:
        assert result['session_id'] == 'cs_new'
        expire.assert_called_once_with('cs_old', api_key='test-only')


def test_custom_checkout_does_not_open_portal_or_duplicate_an_existing_subscription(plan_checkout, monkeypatch, identity):
    monkeypatch.setattr(billing.stripe.Subscription, 'list', Mock(return_value=obj({'data': [{'id': 'sub_existing', 'status': 'active'}]})))
    monkeypatch.setattr(billing, 'sync_subscription', AsyncMock())
    portal = AsyncMock(); monkeypatch.setattr(billing, 'portal', portal)
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.checkout(identity, 'creator', 'elements'))
    assert error.value.status_code == 409
    plan_checkout.assert_not_called(); portal.assert_not_called()


def test_subscription_checkout_modes_are_validated_and_hosted_clients_still_work(plan_checkout, identity):
    assert CheckoutRequest(plan_key='builder').ui_mode == 'hosted'
    with pytest.raises(ValidationError): CheckoutRequest(plan_key='builder', ui_mode='unknown')
    assert asyncio.run(billing.checkout(identity, 'builder'))['url'].startswith('https://checkout.stripe.com/')
    assert 'success_url' in plan_checkout.call_args.kwargs


@pytest.mark.parametrize('plan', ['builder', 'creator'])
@pytest.mark.parametrize('ui_mode', ['hosted', 'elements'])
def test_subscription_checkout_omits_custom_renewal_notice(plan_checkout, identity, plan, ui_mode):
    asyncio.run(billing.checkout(identity, plan, ui_mode))
    params = plan_checkout.call_args.kwargs
    assert 'custom_text' not in params


def test_external_tester_gets_builder_without_creating_a_stripe_customer(monkeypatch, identity):
    row = {'external_tester': True, 'plan_key': 'free', 'subscription_status': 'none',
           'period_start': '2026-01-01T00:00:00Z', 'period_end': '2099-01-01T00:00:00Z',
           'monthly_credits': 225, 'monthly_remaining': 0, 'bonus_remaining': 0,
           'cancel_at_period_end': False}
    assert billing.has_paid_features(row)
    public = billing.public_wallet(row)
    assert (public['plan_key'], public['subscription_provider']) == ('builder', 'external_tester')
    assert public['has_subscription']
    assert public['trial_expires_at'] is None
    assert billing.public_wallet({**row, 'external_tester_expires_at': '2099-01-01T00:00:00Z'})['trial_expires_at'] == '2099-01-01T00:00:00Z'

    monkeypatch.setattr(billing, 'require_enabled', AsyncMock())
    monkeypatch.setattr(billing, 'capacity', AsyncMock(return_value={'checkout_available': True}))
    monkeypatch.setattr(billing, 'wallet', AsyncMock(return_value=row))
    monkeypatch.setattr(billing, 'rpc', AsyncMock(return_value=True))
    create = Mock()
    monkeypatch.setattr(billing.stripe.Customer, 'create', create)
    with pytest.raises(HTTPException, match='tester access'):
        asyncio.run(billing.checkout(identity, 'builder'))
    create.assert_not_called()


@pytest.mark.parametrize('ui_mode', ['hosted', 'elements'])
@pytest.mark.parametrize('cancelled', [True, False])
def test_rejoining_same_plan_preserves_subscription_and_billing_date(
        plan_checkout, monkeypatch, identity, subscription, ui_mode, cancelled):
    subscription.customer = 'cus_owner'
    subscription.cancel_at_period_end = cancelled
    monkeypatch.setattr(billing.stripe.Subscription, 'list', Mock(return_value=obj({'data': [subscription]})))
    sync = AsyncMock(); monkeypatch.setattr(billing, 'sync_subscription', sync)
    modify = Mock(); monkeypatch.setattr(billing.stripe.Subscription, 'modify', modify)
    result = asyncio.run(billing.checkout(identity, 'builder', ui_mode))
    assert result == {'url': billing.site_url() + '/billing'}
    if cancelled:
        modify.assert_called_once_with('sub_test', cancel_at_period_end=False,
                                       proration_behavior='none', api_key='test-only')
        assert sync.await_count == 2
    else:
        modify.assert_not_called()
    plan_checkout.assert_not_called()
    billing.price_for.assert_not_awaited()
    billing.rpc.assert_awaited_with('billing_checkout_lock', p_user_id=identity['user_id'], p_live=False, p_acquire=False)


@pytest.mark.parametrize('change', ['owner', 'mode', 'customer', 'expired', 'past_due', 'schedule', 'different_plan'])
def test_checkout_does_not_resume_ineligible_subscription(
        plan_checkout, monkeypatch, identity, subscription, change):
    subscription.customer = 'cus_owner'
    subscription.cancel_at_period_end = True
    if change == 'owner': subscription.metadata.brickbuilder_user_id = str(uuid4())
    if change == 'mode': subscription.livemode = True
    if change == 'customer': subscription.customer = 'cus_other'
    if change == 'expired': subscription['items'].data[0].current_period_end = 1
    if change == 'past_due': subscription.status = 'past_due'
    if change == 'schedule': subscription.schedule = 'sub_sched_test'
    monkeypatch.setattr(billing.stripe.Subscription, 'list', Mock(return_value=obj({'data': [subscription]})))
    monkeypatch.setattr(billing, 'sync_subscription', AsyncMock())
    modify = Mock(); monkeypatch.setattr(billing.stripe.Subscription, 'modify', modify)
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.checkout(identity, 'creator' if change == 'different_plan' else 'builder', 'elements'))
    assert error.value.status_code == 409
    modify.assert_not_called()
    plan_checkout.assert_not_called()


def test_expired_cancelled_subscription_starts_normal_checkout(plan_checkout, monkeypatch, identity):
    monkeypatch.setattr(billing.stripe.Subscription, 'list', Mock(return_value=obj({
        'data': [{'id': 'sub_old', 'status': 'canceled'}]})))
    asyncio.run(billing.checkout(identity, 'builder', 'elements'))
    assert plan_checkout.call_args.kwargs['subscription_data'] == {'metadata': {
        'brickbuilder_user_id': identity['user_id'], 'integration': billing.BILLING_TAG, 'plan_key': 'builder'}}


def test_promo_uses_authenticated_owner_and_server_mode(monkeypatch, identity):
    monkeypatch.setattr(billing, 'account', AsyncMock(return_value={'plan_key': 'builder'}))
    redeem = AsyncMock(return_value='builder')
    monkeypatch.setattr(billing, 'rpc', redeem)
    assert asyncio.run(billing.redeem_promo(identity, ' FRIDAY13 ')) == {'type': 'builder', 'account': {'plan_key': 'builder'}}
    redeem.assert_awaited_once_with('redeem_promocode', p_user_id=identity['user_id'], p_live=False, p_code='friday13')
    redeem.reset_mock()
    with pytest.raises(HTTPException):
        asyncio.run(billing.redeem_promo({}, 'friday13'))
    redeem.assert_not_awaited()


@pytest.mark.parametrize('result,status', [('verification_required',403), ('invalid_code',400), ('trial_expired',400)])
def test_promo_errors(monkeypatch, identity, result, status):
    monkeypatch.setattr(billing, 'rpc', AsyncMock(return_value=result))
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.redeem_promo(identity, 'code'))
    assert error.value.status_code == status


def test_promo_request_rejects_owner_override_and_oversized_codes():
    from src.requests.billing import PromoRequest
    for value in ({'code':''}, {'code':'a'*101}, {'code':'friday13','user_id':'someone-else'}):
        with pytest.raises(ValidationError):
            PromoRequest(**value)


def test_trial_can_continue_in_paid_checkout(plan_checkout, monkeypatch, identity):
    monkeypatch.setattr(billing, 'wallet', AsyncMock(return_value={
        'stripe_customer_id': 'cus_owner', 'external_tester': True,
        'external_tester_expires_at': '2099-01-01T00:00:00Z'}))
    assert asyncio.run(billing.checkout(identity, 'builder', 'elements'))['client_secret'] == 'cs_secret'
    assert plan_checkout.call_args.kwargs['mode'] == 'subscription'


@pytest.mark.parametrize("case, expected", [
    ("declined", {"amount_due_cents": 1999, "card_declined": True}),
    ("other_error", {"amount_due_cents": 1999, "card_declined": False}),
    ("active", None), ("other_customer", None), ("other_invoice", None), ("paid", None),
])
def test_failed_payment_only_exposes_owners_open_invoice(monkeypatch, identity, subscription, case, expected):
    row = {"subscription_status": "active" if case == "active" else "past_due",
           "stripe_customer_id": "cus_test", "stripe_subscription_id": "sub_test"}
    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value=row))
    invoice = subscription.latest_invoice
    invoice.update({"amount_remaining": 1999, "attempted": True, "currency": "usd", "customer": "cus_test",
                    "status": "paid" if case == "paid" else "open",
                    "payments": {"data": [{"is_default": True, "status": "open", "payment": {"payment_intent": {
                        "last_payment_error": {"code": "processing_error" if case == "other_error" else "card_declined"}}}}]}})
    if case == "other_customer":
        subscription.customer = "cus_other"
    if case == "other_invoice":
        invoice.parent.subscription_details.subscription = "sub_other"
    retrieve = Mock(return_value=subscription)
    monkeypatch.setattr(billing.stripe.Subscription, "retrieve", retrieve)
    monkeypatch.setattr(billing.stripe.Invoice, "retrieve", Mock(return_value=invoice))
    assert asyncio.run(billing.failed_payment(identity)) == expected
    if case == "active":
        retrieve.assert_not_called()


def test_atlas_cutover_requires_live_configuration(monkeypatch):
    from src.utils import stripe_accounts
    monkeypatch.setenv("STRIPE_ATLAS_CHECKOUT_ENABLED", "true")
    assert stripe_accounts.checkout_account() == stripe_accounts.LEGACY

    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.delenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE", raising=False)
    with pytest.raises(HTTPException) as error:
        stripe_accounts.checkout_account()
    assert error.value.status_code == 503

    monkeypatch.setenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE", "atlas-signature")
    monkeypatch.setenv("STRIPE_ATLAS_PORTAL_ID_LIVE", "bpc_atlas")
    assert stripe_accounts.checkout_account() == stripe_accounts.ATLAS


def test_signed_event_from_legacy_cannot_overwrite_atlas_wallet(monkeypatch, identity, subscription):
    monkeypatch.setattr(billing.stripe.Subscription, "retrieve", Mock(return_value=subscription))
    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value={
        "stripe_account": "atlas", "stripe_customer_id": subscription.customer,
    }))
    update = AsyncMock()
    monkeypatch.setattr(billing, "rpc", update)
    assert asyncio.run(billing.sync_subscription(subscription.id, account="legacy")) is None
    update.assert_not_awaited()


def test_atlas_checkout_return_checks_second_account_only_on_resource_missing(monkeypatch):
    from src.utils import stripe_accounts
    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_SECRET_KEY_LIVE", "legacy-key")
    monkeypatch.setenv("STRIPE_ATLAS_SECRET_KEY_LIVE", "atlas-key")
    session = obj({"id": "cs_live_atlas"})
    lookup = Mock(side_effect=[
        stripe.InvalidRequestError("Missing", "id", code="resource_missing"),
        session,
    ])
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lookup)
    assert asyncio.run(stripe_accounts.retrieve_session(session.id)) == ("atlas", session)
    assert [call.kwargs["api_key"] for call in lookup.call_args_list] == ["legacy-key", "atlas-key"]


def test_cutover_assigns_new_stripe_customers_but_preserves_existing_account(plan_checkout, monkeypatch, identity):
    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_ATLAS_CHECKOUT_ENABLED", "true")
    monkeypatch.setenv("STRIPE_SECRET_KEY_LIVE", "legacy-key")
    monkeypatch.setenv("STRIPE_ATLAS_SECRET_KEY_LIVE", "atlas-key")
    monkeypatch.setenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE", "atlas-signature")
    monkeypatch.setenv("STRIPE_ATLAS_PORTAL_ID_LIVE", "bpc_atlas")
    monkeypatch.setenv("STRIPE_ATLAS_PUBLISHABLE_KEY_LIVE", "pk_live_atlas")
    existing = asyncio.run(billing.checkout(identity, "builder", "elements"))
    assert "publishable_key" not in existing
    assert plan_checkout.call_args.kwargs["api_key"] == "legacy-key"

    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value={}))
    create = Mock(return_value=obj({"id": "cus_atlas"}))
    monkeypatch.setattr(stripe.Customer, "create", create)
    table = Mock()
    monkeypatch.setattr(billing, "client", Mock(return_value=SimpleNamespace(table=Mock(return_value=table))))
    monkeypatch.setattr(billing, "execute_query", AsyncMock())

    new = asyncio.run(billing.checkout(identity, "builder", "elements"))
    assert new["publishable_key"] == "pk_live_atlas"
    assert create.call_args.kwargs["api_key"] == "atlas-key"
    assert plan_checkout.call_args.kwargs["api_key"] == "atlas-key"
    table.update.assert_called_once_with({"stripe_customer_id": "cus_atlas", "stripe_account": "atlas"})


@pytest.mark.parametrize("legacy_status, amount, should_finish", [
    ("canceled", 299, True),
    ("active", 299, False),
    ("canceled", 0, False),
])
def test_atlas_migration_requires_paid_period_and_legacy_cancellation(
        monkeypatch, identity, subscription, legacy_status, amount, should_finish):
    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_SECRET_KEY_LIVE", "legacy-key")
    monkeypatch.setenv("STRIPE_ATLAS_SECRET_KEY_LIVE", "atlas-key")
    subscription.id = "sub_atlas"
    subscription.schedule = "sub_sched_atlas"
    subscription.livemode = True
    subscription.metadata[billing.ATLAS_RENEWAL_SOURCE] = "sub_legacy"
    item = subscription["items"].data[0]
    invoice = subscription.latest_invoice
    invoice.parent.subscription_details.subscription = subscription.id
    invoice.livemode = True
    invoice.amount_paid = amount
    invoice.currency = "usd"
    invoice.lines.data[0].period = {"start": item.current_period_start, "end": item.current_period_end}
    invoice.lines.data[0].amount = amount
    legacy = obj({"id": "sub_legacy", "status": legacy_status, "livemode": True,
                  "customer": subscription.customer, "metadata": {"brickbuilder_user_id": identity["user_id"]},
                  "ended_at": item.current_period_start, "latest_invoice": {
                      "subscription": "sub_legacy", "status": "paid", "period_end": item.current_period_start,
                  }})
    retrieve = Mock(side_effect=[subscription, legacy])
    monkeypatch.setattr(stripe.Subscription, "retrieve", retrieve)
    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value={
        "stripe_account": "legacy", "stripe_customer_id": subscription.customer,
        "stripe_subscription_id": "sub_legacy",
    }))
    migrate = AsyncMock(return_value=True)
    monkeypatch.setattr(billing, "rpc", migrate)

    if legacy_status == "active":
        with pytest.raises(ValueError, match="verified legacy cancellation"):
            asyncio.run(billing.sync_subscription(subscription.id, account="atlas"))
    else:
        assert asyncio.run(billing.sync_subscription(subscription.id, account="atlas")) is None

    if should_finish:
        migrate.assert_awaited_once()
        assert migrate.await_args.args == ("billing_finish_atlas_renewal",)
        assert migrate.await_args.kwargs["p_legacy_subscription"] == "sub_legacy"
        assert migrate.await_args.kwargs["p_atlas_subscription"] == "sub_atlas"
        assert migrate.await_args.kwargs["p_atlas_schedule"] == "sub_sched_atlas"
        assert migrate.await_args.kwargs["p_invoice"] == invoice.id
        assert [c.kwargs["api_key"] for c in retrieve.call_args_list] == ["atlas-key", "legacy-key"]
    else:
        migrate.assert_not_awaited()


@pytest.mark.parametrize("status", ["trialing", "active"])
def test_atlas_prepaid_period_keeps_credits_without_counting_the_zero_invoice(monkeypatch, subscription, status):
    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_ATLAS_SECRET_KEY_LIVE", "atlas-key")
    subscription.status = status
    subscription.livemode = True
    subscription.metadata[billing.ATLAS_RENEWAL_SOURCE] = "sub_legacy"
    subscription.latest_invoice.livemode = True
    subscription.latest_invoice.amount_due = 0
    subscription.latest_invoice.billing_reason = "subscription_create"
    monkeypatch.setattr(stripe.Subscription, "retrieve", Mock(return_value=subscription))
    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value={
        "stripe_account": "atlas", "stripe_customer_id": subscription.customer,
        "stripe_subscription_id": subscription.id,
    }))
    migrate = AsyncMock()
    monkeypatch.setattr(billing, "rpc", migrate)
    assert asyncio.run(billing.sync_subscription(subscription.id, account="atlas")) is None
    assert migrate.await_args.kwargs["p_status"] == "active"
    assert migrate.await_args.kwargs["p_invoice"] is None
    assert migrate.await_args.kwargs["p_allowance"] is None


def test_registered_legacy_cutover_cancellation_does_not_clear_prepaid_credits(monkeypatch, subscription):
    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_SECRET_KEY_LIVE", "legacy-key")
    subscription.status = "canceled"
    subscription.livemode = True
    subscription.cancellation_details = {"comment": billing.ATLAS_PREPAID_CUTOVER}
    monkeypatch.setattr(stripe.Subscription, "retrieve", Mock(return_value=subscription))
    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value={
        "stripe_account": "legacy", "stripe_customer_id": subscription.customer,
        "stripe_subscription_id": subscription.id,
    }))
    monkeypatch.setattr(billing, "client", Mock())
    monkeypatch.setattr(billing, "execute_query", AsyncMock(return_value=SimpleNamespace(data=[
        {"atlas_subscription": "sub_replacement"},
    ])))
    sync = AsyncMock()
    monkeypatch.setattr(billing, "rpc", sync)
    asyncio.run(billing.sync_subscription(subscription.id, account="legacy"))
    sync.assert_not_awaited()


@pytest.mark.parametrize("legacy_open, expect_atlas", [(False, True), (True, False)])
def test_returning_legacy_customer_uses_atlas_when_no_checkout_can_still_pay(
        monkeypatch, identity, plan_checkout, legacy_open, expect_atlas):
    monkeypatch.setenv("API_MODE", "production")
    monkeypatch.setenv("STRIPE_SECRET_KEY_LIVE", "legacy-key")
    monkeypatch.setenv("STRIPE_ATLAS_SECRET_KEY_LIVE", "atlas-key")
    monkeypatch.setenv("STRIPE_ATLAS_CHECKOUT_ENABLED", "true")
    monkeypatch.setenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE", "atlas-signature")
    monkeypatch.setenv("STRIPE_ATLAS_PORTAL_ID_LIVE", "bpc_atlas")
    monkeypatch.setenv("STRIPE_ATLAS_PUBLISHABLE_KEY_LIVE", "pk_live_atlas")
    monkeypatch.setattr(billing, "wallet", AsyncMock(return_value={
        "stripe_account": "legacy", "stripe_customer_id": "cus_legacy", "stripe_subscription_id": "sub_ended",
        "subscription_status": "canceled", "sync_version": 42,
    }))
    old_session = obj({"id": "cs_legacy", "mode": "subscription", "ui_mode": "elements",
                       "client_secret": "legacy_secret", "metadata": {
                           "integration": billing.BILLING_TAG, "plan_key": "builder",
                       }})
    monkeypatch.setattr(stripe.checkout.Session, "list", Mock(
        return_value=obj({"data": [old_session] if legacy_open else []})))
    create_customer = Mock(return_value=obj({"id": "cus_atlas"}))
    monkeypatch.setattr(stripe.Customer, "create", create_customer)
    table = Mock()
    monkeypatch.setattr(billing, "client", Mock(return_value=SimpleNamespace(table=Mock(return_value=table))))
    query = AsyncMock(side_effect=[SimpleNamespace(data=[]), SimpleNamespace(data=[{"stripe_account": "atlas"}])])
    monkeypatch.setattr(billing, "execute_query", query)

    result = asyncio.run(billing.checkout(identity, "builder", "elements"))

    if expect_atlas:
        assert result["publishable_key"] == "pk_live_atlas"
        assert plan_checkout.call_args.kwargs["customer"] == "cus_atlas"
        assert plan_checkout.call_args.kwargs["api_key"] == "atlas-key"
        table.update.assert_called_once_with({
            "stripe_customer_id": "cus_atlas", "stripe_subscription_id": None, "stripe_account": "atlas",
        })
    else:
        assert result["session_id"] == "cs_legacy"
        create_customer.assert_not_called()
        plan_checkout.assert_not_called()
        table.update.assert_not_called()


def test_checkout_receipt_uses_verified_pack_and_stripe_amount(monkeypatch, identity):
    from src.utils import credit_packs
    session = obj({
        'client_reference_id': identity['user_id'], 'metadata': {'integration': credit_packs.TAG, 'pack_key': '600'},
        'livemode': False, 'mode': 'payment', 'payment_intent': 'pi_test', 'currency': 'usd', 'amount_total': 999,
    })
    monkeypatch.setattr(billing.stripe.checkout.Session, 'retrieve', Mock(return_value=session))
    monkeypatch.setattr(credit_packs, 'reconcile', AsyncMock(return_value=True))
    monkeypatch.setattr(billing, 'account', AsyncMock(return_value={'credits_remaining': 1200}))
    result = asyncio.run(billing.sync_checkout(identity, 'cs_test'))
    assert result['purchase_confirmed']
    assert result['checkout_total'] == 999
    assert result['checkout_currency'] == 'usd'
    assert result['checkout_credits'] == 600
