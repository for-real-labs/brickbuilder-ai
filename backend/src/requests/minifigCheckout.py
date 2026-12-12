"""Fixed-price sticker kits with exact Brickwith SKUs and immutable checkout artwork."""
import asyncio
import base64
import io
import os
from decimal import Decimal, ROUND_CEILING

import resend
import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image
from pydantic import BaseModel, Field
from typing import Annotated
from fastapi import Path as PathParam

from ..utils import stripe_accounts
from ..utils.auth import get_optional_identity
from ..utils.database import execute_query
from ..utils.generation_storage import generation_storage
from ..utils.order_pricing import get_member_discount_percent
from ..utils.supplier_catalog import get_supplier_catalog
from .buildBuddy import limit_buddy_requests

router = APIRouter(prefix="/minifig")
# Each entry is a specific part/color variant in the deployed Brickwith catalog.
OPTIONS = (
    ("Extra head", "Yellow head", "3626b", 14),
    ("Extra head", "Light nougat head", "3626b", 78),
    ("Hair or hat", "Reddish brown tousled hair", "23186", 70),
    ("Hair or hat", "Black hair bun", "99240", 0),
    ("Hair or hat", "Red baseball cap", "11303", 4),
    ("Hair or hat", "Black top hat", "3878", 0),
    ("Hair or hat", "Yellow construction helmet", "3833", 14),
    ("Handheld", "Silver-gray toy sword", "95673", 71),
    ("Handheld", "Gold magic wand", "6124", 297),
    ("Handheld", "Black camera", "30089b", 0),
)
ACCESSORY_SHIPPING = 599


