"""Select a Stripe account from server configuration, stored ownership, or a signed webhook."""
import asyncio
import os
from contextvars import ContextVar

import stripe
from fastapi import HTTPException

LEGACY = "legacy"
ATLAS = "atlas"
webhook_account = ContextVar("stripe_webhook_account", default=LEGACY)


def live_mode():
    return os.getenv("API_MODE", "local") == "production"


def checkout_account():
    if not live_mode() or os.getenv("STRIPE_ATLAS_CHECKOUT_ENABLED") != "true":
        return LEGACY
    atlas_secret = os.getenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE")
    if not atlas_secret or atlas_secret == os.getenv("STRIPE_WEBHOOK_SECRET_LIVE") or not os.getenv("STRIPE_ATLAS_PORTAL_ID_LIVE"):
        raise HTTPException(503, "Payment configuration is unavailable.")
    return ATLAS


def secret_key(account=LEGACY, *, live=None):
    if live is None:
        live = live_mode()
    if account == LEGACY:
        name = "STRIPE_SECRET_KEY_LIVE" if live else "STRIPE_SECRET_KEY"
    elif account == ATLAS and live:
        name = "STRIPE_ATLAS_SECRET_KEY_LIVE"
    else:
        raise ValueError("Invalid Stripe account for this environment")
    key = os.getenv(name)
    if not key:
        raise HTTPException(503, "Payment configuration is unavailable.")
    return key


def atlas_publishable_key(account):
    if account != ATLAS:
        return None
    key = os.getenv("STRIPE_ATLAS_PUBLISHABLE_KEY_LIVE", "")
    if not key.startswith("pk_live_"):
        raise HTTPException(503, "Payment configuration is unavailable.")
    return key


def verify_webhook(payload, signature):
    live = live_mode()
    legacy = os.getenv("STRIPE_WEBHOOK_SECRET_LIVE" if live else "STRIPE_WEBHOOK_SECRET")
    atlas = os.getenv("STRIPE_ATLAS_WEBHOOK_SECRET_LIVE") if live else None
    if not legacy:
        raise HTTPException(500, "Webhook secret not configured")
    for account, secret in ((LEGACY, legacy), (ATLAS, atlas)):
        if secret:
            try:
                event = stripe.Webhook.construct_event(payload, signature, secret)
            except stripe.SignatureVerificationError:
                continue
            return account, event
    raise HTTPException(400, "Invalid signature")


def live_accounts():
    return (LEGACY, ATLAS) if live_mode() and os.getenv("STRIPE_ATLAS_SECRET_KEY_LIVE") else (LEGACY,)


async def retrieve_session(session_id):
    accounts = live_accounts()
    for account in accounts:
        try:
            session = await asyncio.to_thread(stripe.checkout.Session.retrieve, session_id, api_key=secret_key(account))
        except stripe.InvalidRequestError as error:
            if error.code != "resource_missing":
                raise
        else:
            return account, session
    raise HTTPException(404, "Checkout session not found.")
