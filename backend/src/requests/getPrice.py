"""Price a saved BOM using exact supplier part/color prices and weights."""
from typing import Annotated
from uuid import UUID
import asyncio
import logging
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from ..utils.authorization import owns_generation
from ..utils.generation_mode import IMPORTED_MODEL_ENDPOINTS
from ..utils.imported_kit import estimated_inventory, imported_inventory
from ..utils.order_inventory import purchased_inventory
from ..utils import auth
from ..utils.generation_storage import generation_storage
from ..utils.pip_drafts import can_read_draft, is_model_draft, read_draft_model
from ..utils.parts_catalog import PartsUnavailable, normalize_part_id, parts_csv_inventory
from ..utils.postcard_purchase import POSTCARD_PRODUCT
from ..utils.posthog_client import track_api_call, track_error
from ..utils.supplier_catalog import get_supplier_catalog

from ..utils.order_pricing import COUNTRY_CODES, OrderPricing, get_member_discount_percent, price_order

logger = logging.getLogger(__name__)
# Hosted All Parts edits, per billing_reserve_generation (monthly plans v4).
IMPORT_CONVERSION_CREDITS = 20
HOSTED_QUOTE_URL = "https://brickai-backend-production.up.railway.app/local-order/quote"


OrderIds = list[Annotated[int, Field(gt=0, strict=True)]]


MAX_ADDITIONAL_KITS = 9


class CartKit(BaseModel):
    generation_id: UUID
    quantity: int = Field(ge=1, le=99, strict=True)


class CartKitQuote(BaseModel):
    generation_id: str
    quantity: int
    total_parts: int
    # Retain the individual inventories only for splitting the combined Stripe line.
    inventory: list["PartPriceDetail"] = Field(exclude=True)


class GetPriceRequest(BaseModel):
    additional_kits: list[CartKit] = Field(default_factory=list, max_length=MAX_ADDITIONAL_KITS)
    selected_order_ids: OrderIds | None = None
    generation_id: str
    compare_owned: bool = False
    missing_only: bool = False
    shipping_country: str = "US"
    quantity: int = Field(default=1, ge=1, le=99, strict=True)

    @field_validator("shipping_country")
    @classmethod
    def valid_country(cls, value):
        value = value.upper()
        if value not in COUNTRY_CODES:
            raise ValueError("Unsupported shipping country")
        return value


class PartPriceDetail(BaseModel):
    part_id: str
    quantity: int
    unit_price: float
    total_price: float
    color_id: int
    sku: str


class PurchasedOrder(BaseModel):
    id: int
    name: str | None = None


class MissingPartsOffer(BaseModel):
    orders: list[PurchasedOrder] = Field(default_factory=list)
    owned_count: int
    missing_count: int
    parts_cents: int
    total_cents: int
    order_pricing: OrderPricing | None = None


class GetPriceResponse(BaseModel):
    postcard_cents: int = Field(default_factory=lambda: POSTCARD_PRODUCT["unit_amount"])
    cart_kits: list[CartKitQuote] | None = None
    missing_parts: MissingPartsOffer | None = None
    ownership_unavailable: bool = False
    generation_id: str
    total_price: float
    total_parts: int
    total_weight: float
    unique_part_types: int
    currency: str = "USD"
    parts_breakdown: list[PartPriceDetail] = Field(default_factory=list)
    message: str
    price_source: str = "Brickwith catalog snapshot"
    order_pricing: OrderPricing | None = None
    conversion_credits: int | None = None


class QuotePart(BaseModel):
    part_id: str = Field(max_length=64)
    color: int = Field(ge=0, strict=True)
    quantity: int = Field(ge=1, le=100_000, strict=True)


class LocalOrderQuoteRequest(GetPriceRequest):
    parts: list[QuotePart] = Field(min_length=1, max_length=5000)


async def fetch_csv_content(url: str) -> str:
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text


def calculate_price(inventory, catalog=None) -> tuple[float, list[PartPriceDetail], float]:
    catalog = catalog or get_supplier_catalog()
    price, weight = catalog.quote(inventory)
    details = []
    for (part_id, color), quantity in inventory.items():
        part = catalog.parts[(normalize_part_id(part_id), color)]
        details.append(PartPriceDetail(part_id=part.part_id + ".dat", color_id=color, sku=part.sku,
            quantity=quantity, unit_price=float(part.unit_price),
            total_price=float((part.unit_price * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))))
    details.sort(key=lambda part: part.total_price, reverse=True)
    return float(price), details, float(weight)


async def load_model_inventory(storage, generation) -> dict:
    if is_model_draft(generation):
        model = await read_draft_model(storage, generation)
        if not model:
            raise HTTPException(409, 'This draft has no saved parts to price.')
        return imported_inventory(model)
    url = generation.get('ldr_url')
    if not url or generation.get('status') != 'completed':
        raise HTTPException(409, 'Your imported model is not ready to price.')
    try:
        model = await storage.download_file_from_storage(url)
    except Exception:
        raise HTTPException(503, 'The imported model is unavailable right now.') from None
    return imported_inventory(model.decode('utf-8'))


