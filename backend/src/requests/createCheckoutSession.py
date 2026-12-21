import os
import logging
import re
import asyncio
import json
from hashlib import sha256
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Optional

from ..utils import stripe_accounts

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool, ValidationInfo, field_validator
from fastapi import HTTPException
import stripe

from ..utils.pip_drafts import can_read_draft, is_model_draft
from ..utils.authorization import owns_generation
from ..utils.generation_mode import IMPORTED_MODEL_ENDPOINTS
from ..utils.posthog_client import track_api_call, track_error
from ..utils.generation_storage import generation_storage
from ..utils.database import execute_query
from ..utils.supplier_catalog import brickwith_csv
from .getPrice import CartKit, GetPriceRequest, GetPriceResponse, MAX_ADDITIONAL_KITS, OrderIds, get_price

from ..utils.order_pricing import ShippingMethod
from ..utils import owner_alerts
from ..utils.postcard_purchase import POSTCARD_PRODUCT

logger = logging.getLogger(__name__)

# Verified against Brickwith's checkout dropdown on 2026-10-09.
SHIPPING_COUNTRIES = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'shipping_countries.json').read_text())
SHIPPING_COUNTRY_CODES = {row['code'] for row in SHIPPING_COUNTRIES}
# Required administrative areas from Google libaddressinput, CC BY 4.0.
# https://github.com/google/libaddressinput/blob/81eb9628382b07d371d8ea0b11badf7de3857fd5/cpp/src/region_metadata_constants.cc
SHIPPING_COUNTRIES_REQUIRING_REGION = {row['code'] for row in SHIPPING_COUNTRIES if row.get('requiresRegion')}
# Stripe's address selector enum omits these ISO regions. New on-page orders
# supply their address via payment_intent_data.shipping instead of that selector.
STRIPE_SELECTOR_UNSUPPORTED = {'AS', 'CC', 'CU', 'CX', 'FM', 'HM', 'IR', 'KP', 'MH', 'MP', 'NF', 'PW', 'SY', 'UM', 'VI'}
STRIPE_SHIPPING_COUNTRIES = sorted(SHIPPING_COUNTRY_CODES - STRIPE_SELECTOR_UNSUPPORTED)


