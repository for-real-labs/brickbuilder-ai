"""One-time credit purchases; amounts and fulfillment are server owned."""
import asyncio
import time
from uuid import UUID

import stripe
from fastapi import HTTPException
from . import billing, stripe_accounts

LEGACY_PACKS = {
    'builder': {'key': 'builder', 'credits': 800, 'cents': 1080},
    'creator': {'key': 'creator', 'credits': 1500, 'cents': 2280},
}
PACKS = {
    '100': {'key': '100', 'credits': 100, 'cents': 199},
    '600': {'key': '600', 'credits': 600, 'cents': 999},
}
PURCHASE_PACKS = {**LEGACY_PACKS, **PACKS}
TAG = 'brickbuilder_credit_pack_v1'
APPLE_PRODUCTS = {f'ai.brickbuilder.app.credits.{p["credits"]}': p for p in PURCHASE_PACKS.values()}


MIN_CENTS = 50
MAX_CENTS = 999999
CUSTOM_RATES = {'builder': (225, 299), 'creator': (1500, 1999)}
SUBSCRIPTION_REQUIRED = 'You must be subscribed to a paid monthly plan to buy credits.'


def quote(amount_cents, rate_key):
    if type(amount_cents) is not int or not MIN_CENTS <= amount_cents <= MAX_CENTS or rate_key not in CUSTOM_RATES:
        raise HTTPException(400, 'Enter an amount between $0.50 and $9,999.99.')
    credits, cents = CUSTOM_RATES[rate_key]
    return {'cents': amount_cents, 'credits': (amount_cents * credits + cents - 1) // cents}


async def require_subscriber(owner):
    row = await billing.wallet(owner)
    if not billing.has_paid_features(row):
        raise HTTPException(403, SUBSCRIPTION_REQUIRED)
    return row


async def checkout(identity, pack_key, ui_mode="hosted"):
    owner = billing.account_id(identity)
    await billing.require_enabled()
    await require_subscriber(owner)
    pack = PACKS.get(pack_key)
    if not pack:
        raise HTTPException(400, 'Choose a credit pack.')
    if not (await billing.capacity())['checkout_available']:
        raise HTTPException(503, 'Credit purchases are temporarily unavailable.')
    metadata = {'integration': TAG, 'brickbuilder_user_id': owner, 'pack_key': pack_key}
    elements = ui_mode == 'elements'
    account = stripe_accounts.checkout_account()
    if elements:
        stripe_accounts.atlas_publishable_key(account)
    redirects = ({'return_url': billing.site_url()+'/billing?checkout=success&session_id={CHECKOUT_SESSION_ID}'}
        if elements else {'success_url': billing.site_url()+'/billing?checkout=success&session_id={CHECKOUT_SESSION_ID}',
                          'cancel_url': billing.site_url()+'/billing'})
    session = await asyncio.to_thread(stripe.checkout.Session.create,
        mode='payment', ui_mode=ui_mode, client_reference_id=owner,
        **({'allowed_payment_method_types': ['card'], 'stripe_version': '2026-09-30.endive'} if elements else {'payment_method_types': ['card']}),
        **({'customer_email': identity['user_email']} if identity.get('user_email') else {}),
        line_items=[{'price_data': {'currency': 'usd', 'unit_amount': pack['cents'],
            'product_data': {'name': f'BrickBuilder {pack["credits"]} credits'}}, 'quantity': 1}],
        metadata=metadata, payment_intent_data={'metadata': metadata},
        **redirects, expires_at=int(time.time())+1800, api_key=billing.stripe_key(account))
    return billing.checkout_response(session, ui_mode, account)


async def reconcile(payment_id, owner=None, *, confirmation_email=None, account=None):
    version = time.time_ns() // 1000000
    key = billing.stripe_key() if account is None else billing.stripe_key(account)
    payment = await asyncio.to_thread(stripe.PaymentIntent.retrieve, payment_id,
        expand=['latest_charge'], api_key=key)
    meta = payment.get('metadata') or {}
    if meta.get('integration') != TAG:
        return False
    user = str(UUID(meta['brickbuilder_user_id']))
    if owner and user != owner:
        raise HTTPException(403, 'This purchase belongs to another account.')
    pack = PURCHASE_PACKS.get(meta.get('pack_key'))
    if meta.get('pack_key') == 'custom':
        if meta.get('pricing_version') != 'monthly_v4':
            raise ValueError('Invalid credit pricing version')
        pack = quote(int(meta['amount_cents']), meta.get('rate_key'))
    if (not pack or payment.get('livemode') is not billing.live_mode()
            or payment.get('currency') != 'usd' or payment.get('amount') != pack['cents']):
        raise ValueError('Invalid credit payment')
    charge = payment.get('latest_charge') or {}
    if payment.get('status') != 'succeeded' or not charge.get('paid'):
        return False
    refunded = charge.get('amount_refunded', 0)
    disputed = False
    if charge.get('disputed'):
        disputes = await asyncio.to_thread(stripe.Dispute.list, payment_intent=payment.id, limit=100, api_key=key)
        disputed = not disputes.data or any(d.status not in ('won', 'warning_closed') for d in disputes.data)
    remaining = 0 if disputed else pack['credits'] * max(0, pack['cents']-refunded) // pack['cents']
    await billing.rpc('billing_apply_credit_pack', p_user_id=user, p_live=billing.live_mode(),
        p_transaction='stripe:'+payment.id, p_pack=meta['pack_key'], p_version=version,
        p_granted=remaining)
    if confirmation_email is not None and not refunded and not disputed:
        from .purchase_email import send_confirmation
        await send_confirmation(stripe.PaymentIntent, payment, confirmation_email,
            api_key=key, kind='credits', label=f"{pack['credits']:,} credits",
            credits=pack['credits'], amount_cents=payment['amount'])
    return True


async def event(event):
    obj = event.data.object
    if event.type.startswith('checkout.session.') and (obj.get('metadata') or {}).get('integration') == TAG:
        if event.get('livemode') is not billing.live_mode():
            raise ValueError('Credit payment mode mismatch')
        if event.type in ('checkout.session.completed', 'checkout.session.async_payment_succeeded'):
            session = await asyncio.to_thread(stripe.checkout.Session.retrieve, obj.id, api_key=billing.stripe_key())
            if (session.get('livemode') is not billing.live_mode() or
                    (session.get('metadata') or {}).get('integration') != TAG):
                raise ValueError('Credit checkout identity or mode mismatch')
            if session.get('payment_intent'):
                email = (session.get('customer_details') or {}).get('email') or session.get('customer_email') or ''
                await reconcile(billing.object_id(session['payment_intent']),
                    session.get('client_reference_id'), confirmation_email=email)
        return True
    if event.type in ('charge.refunded', 'charge.dispute.created', 'charge.dispute.closed'):
        payment = billing.object_id(obj.get('payment_intent'))
        if payment:
            return await reconcile(payment)
    return False