async def quote_inventory(request, inventory, auth_info) -> GetPriceResponse:
    inventory = {part: count * request.quantity for part, count in inventory.items()}
    try:
        catalog = get_supplier_catalog()
    except (OSError, ValueError):
        raise HTTPException(503, "Supplier parts catalog is unavailable right now") from None
    total, breakdown, weight = calculate_price(inventory, catalog)
    count = sum(inventory.values())
    pricing = price_order(total, weight, request.shipping_country,
                          member_discount_percent=await get_member_discount_percent(auth_info))
    return GetPriceResponse(generation_id=request.generation_id, total_price=total,
        total_parts=count, total_weight=weight, unique_part_types=len(inventory),
        parts_breakdown=breakdown, price_source=catalog.name, order_pricing=pricing,
        message=f"Parts estimate: ${total:.2f} USD for {count} parts. Catalog prices exclude shipping, tax and discounts.")


async def local_order_quote(request: LocalOrderQuoteRequest) -> GetPriceResponse:
    try:
        inventory = {}
        for item in request.parts:
            part = (normalize_part_id(item.part_id), item.color)
            inventory[part] = inventory.get(part, 0) + item.quantity
        if sum(inventory.values()) > 100_000:
            raise ValueError("Model has too many parts")
        return await quote_inventory(request, inventory, {"is_anonymous": True})
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError:
        raise HTTPException(503, "Supplier parts catalog is unavailable right now") from None


async def fetch_hosted_local_quote(request: GetPriceRequest, generation: dict) -> GetPriceResponse:
    try:
        inventory = await load_model_inventory(generation_storage, generation)
        payload = {**request.model_dump(exclude={"compare_owned", "missing_only", "selected_order_ids", "additional_kits"}), "parts": [
            {"part_id": part, "color": color, "quantity": quantity}
            for (part, color), quantity in inventory.items()
        ]}
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(HOSTED_QUOTE_URL, json=payload)
            if response.status_code == 422:
                raise HTTPException(422, "Some parts are unavailable from the hosted catalog.")
            response.raise_for_status()
            return GetPriceResponse.model_validate(response.json())
    except (PartsUnavailable, UnicodeError):
        raise HTTPException(422, "This model does not have an exact parts list for ordering.") from None
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Hosted pricing is unavailable right now.") from None


async def price_imported_kit(request, generation, auth_info):
    catalog = get_supplier_catalog()
    conversion_credits = None
    inventory = {}
    try:
        inventory = await load_model_inventory(generation_storage, generation)
        inventory = {part: count * request.quantity for part, count in inventory.items()}
        total, breakdown, weight = calculate_price(inventory, catalog)
    except (PartsUnavailable, ValueError):
        conversion_credits = IMPORT_CONVERSION_CREDITS
        estimate = estimated_inventory(inventory, catalog) if inventory else None
        if not estimate:
            return GetPriceResponse(generation_id=request.generation_id, total_price=0,
                total_parts=sum(inventory.values()), total_weight=0, unique_part_types=len(inventory),
                message='Convert unavailable parts to get a kit price.', conversion_credits=conversion_credits)
        total, breakdown, weight = calculate_price(estimate, catalog)
    pricing = price_order(total, weight, request.shipping_country,
                          member_discount_percent=await get_member_discount_percent(auth_info))
    return GetPriceResponse(generation_id=request.generation_id, total_price=total,
        total_parts=sum(inventory.values()), total_weight=weight, unique_part_types=len(inventory),
        parts_breakdown=breakdown, price_source=catalog.name, order_pricing=pricing,
        message='Estimated after conversion' if conversion_credits else 'Exact catalog match',
        conversion_credits=conversion_credits)


