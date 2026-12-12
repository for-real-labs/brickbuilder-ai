import asyncio
import logging

import stripe
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel

from ..utils.auth import get_optional_identity
from ..utils.billing import stripe_key
from ..utils.buyer_orders import owns_order
from ..utils.database import execute_query
from ..utils.generation_storage import generation_storage
from ..utils.order_receipt import RECEIPT_EXPAND, checkout_receipt, payment_label, shipping_address

router = APIRouter(prefix='/orders', tags=['Orders'])
logger = logging.getLogger(__name__)


class ReceiptAddress(BaseModel):
    line1: str
    line2: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None


class ReceiptItem(BaseModel):
    name: str
    cents: int
    sku: str | None = None


class OrderReceipt(BaseModel):
    custom_minifig: bool = False
    items: list[ReceiptItem] = []
    sticker_sheet: str | None = None
    amount_paid: str | None
    payment_method: str | None
    recipient: str | None
    address: ReceiptAddress | None
    quantity: int
    postcard_included: bool | None
    postcard_cents: int | None
    payment_lookup_failed: bool


@router.get('/{order_id}/receipt', response_model=OrderReceipt, response_model_exclude_unset=True)
async def order_receipt(response: Response, order_id: int = Path(gt=0), identity: dict = Depends(get_optional_identity)):
    private_headers = {'Cache-Control': 'private, no-store'}
    response.headers.update(private_headers)
    if not identity.get('user_id') or identity.get('is_developer'):
        raise HTTPException(401, 'Sign in to view your order.', headers=private_headers)
    record = await execute_query(generation_storage.client.table('orders')
        .select('id,amount_paid,stripe_session_id,stripe_payment_intent,shipping_info').eq('id', order_id).limit(1))
    order = next(iter(record.data or []), {})
    shipping = order.get('shipping_info') or {}
    if not owns_order(identity, shipping.get('buyer_account_id'), shipping.get('email'), shipping.get('buyer_guest_id')):
        raise HTTPException(404, 'Order not found.', headers=private_headers)

    saved = shipping.get('receipt') or {}
    payment = saved.get('payment_method')
    included = saved.get('postcard_included')
    if included is None:
        included = shipping.get('instructions_postcard')
    cents = saved.get('postcard_cents')
    address = shipping_address(shipping)
    recipient = shipping.get('name') if address else None
    failed = False
    account = shipping.get("stripe_account")
    if not payment or included is None or (included and cents is None) or not address:
        try:
            if order.get('stripe_session_id'):
                session = await asyncio.to_thread(stripe.checkout.Session.retrieve, order['stripe_session_id'],
                                                  expand=RECEIPT_EXPAND, api_key=stripe_key(account) if account else stripe_key())
                details = checkout_receipt(session)
                payment = payment or details['payment_method']
                if details['postcard_included'] is not None:
                    included = details['postcard_included']
                if cents is None:
                    cents = details['postcard_cents']
                intent = session.get('payment_intent')
                source = ((intent.get('shipping') if isinstance(intent, dict) else None)
                          or (session.get('collected_information') or {}).get('shipping_details')
                          or session.get('shipping_details') or {})
                if not address and shipping_address(source):
                    address, recipient = shipping_address(source), source.get('name')
            elif order.get('stripe_payment_intent'):
                intent = await asyncio.to_thread(stripe.PaymentIntent.retrieve, order['stripe_payment_intent'],
                                                 expand=['latest_charge'], api_key=stripe_key(account) if account else stripe_key())
                payment = payment or payment_label(intent.get('latest_charge'))
                source = intent.get('shipping') or {}
                if not address and shipping_address(source):
                    address, recipient = shipping_address(source), source.get('name')
        except (stripe.StripeError, HTTPException):
            # A temporary Stripe outage must not hide the stored order.
            logger.warning('Stripe receipt details unavailable for order %s', order_id)
            failed = True
    minifig = shipping.get('product') == 'custom_minifig'
    sheet = None
    if minifig:
        snapshot = await execute_query(generation_storage.client.table('minifig_order_designs')
            .select('sheet').eq('session_id', order['stripe_session_id']).limit(1))
        sheet = 'data:image/png;base64,' + snapshot.data[0]['sheet']
    extras = {"custom_minifig": True, "sticker_sheet": sheet, "items": shipping['items']} if minifig else {}
    return OrderReceipt(**extras, amount_paid=order.get('amount_paid'), payment_method=payment, recipient=recipient,
                        address=ReceiptAddress(**address) if address else None, quantity=shipping.get('model_quantity') or 1,
                        postcard_included=included, postcard_cents=0 if included is False else cents,
                        payment_lookup_failed=failed)
