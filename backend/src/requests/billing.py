"""Authenticated billing routes. Browser input never controls prices or owners."""
import logging
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from ..utils import billing, meta_subscription, owner_alerts
from ..utils.auth import get_optional_identity

router = APIRouter(prefix="/billing", tags=["billing"])
logger = logging.getLogger(__name__)


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    meta_click: meta_subscription.MetaClick | None = None
    gclid: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]+$", max_length=500)
    plan_key: Literal["builder", "creator"]
    ui_mode: Literal["hosted", "elements"] = "hosted"


class PortalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["manage", "cancel"] = "manage"


class SyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str | None = Field(default=None, pattern=r"^cs_[A-Za-z0-9_]+$", max_length=300)


async def run(operation, *, checkout_kind=None):
    try:
        return await operation
    except HTTPException as error:
        if checkout_kind and error.status_code >= 500:
            await owner_alerts.report('Payment checkout failed', f'{checkout_kind} checkout failed (HTTP {error.status_code}).')
        raise
    except Exception as error:
        if checkout_kind:
            await owner_alerts.report('Payment checkout failed', f'{checkout_kind} checkout failed ({type(error).__name__}).')
        logger.error("Billing operation failed (%s)", type(error).__name__)
        raise HTTPException(503, "Billing is temporarily unavailable. Please try again.") from error


@router.get("/plans")
async def plans():
    enabled = False
    ready = billing.local_unmetered()
    capacity = {"available": False, "checkout_available": False}
    try:
        config = await billing.settings()
        ready = config.get("policy_version") == 2
        enabled = bool(config["enabled"] and config.get("policy_version") == 2)
        if enabled:
            capacity = await billing.capacity()
    except Exception:
        pass
    from ..utils.apple_billing import ready as apple_ready
    return {"apple_ready": apple_ready(), "plans": billing.PLANS, "enabled": enabled, "ready": ready, **capacity}


@router.get("/account")
async def account(identity: dict = Depends(get_optional_identity)):
    return await run(billing.account(identity))


@router.get("/failed-payment")
async def failed_payment(identity: dict = Depends(get_optional_identity)):
    return await run(billing.failed_payment(identity))


@router.post("/checkout")
async def checkout(request: CheckoutRequest, http_request: Request, identity: dict = Depends(get_optional_identity)):
    attribution = meta_subscription.checkout_metadata(request.meta_click, http_request.headers, live=billing.live_mode())
    return await run(billing.checkout(identity, request.plan_key, request.ui_mode, request.gclid, meta_attribution=attribution), checkout_kind="Subscription")


@router.post("/portal")
async def portal(request: PortalRequest, identity: dict = Depends(get_optional_identity)):
    return await run(billing.portal(identity, cancel=request.action == "cancel"))


@router.post("/sync")
async def sync(request: SyncRequest, identity: dict = Depends(get_optional_identity)):
    return await run(billing.sync_checkout(identity, request.session_id))


class AppleTransactionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    transaction_id: str = Field(pattern=r'^\d{1,40}$')


class AppleNotificationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    signedPayload: str = Field(min_length=1, max_length=100000)


@router.post('/apple/prepare')
async def apple_prepare(identity: dict = Depends(get_optional_identity)):
    from ..utils import apple_billing
    return await run(apple_billing.prepare(identity))


@router.post('/apple/sync')
async def apple_sync(request: AppleTransactionRequest, identity: dict = Depends(get_optional_identity)):
    from ..utils import apple_billing
    return await run(apple_billing.sync(identity, request.transaction_id))


@router.post('/apple/notifications')
async def apple_notifications(request: AppleNotificationRequest):
    from ..utils import apple_billing
    return await run(apple_billing.notification(request.signedPayload))


class CreditPackRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    pack_key: Literal['100', '600']
    ui_mode: Literal['hosted', 'elements'] = 'hosted'


@router.post('/credits/checkout')
async def credit_checkout(request: CreditPackRequest, identity: dict = Depends(get_optional_identity)):
    from ..utils import credit_packs
    return await run(credit_packs.checkout(identity, request.pack_key, request.ui_mode), checkout_kind="Credit pack")


@router.post('/apple/credits/prepare')
async def apple_credit_prepare(identity: dict = Depends(get_optional_identity)):
    from ..utils import apple_billing
    return await run(apple_billing.prepare(identity, consumable=True))


class PromoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=100)


@router.post('/promo')
async def promo(request: PromoRequest, identity: dict = Depends(get_optional_identity)):
    return await run(billing.redeem_promo(identity, request.code))


from .google_ads_feed import feed

router.add_api_route("/google-ads/conversions.csv", feed, methods=["GET"], include_in_schema=False)
