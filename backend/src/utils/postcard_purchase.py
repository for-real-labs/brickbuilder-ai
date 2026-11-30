"""Stripe checkout product and verification of the paid postcard add-on."""
import stripe
from fastapi import HTTPException

POSTCARD_PRODUCT = {
    'currency': 'usd',
    'unit_amount': 399,
    'product_data': {'name': 'Instructions postcard', 'metadata': {'brickbuilder_item': 'instructions_postcard'}},
}


async def purchased_postcard(session, stripe_key):
    if (session.get('payment_status') != 'paid'
            or (session.get('metadata') or {}).get('shipInstructionsPostcard') != 'true'):
        return False
    try:
        items = await stripe.checkout.Session.list_line_items_async(
            session.id, expand=['data.price.product'], limit=100, api_key=stripe_key)
    except stripe.StripeError as exc:
        # Retry the webhook before committing a paid order with an unknown selection.
        raise HTTPException(503, 'Could not verify the paid checkout items.') from exc

    lines = items.data
    for line in lines:
        price = line.get('price') or {}
        product = price.get('product') or {}
        metadata = product.get('metadata') or {}
        kind = metadata.get('brickbuilder_item')
        # Sessions opened before product tagging contain one kit and one named add-on.
        legacy = (kind is None and len(lines) == 2 and not items.has_more
                  and product.get('name') == POSTCARD_PRODUCT['product_data']['name']
                  and price.get('unit_amount') == POSTCARD_PRODUCT['unit_amount'])
        if ((kind == 'instructions_postcard' or legacy) and line.get('quantity') == 1
                and line.get('currency') == 'usd' and (line.get('amount_total') or 0) > 0):
            return True
    return False