def catalog(discount):
    parts = get_supplier_catalog().parts
    options = []
    for group, name, part_id, color in OPTIONS:
        part = parts.get((part_id, color))
        if not part or not part.unit_price or part.max_quantity == 0:
            continue
        # Preserve >= 25% piece margin even after the Creator discount.
        regular = max(100, int((part.unit_price * 100 / Decimal(".60")).to_integral_value(rounding=ROUND_CEILING)))
        cents = (regular * (100-discount) + 99) // 100
        options.append(dict(group=group, name=name, sku=part.sku, cents=cents,
            part_id=part_id, color=color))
    return {"base_cents": 3000 * (100-discount) // 100, "accessory_shipping_cents": ACCESSORY_SHIPPING, "options": options}


@router.get("/catalog")
async def minifig_catalog(response: Response, identity: dict = Depends(get_optional_identity)):
    response.headers["Cache-Control"] = "private, no-store"
    return catalog(await get_member_discount_percent(identity))


class Checkout(BaseModel):
    sheet: str = Field(max_length=7_800_000)
    accessories: list[str] = Field(default_factory=list, max_length=3)
    total_cents: int = Field(gt=0)


def printable_sheet(src):
    try:
        prefix, encoded = src.split(",", 1)
        if prefix != "data:image/png;base64":
            raise ValueError
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as image:
            if image.size != (1200, 1200) or image.format != "PNG":
                raise ValueError
            rgb = image.convert("RGB")
            if all(lo == hi for lo, hi in rgb.getextrema()):
                raise ValueError
            out = io.BytesIO()
            rgb.save(out, format="PNG", dpi=(600, 600))
            return base64.b64encode(out.getvalue()).decode()
    except (ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Place a sticker on the figure before ordering.") from None


def order_items(prices, skus):
    options = {p["sku"]: p for p in prices["options"]}
    selected = [options[sku] for sku in skus if sku in options]
    if len(selected) != len(skus) or len({p["group"] for p in selected}) != len(skus):
        raise HTTPException(422, "Choose one available accessory per category.")
    lines = [{"name": "Blank minifig and custom sticker sheet", "cents": prices["base_cents"]}]
    lines.extend({k: p[k] for k in ("name", "sku", "cents")} for p in selected)
    if selected:
        lines.append({"name": "Accessory shipping", "cents": prices["accessory_shipping_cents"]})
    return lines


def designs():
    return generation_storage.client.table("minifig_order_designs")


@router.post("/checkout")
async def checkout(body: Checkout, request: Request, identity: dict = Depends(get_optional_identity)):
    limit_buddy_requests(request, identity)
    prices = catalog(await get_member_discount_percent(identity))
    lines = order_items(prices, body.accessories)
    if sum(line["cents"] for line in lines) != body.total_cents:
        raise HTTPException(409, "Your price has changed. Refresh the page to review it.")
    sheet = await asyncio.to_thread(printable_sheet, body.sheet)
    metadata = {"product": "custom_minifig", "shipInstructionsPostcard": "false"}
    params = {}
    if identity.get("authenticated") and not identity.get("is_developer"):
        metadata["buyerAccountId"] = identity["user_id"]
        if identity.get("user_email"):
            params["customer_email"] = identity["user_email"]
    elif identity.get("guest_user_id") and not identity.get("is_developer"):
        metadata["buyerGuestId"] = identity["guest_user_id"]
    site = os.environ["SITE_URL"].rstrip("/")
    session = await asyncio.to_thread(stripe.checkout.Session.create,
        mode="payment", payment_method_types=["card"], metadata=metadata,
        shipping_address_collection={"allowed_countries": ["US"]},
        line_items=[{"price_data": {"currency": "usd", "unit_amount": line["cents"],
                    "product_data": {"name": line["name"]}}, "quantity": 1} for line in lines],
        success_url=site + "/success?product=minifig&session_id={CHECKOUT_SESSION_ID}",
        cancel_url=site + "/?design=minifig", api_key=stripe_accounts.secret_key(stripe_accounts.checkout_account()), **params)
    await execute_query(designs().insert({"session_id": session.id, "sheet": sheet, "items": lines}))
    return {"url": session.url}


@router.get("/checkout/{session_id}")
async def checkout_result(session_id: Annotated[str, PathParam(pattern=r"^cs_(?:test|live)_[A-Za-z0-9]+$", max_length=250)],
                          response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    _, session = await stripe_accounts.retrieve_session(session_id)
    if session.get("metadata", {}).get("product") != "custom_minifig":
        raise HTTPException(404, "Minifig checkout not found.")
    return {"amount_total": session.amount_total, "currency": session.currency,
            "id": session.id, "paid": session.payment_status == "paid"}


async def record_minifig(session, shipping, payment_intent):
    snapshot = (await execute_query(designs().select("*").eq("session_id", session.id).limit(1))).data[0]
    items = snapshot["items"]
    if (session.get("currency") != "usd" or sum(item["cents"] for item in items) != session.amount_total
            or not shipping.get("email") or not shipping["address"].get("country")):
        raise HTTPException(503, "Could not reconcile this paid minifig order.")
    shipping.update(product="custom_minifig", items=items)
    order_id = await generation_storage.update_payment_status(generation_id=None, amount_paid=session.amount_total,
        stripe_session_id=session.id, stripe_payment_intent=payment_intent, shipping_info=shipping)
    if not order_id:
        order_id = (await execute_query(generation_storage.client.table("orders").select("id")
                    .eq("stripe_session_id", session.id).limit(1))).data[0]["id"]
    summary = "\n".join(f'{item["name"]} — ${item["cents"]/100:.2f}' for item in items)
    total = f'Total paid: ${session.amount_total/100:.2f}'
    address = "\n".join(str(x) for x in (shipping["name"], *shipping["address"].values()) if x)
    customer = {"to": [shipping["email"]], "subject": f"Your BrickBuilder minifig order #{order_id}",
        "text": f"Thank you for your order! Your blank figure and custom sticker sheet may arrive separately. Trim each sticker along its outline.\n\n{summary}\n{total}\n\nShipping to\n{address}\n\nhttps://brickbuilder.ai/dashboard?tab=orders&order={order_id}"}
    skus = "\n".join(f'{i["sku"]} × 1 ({i["name"]})' for i in items if i.get("sku"))
    owner = {"to": ["jakejohnson3700@gmail.com"], "subject": f"Fulfill custom minifig order #{order_id}",
        "text": f"Ship one blank solid-color minifig from https://brickbrosbrand.com/products/blank-solid-color-minifigure. Print the attached PNG with https://printify.com/app/products/400/generic-brand/kiss-cut-stickers on white 3 × 3 inch vinyl. Set the artwork width and height to exactly 2 inches. Ship selected accessory SKUs through Brickwith.\n\n{skus}\n{summary}\n{total}\n\n{shipping['email']}\n{address}",
        "attachments": [{"filename": f"minifig-{order_id}-2x2-inches.png", "content": snapshot["sheet"]}]}
    resend.api_key = os.environ["RESEND_API_KEY"]
    for role, message in (("customer", customer), ("owner", owner)):
        flag = f"{role}_emailed"
        if not snapshot.get(flag):
            await asyncio.to_thread(resend.Emails.send, {"from": "BrickBuilder <no-reply@info.brickbuilder.ai>", **message},
                                    {"idempotency_key": f"minifig/{session.id}/{role}"})
            await execute_query(designs().update({flag: True}).eq("session_id", session.id))