class ShippingAddress(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    line1: str = Field(min_length=1, max_length=200)
    line2: Optional[str] = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=200)
    postal_code: str = Field(min_length=1, max_length=200)
    country: str = Field(min_length=2, max_length=2)
    state: Optional[str] = Field(default=None, max_length=200, validate_default=True)

    @field_validator('country')
    @classmethod
    def supported_country(cls, value: str) -> str:
        value = value.upper()
        if value not in SHIPPING_COUNTRY_CODES:
            raise ValueError('Unsupported shipping country')
        return value


    @field_validator('state')
    @classmethod
    def require_state_for_destination(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.data.get('country') in SHIPPING_COUNTRIES_REQUIRING_REGION and not value:
            raise ValueError('Enter a state or province for this shipping country')
        return value


class ShippingContact(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=400)
    address: ShippingAddress


class CreateCheckoutSessionRequest(BaseModel):
    additionalKits: list[CartKit] = Field(default_factory=list, max_length=MAX_ADDITIONAL_KITS)
    name: Optional[str] = Field(default="BrickBuilder Model Kit", max_length=250)
    # Retained for older clients. The charged price is calculated on the server.
    priceCents: Optional[int] = Field(default=None, gt=0)
    quantity: int = Field(default=1, ge=1, le=99, strict=True)
    generationId: Optional[str] = Field(default=None, max_length=100)
    brickowlCartId: Optional[str] = Field(default=None, max_length=100)
    uiMode: Literal["hosted", "custom", "embedded", "elements"] = "hosted"
    customerEmail: Optional[EmailStr] = None
    selectedOrderIds: OrderIds | None = None
    missingPartsOnly: StrictBool = False
    shipInstructionsPostcard: StrictBool = False
    postcardPriceCents: int | None = Field(default=None, gt=0, strict=True)
    petId: Optional[Literal["pip", "nib", "clik"]] = None
    shippingMethod: ShippingMethod | None = None
    shippingAddress: Optional[ShippingContact] = None
    # Validate in the handler so a 422 response cannot echo the submitted phone number.
    deliveryPhone: Any = Field(default=None, repr=False, exclude=True)
    # Validate in the handler so a 422 response cannot echo the submitted ID.
    argentinaTaxId: Any = Field(default=None, repr=False, exclude=True)


class CreateCheckoutSessionResponse(BaseModel):
    session_id: str
    checkout_url: Optional[str] = None
    client_secret: Optional[str] = None
    publishable_key: Optional[str] = None
    price_data: Optional[GetPriceResponse] = None
    shipping_address_provided: bool = False
    argentina_tax_id_saved: bool = False


def cart_price_weights(quote: GetPriceResponse) -> list[int]:
    """Allocate purchased pieces once in cart order, including missing-parts orders."""
    remaining = Counter()
    for item in quote.parts_breakdown:
        remaining[item.sku] += item.quantity
    weights = []
    for kit in quote.cart_kits:
        cost = Decimal(0)
        for part in kit.inventory:
            count = min(remaining[part.sku], part.quantity)
            remaining[part.sku] -= count
            cost += count * Decimal(str(part.unit_price))
        weights.append(int(cost * 1_000_000))
    return weights


def checkout_price_cents(quote: GetPriceResponse) -> int:
    """Use only the fresh server quote, including verified member eligibility."""
    if quote.order_pricing is None or quote.order_pricing.total_cents <= 0:
        raise HTTPException(400, "Kit pricing is unavailable")
    return quote.order_pricing.total_cents


def argentina_customs_id(request: CreateCheckoutSessionRequest, country: str) -> str | None:
    if country != 'AR':
        return None
    value = request.argentinaTaxId
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{11}|[0-9]{2}-[0-9]{8}-[0-9]', value):
        raise HTTPException(400, "Enter the recipient's 11-digit CUIT or CUIL.")
    return value.replace('-', '')


def uae_delivery_phone(value: Any) -> str:
    if isinstance(value, str) and len(value) <= 32:
        digits = re.sub(r'[\s()-]', '', value)
        match = re.fullmatch(r'(?:\+971|00971|0)?(5[0-9]{8}|[234679][0-9]{7})', digits)
        if match:
            return '+971' + match[1]
    raise HTTPException(400, "Enter a UAE phone number for delivery.")


async def create_checkout_session(request: CreateCheckoutSessionRequest, auth_info: dict):
    """Create hosted or on-page Checkout using the same fulfillment webhook."""
    user_email = auth_info.get("user_email", "anonymous")
    try:
        account = stripe_accounts.checkout_account()
        stripe_key = stripe_accounts.secret_key(account)
        publishable_key = stripe_accounts.atlas_publishable_key(account) if request.uiMode != "hosted" else None
        site_url = os.getenv("SITE_URL")
        if not stripe_key or not site_url:
            raise HTTPException(status_code=500, detail="Payment configuration is unavailable")
        if not request.generationId:
            raise HTTPException(status_code=400, detail="Generation ID is required")
        country = request.shippingAddress.address.country if request.shippingAddress else "US"
        customs_id = argentina_customs_id(request, country)
        delivery_phone = uae_delivery_phone(request.deliveryPhone) if country == "AE" else None
        generation = await generation_storage.get_generation(request.generationId)
        if not generation:
            raise HTTPException(status_code=404, detail="Generation not found")
        draft = is_model_draft(generation)
        if draft and not can_read_draft(generation, auth_info):
            raise HTTPException(404, "Generation not found")
        imported = generation.get("endpoint") in IMPORTED_MODEL_ENDPOINTS
        if generation.get("status") != "completed" and not draft:
            raise HTTPException(status_code=400, detail="This build has no saved model to order.")
        parts_list_csv_url = generation.get("parts_list_csv_url")
        if not parts_list_csv_url and not imported and not draft:
            raise HTTPException(status_code=400, detail="Kit parts list is unavailable")
        quote = await get_price(GetPriceRequest(generation_id=request.generationId, quantity=request.quantity,
            selected_order_ids=request.selectedOrderIds, shipping_country=country, missing_only=request.missingPartsOnly,
            additional_kits=request.additionalKits), auth_info)
        if quote.conversion_credits is not None:
            raise HTTPException(409, "Convert unavailable parts before ordering this model.")
        postcard_cents = POSTCARD_PRODUCT['unit_amount'] if request.shipInstructionsPostcard else 0
        if request.shipInstructionsPostcard and request.postcardPriceCents not in (None, postcard_cents):
            raise HTTPException(409, "The postcard price changed. Refresh your quote.")
        if request.missingPartsOnly and not quote.total_parts:
            raise HTTPException(409, "You already own every part in this kit.")
        if quote.order_pricing and request.shippingMethod:
            quote.order_pricing = quote.order_pricing.with_shipping(request.shippingMethod)
        amount = checkout_price_cents(quote) + postcard_cents
        if request.shippingMethod and request.priceCents is not None and request.priceCents != amount:
            raise HTTPException(409, "The shipping quote changed. Refresh your quote.")
        if request.missingPartsOnly and amount != request.priceCents:
            raise HTTPException(409, "Your missing-parts price has changed. Refresh your quote.")
        if not quote.parts_breakdown:
            raise HTTPException(409, "Kit parts list is unavailable.")
        csv = brickwith_csv((item.part_id, item.color_id, item.sku, item.quantity) for item in quote.parts_breakdown)
        checksum = sha256(csv.encode()).hexdigest()
        parts_list_csv_url = await generation_storage.store_order_parts_snapshot(request.generationId, checksum, csv)
        pricing = quote.order_pricing
        track_api_call(endpoint="/create-checkout-session", user_id=user_email,
                       request_data={"generationId": request.generationId, "uiMode": request.uiMode, "priceCents": amount})
        metadata = {"generationId": request.generationId, "partsListCsvUrl": parts_list_csv_url,
                    "quantity": str(request.quantity),
                    "shipInstructionsPostcard": str(request.shipInstructionsPostcard).lower()}
        if quote.cart_kits:
            metadata["kitPriceWeights"] = json.dumps(cart_price_weights(quote))
            metadata["cartKits"] = json.dumps(
                [[kit.generation_id, kit.quantity] for kit in quote.cart_kits], separators=(",", ":"),
            )
        if auth_info.get('authenticated') and auth_info.get('user_id') and not auth_info.get('is_developer'):
            metadata['buyerAccountId'] = auth_info['user_id']
        elif auth_info.get('guest_user_id') and not auth_info.get('is_developer'):
            metadata['buyerGuestId'] = auth_info['guest_user_id']
        if request.missingPartsOnly:
            metadata['missingPartsOnly'] = 'true'
        if request.petId:
            metadata["petId"] = request.petId
        metadata.update({"fullPartsCents": str(pricing.full_parts_cents),
                         "memberDiscountCents": str(pricing.member_discount_cents),
                         "memberDiscountPercent": str(pricing.member_discount_percent),
                         "shippingMethod": pricing.shipping_method,
                         "shippingCents": str(pricing.shipping_cents),
                         "shippingCountry": pricing.shipping_country})
        if request.brickowlCartId:
            metadata["brickowlCartId"] = request.brickowlCartId
        name = generation.get('name') if not draft or owns_generation(generation, auth_info) else None
        product_name = f"Custom brick models ({len(quote.cart_kits)} sets)" if quote.cart_kits else (
            name or 'Custom brick model'
        )
        if request.missingPartsOnly:
            product_name += " — missing parts"
        if not quote.cart_kits and request.quantity > 1:
            product_name += f" (×{request.quantity} kits)"
        params = {
            "line_items": [{"price_data": {
                "currency": "usd",
                "product_data": {"name": product_name},
                "unit_amount": pricing.parts_cents,
            }, "quantity": 1}],
            "shipping_options": [{"shipping_rate_data": {
                "type": "fixed_amount", "fixed_amount": {"amount": pricing.shipping_cents, "currency": "usd"},
                "display_name": f"{pricing.shipping_method.title()} shipping",
            }}],
            "mode": "payment", "ui_mode": request.uiMode,
            "allow_promotion_codes": True,
            "shipping_address_collection": {"allowed_countries": [pricing.shipping_country]},
            "metadata": metadata,
            "phone_number_collection": {"enabled": False},
        }
        if request.customerEmail:
            params["customer_email"] = str(request.customerEmail)
        if postcard_cents:
            params["line_items"].append({"price_data": POSTCARD_PRODUCT, "quantity": 1})
        shipping_address_provided = request.shippingAddress is not None
        if shipping_address_provided:
            params.pop('shipping_address_collection')
            shipping = request.shippingAddress.model_dump(exclude_none=True)
            if delivery_phone:
                shipping['phone'] = delivery_phone
            params['payment_intent_data'] = {'shipping': shipping}
            metadata['shippingAddressProvided'] = 'true'
        return_url = f"{site_url.rstrip('/')}/success?session_id={{CHECKOUT_SESSION_ID}}"
        if request.uiMode != "hosted":
            # Apple Pay and Google Pay use the card rail. PayPal needs a separate US integration.
            params["allowed_payment_method_types" if request.uiMode == "elements" else "payment_method_types"] = ["card"]
            params["return_url"] = return_url
            if request.uiMode == "embedded":
                params["redirect_on_completion"] = "if_required"
            elif request.uiMode == "elements":
                params["stripe_version"] = "2026-09-30.endive"
        else:
            params["success_url"] = return_url
            params["cancel_url"] = f"{site_url.rstrip('/')}/order"
        session = await asyncio.to_thread(stripe.checkout.Session.create, **params, api_key=stripe_key)
        if customs_id:
            await execute_query(generation_storage.client.table('order_customs_ids').insert({
                'stripe_session_id': session.id,
                'argentina_tax_id': customs_id,
            }))
        return CreateCheckoutSessionResponse(
            session_id=session.id, checkout_url=session.url,
            client_secret=session.client_secret if request.uiMode != "hosted" else None,
            publishable_key=publishable_key,
            price_data=quote, shipping_address_provided=shipping_address_provided,
            argentina_tax_id_saved=customs_id is not None,
        )
    except HTTPException as error:
        if error.status_code == 409:
            # Checkout conflicts use fixed application messages. Never log delivery or payment fields.
            logger.info("Kit checkout conflict: %s postcard=%s missing_only=%s shipping=%s",
                        error.detail, request.shipInstructionsPostcard, request.missingPartsOnly, request.shippingMethod)
        if error.status_code >= 500 or error.detail in ("Kit parts list is unavailable", "Kit parts list is unavailable.", "Kit pricing is unavailable"):
            await owner_alerts.report("Order checkout failed", f"Kit checkout for generation {request.generationId} failed (HTTP {error.status_code}).")
        raise
    except Exception as error:
        # Stripe exceptions may carry customer/payment data; log only diagnostic identifiers.
        def diagnostic_token(field):
            value = getattr(error, field, None)
            return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,99}", value) else None

        logger.error("Checkout creation failed: generation=%s type=%s code=%s param=%s stripe_request=%s",
                     request.generationId, type(error).__name__, diagnostic_token('code'),
                     diagnostic_token('param'), diagnostic_token('request_id'))
        await owner_alerts.report("Order checkout failed", f"Kit checkout for generation {request.generationId} failed ({type(error).__name__}).")
        track_error(error_type=type(error).__name__, error_message="Failed to create checkout session",
                    endpoint="/create-checkout-session", user_id=user_email)
        raise HTTPException(status_code=500, detail="Failed to create checkout session") from error


async def kit_checkout_result(session_id: str, identity: dict):
    _, session = await stripe_accounts.retrieve_session(session_id)
    metadata = session.get("metadata") or {}
    owner = metadata.get("buyerAccountId")
    guest = metadata.get("buyerGuestId")
    matches = (identity.get("authenticated") and owner == identity.get("user_id")) if owner else (
        guest and guest == identity.get("guest_user_id"))
    if (not matches or not metadata.get("generationId") or session.get("mode") != "payment"
            or session.get("livemode") is not stripe_accounts.live_mode()):
        raise HTTPException(404, "Kit checkout not found.")
    paid = session.get("status") == "complete" and session.get("payment_status") in ("paid", "no_payment_required")
    return {"paid": paid, "amount_total": session.get("amount_total"), "currency": session.get("currency")}
