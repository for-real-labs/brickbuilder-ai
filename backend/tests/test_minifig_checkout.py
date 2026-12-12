import asyncio
import base64
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from PIL import Image

from src.requests import minifigCheckout as kit


def face_sheet():
    image = Image.new("RGB", (1200, 1200), "white")
    image.paste("red", (94, 71, 307, 213))  # 9 × 6 mm face at 600 dpi
    out = io.BytesIO()
    image.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def test_face_prints_at_600_dpi():
    with Image.open(io.BytesIO(base64.b64decode(kit.printable_sheet(face_sheet())))) as image:
        assert image.getpixel((100, 100)) == (255, 0, 0)
        assert image.info["dpi"][0] == pytest.approx(600, abs=.1)
    with pytest.raises(HTTPException):
        kit.printable_sheet("data:image/png;base64,AAA")


@pytest.mark.parametrize("discount,base", [(0, 3000), (20, 2400)])
def test_price_includes_margin_and_one_accessory_delivery(discount, base):
    prices = kit.catalog(discount)
    assert len(prices["options"]) == len(kit.OPTIONS)
    assert kit.order_items(prices, []) == [{"name": "Blank minifig and custom sticker sheet", "cents": base}]
    parts = kit.get_supplier_catalog().parts
    for p in prices["options"]:
        cost = parts[p["part_id"], p["color"]].unit_price * 100
        assert (p["cents"] - cost) / p["cents"] > .20
    picks = [next(o for o in prices["options"] if o["group"] == group) for group in ("Extra head", "Hair or hat", "Handheld")]
    lines = kit.order_items(prices, [p["sku"] for p in picks])
    assert [x["cents"] for x in lines] == [base, *(p["cents"] for p in picks), kit.ACCESSORY_SHIPPING]
    for invalid in [["unknown"], [picks[0]["sku"]] * 2]:
        with pytest.raises(HTTPException):
            kit.order_items(prices, invalid)


def test_checkout_freezes_exact_art_and_server_side_line_items(monkeypatch):
    create = Mock(return_value=SimpleNamespace(id="cs_test_kit", url="https://checkout.stripe.com/test"))
    monkeypatch.setattr(kit.stripe.checkout.Session, "create", create)
    monkeypatch.setattr(kit, "get_member_discount_percent", AsyncMock(return_value=20))
    monkeypatch.setattr(kit, "limit_buddy_requests", Mock())
    monkeypatch.setattr(kit.stripe_accounts, "secret_key", lambda _: "test")
    monkeypatch.setenv("SITE_URL", "https://example.com")
    table = Mock()
    monkeypatch.setattr(kit, "designs", lambda: table)
    monkeypatch.setattr(kit, "execute_query", AsyncMock())
    body = kit.Checkout(sheet=face_sheet(), accessories=["GDS-1417-030"], total_cents=2400 + 80 + 599)
    buyer = {"authenticated": True, "user_id": "buyer", "user_email": "buyer@example.com"}
    asyncio.run(kit.checkout(body, None, buyer))
    session = create.call_args.kwargs
    assert session["metadata"]["buyerAccountId"] == "buyer"
    assert [i["price_data"]["unit_amount"] for i in session["line_items"]] == [2400, 80, 599]
    assert table.insert.call_args.args[0]["sheet"] == kit.printable_sheet(body.sheet)
    body.total_cents = 1
    with pytest.raises(HTTPException, match="price has changed"):
        asyncio.run(kit.checkout(body, None, buyer))
    assert create.call_count == 1


def test_paid_webhook_delivers_art_and_retry_only_sends_pending_email(monkeypatch):
    saved = {"sheet": kit.printable_sheet(face_sheet()), "items": kit.order_items(kit.catalog(0), ["GDS-2035-035"])}
    session = SimpleNamespace(id="cs_test_paid", amount_total=3699, get=lambda key: "usd" if key == "currency" else None)
    shipping = {"name": "Recipient", "address": {"country": "US", "line1": "Street"}, "email": "buyer@example.com"}
    monkeypatch.setattr(kit, "designs", Mock())
    store = SimpleNamespace(update_payment_status=AsyncMock(side_effect=[42, None]), client=Mock())
    monkeypatch.setattr(kit, "generation_storage", store)
    responses = [SimpleNamespace(data=[saved]), None, None, SimpleNamespace(data=[{**saved, "customer_emailed": True}]), SimpleNamespace(data=[{"id": 42}]), None]
    monkeypatch.setattr(kit, "execute_query", AsyncMock(side_effect=responses))
    send = Mock()
    monkeypatch.setattr(kit.resend.Emails, "send", send)
    monkeypatch.setenv("RESEND_API_KEY", "unit-test")
    for _ in range(2):
        asyncio.run(kit.record_minifig(session, shipping, "pi_paid"))
    assert store.update_payment_status.call_args.kwargs["shipping_info"]["items"] == saved["items"]
    assert len(send.call_args_list) == 3
    first, owner, retry = send.call_args_list
    assert first.args[0]["to"] == ["buyer@example.com"]
    assert "Gold magic wand" in first.args[0]["text"]
    assert owner.args[0]["attachments"][0]["content"] == saved["sheet"]
    assert "GDS-2035-035" in owner.args[0]["text"]
    assert owner == retry