async def _full_price(request: GetPriceRequest, auth_info: dict, *, owned_cart_kit=False) -> GetPriceResponse:
    user_email = auth_info.get("user_email", "anonymous") if isinstance(auth_info, dict) else "anonymous"
    track_api_call(endpoint="/getPrice", user_id=user_email, request_data={"generation_id": request.generation_id})
    try:
        generation = await generation_storage.get_generation(request.generation_id)
        if not generation or (owned_cart_kit and not owns_generation(generation, auth_info)):
            raise HTTPException(404, "Generation not found")
        draft = is_model_draft(generation)
        if draft and not can_read_draft(generation, auth_info):
            raise HTTPException(404, "Generation not found")
        if (owned_cart_kit or request.additional_kits) and generation.get("status") != "completed" and not draft:
            raise HTTPException(409, "This build has no saved model to order.")
        if auth.LOCAL_DB_ENABLED:
            try:
                return await fetch_hosted_local_quote(request, generation)
            except HTTPException as exc:
                if generation.get("endpoint") not in IMPORTED_MODEL_ENDPOINTS or exc.status_code != 422:
                    raise
                return GetPriceResponse(generation_id=request.generation_id, total_price=0, total_parts=0,
                    total_weight=0, unique_part_types=0, message="Convert unavailable parts to get a kit price.",
                    conversion_credits=IMPORT_CONVERSION_CREDITS)
        if generation.get('endpoint') in IMPORTED_MODEL_ENDPOINTS:
            return await price_imported_kit(request, generation, auth_info)
        if draft:
            try:
                inventory = await load_model_inventory(generation_storage, generation)
                return await quote_inventory(request, inventory, auth_info)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        url = generation.get("parts_list_csv_url")
        if not url:
            raise HTTPException(400, "Parts list CSV not found")
        try:
            content = await fetch_csv_content(url)
        except httpx.HTTPError:
            raise HTTPException(503, "Parts list is unavailable right now") from None
        try:
            return await quote_inventory(request, parts_csv_inventory(content), auth_info)
        except PartsUnavailable as exc:
            raise HTTPException(422, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    except HTTPException:
        raise
    except (OSError, ValueError):
        raise HTTPException(503, "Supplier parts catalog is unavailable right now") from None
    except Exception as exc:
        logger.exception("Price calculation failed")
        track_error(error_type=type(exc).__name__, error_message=str(exc), endpoint="/getPrice", user_id=user_email)
        raise HTTPException(500, "Internal server error") from None

async def _cart_price(request: GetPriceRequest, auth_info: dict) -> GetPriceResponse:
    if (not auth_info.get("authenticated") or not auth_info.get("user_id")
            or auth_info.get("is_anonymous") or auth_info.get("is_developer")):
        raise HTTPException(401, "Sign in to order multiple sets.")
    try:
        primary_id = UUID(request.generation_id)
    except ValueError:
        raise HTTPException(422, "Invalid model ID for this cart.") from None
    kits = [CartKit(generation_id=primary_id, quantity=request.quantity), *request.additional_kits]
    if len({kit.generation_id for kit in kits}) != len(kits):
        raise HTTPException(422, "Each model must appear once. Use quantity for extra copies.")

    quotes = await asyncio.gather(
        _full_price(request, auth_info),
        *(_full_price(GetPriceRequest(generation_id=str(kit.generation_id), quantity=kit.quantity,
            shipping_country=request.shipping_country), auth_info, owned_cart_kit=True)
          for kit in request.additional_kits),
    )
    if any(quote.conversion_credits is not None or not quote.parts_breakdown for quote in quotes):
        raise HTTPException(409, "One of the selected models needs an orderable parts list.")
    inventory = Counter()
    for quote in quotes:
        for item in quote.parts_breakdown:
            inventory[normalize_part_id(item.part_id), item.color_id] += item.quantity
    try:
        combined = await quote_inventory(request.model_copy(update={"quantity": 1}), inventory, auth_info)
    except PartsUnavailable as exc:
        raise HTTPException(422, str(exc)) from None
    combined.cart_kits = [
        CartKitQuote(generation_id=str(kit.generation_id), quantity=kit.quantity, total_parts=quote.total_parts,
                     inventory=quote.parts_breakdown)
        for kit, quote in zip(kits, quotes, strict=True)
    ]
    return combined


async def get_price(request: GetPriceRequest, auth_info: dict) -> GetPriceResponse:
    full = await (_cart_price(request, auth_info) if request.additional_kits else _full_price(request, auth_info))
    if not request.missing_only and not request.compare_owned:
        return full
    if full.conversion_credits is not None:
        return full
    try:
        owned, orders = await purchased_inventory(auth_info, request.selected_order_ids)
    except Exception:
        if request.missing_only:
            raise HTTPException(409, "Could not verify your purchased parts. Refresh the quote and try again.") from None
        return full.model_copy(update={"ownership_unavailable": True})
    if not orders:
        if request.missing_only:
            raise HTTPException(409, "No purchased parts were found for this account.")
        return full
    required = Counter({(normalize_part_id(item.part_id), item.color_id): item.quantity for item in full.parts_breakdown})
    missing = required - owned
    missing_count = sum(missing.values())
    if missing == required:
        partial = full
    elif missing:
        # The full quote already scaled the inventory for the requested kit quantity.
        partial = await quote_inventory(request.model_copy(update={"quantity": 1}), missing, auth_info)
    else:
        partial = GetPriceResponse(generation_id=request.generation_id, total_parts=0, total_price=0,
            total_weight=0, unique_part_types=0, message="You already own every part.")
    partial.cart_kits = full.cart_kits
    pricing = partial.order_pricing
    offer = MissingPartsOffer(orders=orders, owned_count=full.total_parts - missing_count, missing_count=missing_count,
        parts_cents=pricing.parts_cents if pricing else 0, total_cents=pricing.total_cents if pricing else 0,
        order_pricing=pricing)
    return (partial if request.missing_only else full).model_copy(update={"missing_parts": offer})
