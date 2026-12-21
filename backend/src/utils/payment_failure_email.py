"""Customer notices for failed Stripe purchases."""
import asyncio
import logging
from hashlib import sha256
from html import escape

import stripe

from . import billing, credit_packs
from .purchase_email import branded_purchase_html, send_purchase_email

logger = logging.getLogger(__name__)

CARD_DECLINED = 'The card was declined. Your bank may be able to tell you more.'
REASONS = {
    'insufficient_funds': 'The card had insufficient funds.',
    'expired_card': 'The card has expired.',
    'incorrect_cvc': 'The card security code was incorrect.',
    'invalid_cvc': 'The card security code was invalid.',
    'incorrect_number': 'The card number was incorrect.',
    'invalid_number': 'The card number was invalid.',
    'incorrect_zip': 'The billing postal code did not match the card.',
    'authentication_required': 'Your bank requires you to verify this payment.',
    'payment_intent_authentication_failure': 'Your bank could not verify this payment.',
    'payment_method_missing': 'There was no payment method available for this invoice.',
    'processing_error': 'The payment could not be processed. Please try again.',
    'card_declined': CARD_DECLINED,
    'generic_decline': CARD_DECLINED,
}

PURCHASE_MESSAGES = {
    'renewal': ('Subscription renewal payment failed', 'We couldn’t collect your BrickBuilder renewal payment.',
        'Your new monthly credits and plan benefits will resume once the renewal is paid. Update your payment method in My billing.'),
    'plan': ('Subscription payment failed', 'We couldn’t complete your BrickBuilder subscription payment.',
        'Check your payment method and try again from My billing.'),
    'credits': ('Credit pack payment failed', 'We couldn’t complete your BrickBuilder credit pack payment.',
        'Credits are added after a successful payment. You can try again from My billing.'),
    'kit': ('LEGO set payment failed', 'We couldn’t complete the payment for your BrickBuilder LEGO set.',
        'Check your payment details and try again from your model’s order page.'),
}


def failure_content(kind, error):
    heading, summary, details = PURCHASE_MESSAGES[kind]
    reason = (REASONS.get(error.get('decline_code')) or REASONS.get(error.get('code'))
              or 'The payment did not go through. Check your payment method or contact your bank.')
    action = 'Open BrickBuilder' if kind == 'kit' else 'Open My billing'
    url = 'https://brickbuilder.ai/' if kind == 'kit' else 'https://brickbuilder.ai/billing'
    return {
        'subject': f'BrickBuilder: {heading}',
        'html': branded_purchase_html(heading, summary, f'<strong>Reason</strong><p>{escape(reason)}</p>',
            details, action, url, eyebrow='PAYMENT UPDATE', signoff='Thanks,'),
        'text': f'{heading}\n\n{summary}\nReason: {reason}\n\n{details}\n\n{action}: {url}'
                '\n\nThanks,\nThe BrickBuilder Team\nSupport: support@brickbuilder.ai',
        'reply_to': 'support@brickbuilder.ai',
    }


async def notify(resource, purchase, email, kind, error, notice_id, api_key):
    if not email:
        logger.info('No customer email available for failed Stripe %s payment', kind)
        return
    key = sha256(notice_id.encode()).hexdigest()
    await send_purchase_email(resource, purchase, email, failure_content(kind, error), api_key=api_key,
        marker='bb_failure_' + key[:24], delivery_key='payment-failure/' + key)


async def invoice_failed(event):
    failed = event.data.object
    details = (failed.get('parent') or {}).get('subscription_details') or {}
    metadata = details.get('metadata') or (failed.get('subscription_details') or {}).get('metadata') or {}
    reason = failed.get('billing_reason')
    if metadata.get('integration') != billing.BILLING_TAG or reason not in (
        'subscription_create', 'subscription_cycle', 'subscription_update',
    ):
        return
    api_key = billing.stripe_key()
    invoice = await asyncio.to_thread(stripe.Invoice.retrieve, failed.id,
        expand=['payments.data.payment.payment_intent'], api_key=api_key)
    if (invoice.get('status') != 'open' or invoice.get('livemode') is not True
            or invoice.get('attempt_count') != failed.get('attempt_count')):
        return
    error = {}
    for payment in (invoice.get('payments') or {}).get('data', []):
        if payment.get('is_default'):
            intent = (payment.get('payment') or {}).get('payment_intent')
            if isinstance(intent, dict):
                error = intent.get('last_payment_error') or {}
            break
    kind = 'renewal' if reason == 'subscription_cycle' else 'plan'
    # Stripe creates a new event for each automatic retry of the same renewal.
    notice_id = failed.id if kind == 'renewal' else event.id
    await notify(stripe.Invoice, invoice, invoice.get('customer_email'), kind, error, notice_id, api_key)


async def checkout_failed(event):
    intent = event.data.object
    api_key = billing.stripe_key()
    sessions = await asyncio.to_thread(stripe.checkout.Session.list,
        payment_intent=intent.id, limit=1, api_key=api_key)
    if not sessions.data:
        return
    session = sessions.data[0]
    if (session.get('mode') != 'payment' or session.get('livemode') is not True
            or session.get('payment_status') != 'unpaid'):
        return
    metadata = session.get('metadata') or {}
    if metadata.get('integration') == credit_packs.TAG:
        kind = 'credits'
    elif metadata.get('generationId'):
        kind = 'kit'
    else:
        return
    error = intent.get('last_payment_error') or {}
    charge_id = billing.object_id(error.get('charge') or intent.get('latest_charge'))
    if charge_id:
        resource = stripe.Charge
        purchase = await asyncio.to_thread(resource.retrieve, charge_id, api_key=api_key)
    else:
        resource = stripe.PaymentIntent
        purchase = await asyncio.to_thread(resource.retrieve, intent.id, api_key=api_key)
    payment_method = error.get('payment_method')
    email = ((session.get('customer_details') or {}).get('email') or session.get('customer_email')
             or (purchase.get('billing_details') or {}).get('email') or intent.get('receipt_email')
             or ((payment_method.get('billing_details') or {}).get('email') if isinstance(payment_method, dict) else None))
    await notify(resource, purchase, email, kind, error, charge_id or event.id, api_key)


async def handle_failure(event):
    if event.get('livemode') is not True or not billing.live_mode():
        return
    # The invoice covers subscription payments, including failures without a charge.
    # For one-time Checkout payments, the intent event includes the attempt's error.
    if event.type == 'invoice.payment_failed':
        await invoice_failed(event)
    elif event.type == 'payment_intent.payment_failed':
        await checkout_failed(event)
