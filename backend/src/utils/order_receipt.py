"""Customer-visible fields from the actual paid Stripe charge and checkout lines."""
import re


def payment_label(charge):
    if not isinstance(charge, dict):
        return None
    details = charge.get('payment_method_details') or {}
    method = details.get('type')
    if method == 'card':
        card = details.get('card') or {}
        wallet = {'apple_pay': 'Apple Pay', 'google_pay': 'Google Pay', 'link': 'Link'}.get(
            (card.get('wallet') or {}).get('type'))
        brand = {'visa': 'Visa', 'mastercard': 'Mastercard', 'amex': 'American Express', 'discover': 'Discover',
                 'jcb': 'JCB', 'diners': 'Diners Club', 'unionpay': 'UnionPay'}.get(card.get('brand'), 'Card')
        label = f'{wallet} · {brand}' if wallet else brand
        last4 = card.get('last4') or ''
        return f'{label} ending in {last4}' if re.fullmatch(r'[0-9]{4}', last4) else label
    return {'link': 'Link', 'paypal': 'PayPal', 'us_bank_account': 'US bank account',
            'cashapp': 'Cash App Pay', 'klarna': 'Klarna', 'afterpay_clearpay': 'Afterpay',
            'amazon_pay': 'Amazon Pay'}.get(method) or (method.replace('_', ' ').title()
            if isinstance(method, str) and re.fullmatch('[a-z_]{2,35}', method) else None)


RECEIPT_EXPAND = ['payment_intent.latest_charge', 'line_items']


def checkout_receipt(session):
    intent = session.get('payment_intent')
    label = payment_label(intent.get('latest_charge')) if isinstance(intent, dict) else None
    if not label and session.get('amount_total') == 0:
        label = 'No payment required'
    lines = session.get('line_items') or {}
    choice = (session.get('metadata') or {}).get('shipInstructionsPostcard')
    included = {'true': True, 'false': False}.get(choice)
    cents = None
    # The kit's title is user-provided. Only an additional checkout line represents a postcard.
    for line in (lines.get('data') or [])[1:]:
        if (line.get('description') or '').strip().casefold() == 'instructions postcard':
            included = True
            cents = line.get('amount_total')
            break
    if included is None and lines.get('data') and not lines.get('has_more'):
        included = False
    return {'payment_method': label, 'postcard_included': included,
            'postcard_cents': 0 if included is False else cents}


def shipping_address(shipping):
    address = shipping.get('address') or {}
    if not isinstance(address, dict) or not address.get('line1') or address['line1'] == 'Shipping details not found. Check stripe':
        return None
    return {key: address.get(key) for key in ('line1', 'line2', 'city', 'state', 'postal_code', 'country')}
