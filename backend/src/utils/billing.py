"""Verified Stripe subscriptions and the server-owned generation credit wallet."""
import asyncio
import os
import time
from datetime import datetime, timezone
from uuid import UUID

import stripe
from fastapi import HTTPException

from . import auth, meta_subscription, stripe_accounts
from .database import execute_query

PLANS = (
    {"key": "builder", "name": "Builder", "monthly_cents": 299, "credits": 225},
    {"key": "creator", "name": "Creator", "monthly_cents": 1999, "credits": 1500},
)
PAID_PLANS = {p["key"]: p for p in PLANS if p["monthly_cents"]}
# Retired plans still need invoice reconciliation and cancellation support.
SUBSCRIPTION_PLANS = {**PAID_PLANS,
    "master": {"key": "master", "name": "Master Builder", "monthly_cents": 3900, "credits": 1000}}
BILLING_TAG = "brickbuilder_credits_v3"
ATLAS_RENEWAL_SOURCE = "brickbuilder_atlas_renewal_source"
ATLAS_PREPAID_CUTOVER = "BrickBuilder Atlas prepaid cutover"


def live_mode():
    return os.getenv("API_MODE", "local") == "production"


def stripe_key(account=None):
    return stripe_accounts.secret_key(account or stripe_accounts.webhook_account.get())


def account_id(identity):
    if identity.get("is_anonymous") or identity.get("is_developer") or not identity.get("authenticated"):
        raise HTTPException(401, "Sign in to manage your credits and subscription.")
    try:
        return str(UUID(identity["user_id"]))
    except (KeyError, ValueError, TypeError):
        raise HTTPException(401, "Sign in to manage your credits and subscription.") from None


def client():
    if not auth.SUPABASE_ENABLED or not auth.supabase_client:
        raise HTTPException(503, "Subscriptions are available on the hosted BrickBuilder app.")
    return auth.supabase_client


async def rpc(name, **params):
    result = await execute_query(client().rpc(name, params))
    data = result.data
    return data[0] if isinstance(data, list) and len(data) == 1 else data


async def settings():
    result = await execute_query(client().table("billing_settings").select("*").eq("id", True).single())
    return result.data


async def require_enabled():
    config = await settings()
    if not config["enabled"] or config.get("policy_version") != 2:
        raise HTTPException(503, "Subscriptions are getting ready. Please check back shortly.")


async def capacity():
    return await rpc("billing_capacity", p_live=live_mode())


async def wallet(user_id):
    return await rpc("billing_account", p_user_id=user_id, p_live=live_mode())


def apple_active(row):
    return bool(row.get("apple_plan") and row.get("apple_expires_at")
                and datetime.fromisoformat(row["apple_expires_at"].replace("Z", "+00:00")) > datetime.now(timezone.utc))


def effective_plan(row):
    if apple_active(row):
        return row["apple_plan"]
    return "builder" if row.get("external_tester") else row["plan_key"]


def has_paid_features(row):
    if row.get("external_tester") or apple_active(row):
        return True
    return (row["plan_key"] in SUBSCRIPTION_PLANS
            and row["subscription_status"] in ("active", "past_due")
            and datetime.fromisoformat(row["period_end"].replace("Z", "+00:00")) > datetime.now(timezone.utc))


def local_unmetered():
    return not auth.SUPABASE_ENABLED and os.getenv("API_MODE", "local") == "local"


async def require_generation_subscription(identity):
    if local_unmetered() or identity.get("is_developer"):
        return
    if (identity.get("authenticated") and not identity.get("is_anonymous")
            and has_paid_features(await wallet(account_id(identity)))):
        return
    raise auth.subscription_required()


async def require_paid_features(identity):
    if local_unmetered():
        return
    config = await settings()
    if not config["enabled"]:
        return
    if (identity.get("authenticated") and not identity.get("is_anonymous")
            and not identity.get("is_developer") and has_paid_features(await wallet(account_id(identity)))):
        return
    raise HTTPException(403, detail={"code": "BB_PAID_FEATURE_REQUIRED",
        "message": "IO exports require a Builder or Creator subscription."})


async def ordered_instruction_models(user_id, generation_id=None):
    """Orders belong to accounts through the exact generation, as in My Orders."""
    query = (client().table("orders")
             .select("generation_id,generations!inner(user_id,user_type)")
             .eq("generations.user_id", user_id)
             .eq("generations.user_type", "authenticated")
             .eq("cancelled", False))
    if generation_id:
        query = query.eq("generation_id", generation_id).limit(1)
    result = await execute_query(query)
    return sorted({order["generation_id"] for order in result.data or []})


def public_wallet(row):
    end = datetime.fromisoformat(row["period_end"].replace("Z", "+00:00"))
    remaining = row["monthly_remaining"] if end > datetime.now(timezone.utc) else 0
    bonus_available = min(row["bonus_remaining"], max(0, 5-row.get("bonus_used", 0)))
    tester = bool(row.get("external_tester"))
    return {
        "bonus_available": bonus_available,
        "trial_expires_at": row.get("external_tester_expires_at") if tester else None,
        "plan_key": effective_plan(row), "monthly_credits": row["monthly_credits"],
        "monthly_remaining": remaining, "bonus_remaining": row["bonus_remaining"],
        "credits_remaining": remaining + bonus_available + max(0, row.get("apple_remaining", 0)),
        "apple_remaining": max(0, row.get("apple_remaining", 0)),
        "subscription_provider": "external_tester" if tester else "apple" if apple_active(row) else "stripe" if row.get("stripe_subscription_id") else None,
        "apple_plan": row.get("apple_plan"), "apple_expires_at": row.get("apple_expires_at"),
        "period_start": row["period_start"], "period_end": row["period_end"],
        "payment_status_version": row.get("sync_version") if row["subscription_status"] in ("past_due", "unpaid") else None,
        "subscription_status": "none" if tester else row["subscription_status"],
        "cancel_at_period_end": not tester and row["cancel_at_period_end"],
        "has_subscription": tester or apple_active(row) or row["subscription_status"] not in ("none", "canceled", "incomplete_expired"),
    }


async def account(identity):
    user_id = account_id(identity)
    row = await wallet(user_id)
    history = await execute_query(client().table("billing_credit_history")
        .select("id,kind,amount,bucket,created_at").eq("user_id", user_id)
        .eq("livemode", live_mode()).order("id", desc=True).limit(30))
    config = await settings()
    return {**public_wallet(row), "history": history.data, "paid_features": not config["enabled"] or has_paid_features(row),
            "ordered_instruction_models": await ordered_instruction_models(user_id),
            "enabled": bool(config["enabled"] and config.get("policy_version") == 2), **(await capacity())}


def lookup_key(plan_key):
    return f"brickbuilder_{plan_key}_monthly_{'v3' if plan_key == 'master' else 'v4'}"


async def price_for(plan_key, account=None):
    if plan_key not in PAID_PLANS:
        raise HTTPException(400, "Choose Builder or Creator.")
    plan = PAID_PLANS[plan_key]
    prices = await asyncio.to_thread(stripe.Price.list, active=True,
        lookup_keys=[lookup_key(plan_key)], limit=2, api_key=stripe_key(account))
    if len(prices.data) != 1:
        raise HTTPException(503, "This plan is temporarily unavailable. Please try again.")
    price = prices.data[0]
    recurring = price.get("recurring") or {}
    if (price.get("unit_amount") != plan["monthly_cents"] or price.get("currency") != "usd"
            or recurring.get("interval") != "month" or recurring.get("interval_count") != 1
            or price.get("livemode") is not live_mode()):
        raise HTTPException(503, "This plan is temporarily unavailable. Please try again.")
    return price


def site_url():
    # Never accept a redirect/customer/price from the browser.
    return os.getenv("SITE_URL", "https://brickbuilder.ai").rstrip("/")


async def portal(identity, *, cancel=False, plan_key=None):
    user_id = account_id(identity)
    row = await wallet(user_id)
    if row.get("external_tester") or not row.get("stripe_customer_id") or not row.get("stripe_subscription_id"):
        raise HTTPException(409, "You do not have a subscription to manage.")
    account = row.get("stripe_account", stripe_accounts.LEGACY)
    config = await settings()
    configuration = config.get("live_portal_id" if live_mode() else "test_portal_id")
    if account == stripe_accounts.ATLAS:
        configuration = os.getenv("STRIPE_ATLAS_PORTAL_ID_LIVE")
    if not configuration:
        raise HTTPException(503, "Billing is temporarily unavailable. Please try again.")
    args = {"customer": row["stripe_customer_id"], "configuration": configuration,
            "return_url": site_url() + "/billing"}
    if cancel:
        args["flow_data"] = {"type": "subscription_cancel", "subscription_cancel": {"subscription": row["stripe_subscription_id"]}}
    elif plan_key:
        await require_enabled()
        if not (await capacity())["checkout_available"]:
            raise HTTPException(503, "Plan changes are temporarily at capacity. You can still manage or cancel your subscription.")
        sub = await asyncio.to_thread(stripe.Subscription.retrieve, row["stripe_subscription_id"], api_key=stripe_key(account))
        price = await price_for(plan_key, account)
        items = sub["items"]["data"]
        if len(items) != 1 or sub["customer"] != row["stripe_customer_id"]:
            raise HTTPException(409, "Please manage this subscription in billing settings.")
        args["flow_data"] = {"type": "subscription_update_confirm", "subscription_update_confirm": {
            "subscription": sub.id, "items": [{"id": items[0]["id"], "price": price.id, "quantity": 1}]}}
    session = await asyncio.to_thread(stripe.billing_portal.Session.create, **args, api_key=stripe_key(account))
    return {"url": session.url}


def checkout_response(session, ui_mode, account=stripe_accounts.LEGACY):
    if ui_mode == "elements":
        result = {"session_id": session.id, "client_secret": session.client_secret}
        if key := stripe_accounts.atlas_publishable_key(account):
            result["publishable_key"] = key
        return result
    return {"url": session.url}


async def new_stripe_customer(identity, user_id, account):
    return await asyncio.to_thread(
        stripe.Customer.create, email=identity.get("user_email"),
        metadata={"brickbuilder_user_id": user_id, "integration": BILLING_TAG},
        idempotency_key=f"bb-customer-v1:{live_mode()}:{user_id}", api_key=stripe_key(account),
    )


async def move_returning_customer(identity, user_id, row, subscriptions, ui_mode):
    if (not live_mode() or subscriptions.get("has_more")
            or row.get("subscription_status") not in ("none", "canceled", "incomplete_expired")
            or stripe_accounts.checkout_account() != stripe_accounts.ATLAS):
        return None
    if row.get("stripe_subscription_id"):
        pending = await execute_query(client().table("stripe_atlas_renewal_handoffs")
            .select("legacy_subscription").eq("legacy_subscription", row["stripe_subscription_id"]).limit(1))
        if pending.data:
            raise HTTPException(409, "Your subscription renewal is being moved. Check Billing for your current plan.")

    legacy_key = stripe_key(stripe_accounts.LEGACY)
    customer = row["stripe_customer_id"]
    sessions = await asyncio.to_thread(
        stripe.checkout.Session.list, customer=customer, status="open", limit=100, api_key=legacy_key,
    )
    # Preserve an in-flight Checkout instead of opening a second payable session.
    if sessions.get("has_more") or any(s.get("mode") == "subscription" for s in sessions.data):
        return None
    if ui_mode == "elements":
        stripe_accounts.atlas_publishable_key(stripe_accounts.ATLAS)
    destination = await new_stripe_customer(identity, user_id, stripe_accounts.ATLAS)
    updated = await execute_query(client().table("billing_accounts").update({
        "stripe_customer_id": destination.id, "stripe_subscription_id": None, "stripe_account": stripe_accounts.ATLAS,
    }).eq("user_id", user_id).eq("livemode", True).eq("stripe_account", stripe_accounts.LEGACY)
      .eq("stripe_customer_id", customer).eq("subscription_status", row["subscription_status"])
      .eq("sync_version", row["sync_version"]))
    if not updated.data:
        raise HTTPException(409, "Your billing state changed. Please try opening checkout again.")
    return destination.id


async def checkout(identity, plan_key, ui_mode="hosted", gclid=None, *, meta_attribution=None):
    meta_attribution = meta_attribution or {}
    user_id = account_id(identity)
    await require_enabled()
    if not (await capacity())["checkout_available"]:
        raise HTTPException(503, "New subscriptions are temporarily at capacity. Please try again later. Existing subscriptions can still be managed or canceled in Billing.")
    if plan_key not in PAID_PLANS:
        raise HTTPException(400, "Choose a monthly plan.")
    acquired = await rpc("billing_checkout_lock", p_user_id=user_id, p_live=live_mode(), p_acquire=True)
    if not acquired:
        raise HTTPException(409, "Your checkout is already opening. Please try again in a moment.")
    try:
        row = await wallet(user_id)
        if row.get("external_tester") and not row.get("external_tester_expires_at"):
            raise HTTPException(409, "Builder is already included with your tester access.")
        if apple_active(row):
            raise HTTPException(409, "Manage your Apple subscription in App Store subscription settings.")
        customer = row.get("stripe_customer_id")
        account = row.get("stripe_account", stripe_accounts.LEGACY) if customer else stripe_accounts.checkout_account()
        if ui_mode == "elements":
            stripe_accounts.atlas_publishable_key(account)
        if not customer:
            created = await new_stripe_customer(identity, user_id, account)
            customer = created.id
            changes = {"stripe_customer_id": customer}
            if account == stripe_accounts.ATLAS:
                changes["stripe_account"] = account
            await execute_query(client().table("billing_accounts").update(changes)
                .eq("user_id", user_id).eq("livemode", live_mode()))
        subscriptions = await asyncio.to_thread(stripe.Subscription.list, customer=customer, status="all", limit=100, api_key=stripe_key(account))
        active = [s for s in subscriptions.data if s.status not in ("canceled", "incomplete_expired")]
        if active:
            sub = active[0]
            await sync_subscription(sub.id, account=account)
            metadata = sub.get("metadata") or {}
            items = sub.get("items", {}).get("data", [])
            if (len(active) == 1 and sub.status == "active"
                    and sub.get("livemode") is live_mode() and sub.get("customer") == customer
                    and metadata.get("integration") == BILLING_TAG
                    and metadata.get("brickbuilder_user_id") == user_id
                    and len(items) == 1 and items[0].get("quantity") == 1
                    and items[0].get("price", {}).get("lookup_key") in
                        (lookup_key(plan_key), f"brickbuilder_{plan_key}_monthly_v3")
                    and (items[0].get("current_period_end") or sub.get("current_period_end") or 0) > time.time()
                    and not sub.get("schedule")):
                # Resume the same subscription without replacing its price, billing
                # anniversary, invoice, or remaining credit allowance.
                if sub.get("cancel_at_period_end"):
                    await asyncio.to_thread(stripe.Subscription.modify, sub.id,
                        cancel_at_period_end=False, proration_behavior="none", api_key=stripe_key(account))
                    await sync_subscription(sub.id, account=account)
                return {"url": site_url() + "/billing"}
            if ui_mode == "elements":
                raise HTTPException(409, "You already have a subscription. Manage your existing plan in Billing.")
            return await portal(identity, plan_key=plan_key)
        if account == stripe_accounts.LEGACY:
            atlas_customer = await move_returning_customer(identity, user_id, row, subscriptions, ui_mode)
            if atlas_customer:
                customer = atlas_customer
                account = stripe_accounts.ATLAS
        # Reuse the existing open checkout. Multiple tabs/plans cannot create
        # multiple payable sessions for the same account.
        version = {"stripe_version": "2026-09-30.endive"} if ui_mode == "elements" else {}
        opened = await asyncio.to_thread(stripe.checkout.Session.list, customer=customer, status="open", limit=100, **version, api_key=stripe_key(account))
        for old in opened.data:
            if old.get("mode") == "subscription" and old.get("metadata", {}).get("integration") == BILLING_TAG:
                if (old["metadata"].get("plan_key") == plan_key and old.get("ui_mode", "hosted") == ui_mode
                        and old["metadata"].get("gclid") == gclid
                        and old["metadata"].get(meta_subscription.FBC) == meta_attribution.get(meta_subscription.FBC)):
                    return checkout_response(old, ui_mode, account)
                await asyncio.to_thread(stripe.checkout.Session.expire, old.id, api_key=stripe_key(account))
        price = await price_for(plan_key, account)
        metadata = {"brickbuilder_user_id": user_id, "integration": BILLING_TAG, "plan_key": plan_key}
        if gclid:
            metadata["gclid"] = gclid
        metadata.update(meta_attribution)
        redirects = ({"return_url": site_url()+"/billing?checkout=success&session_id={CHECKOUT_SESSION_ID}"}
            if ui_mode == "elements" else {
                "success_url": site_url()+"/billing?checkout=success&session_id={CHECKOUT_SESSION_ID}",
                "cancel_url": site_url()+"/pricing?checkout=canceled"})
        session = await asyncio.to_thread(stripe.checkout.Session.create,
            customer=customer, client_reference_id=user_id, mode="subscription", ui_mode=ui_mode,
            **({"allowed_payment_method_types": ["card"]} if ui_mode == "elements" else {"payment_method_types": ["card"]}),
            **version,
            line_items=[{"price": price.id, "quantity": 1}], metadata=metadata,
            subscription_data={"metadata": metadata},
            **redirects, expires_at=int(time.time())+1800,
            api_key=stripe_key(account))
        return checkout_response(session, ui_mode, account)
    finally:
        await rpc("billing_checkout_lock", p_user_id=user_id, p_live=live_mode(), p_acquire=False)


def object_id(value):
    return value.get("id") if isinstance(value, dict) else value


def invoice_subscription(invoice):
    return object_id(invoice.get("subscription") or
        (invoice.get("parent") or {}).get("subscription_details", {}).get("subscription"))


async def failed_payment(identity):
    """Only expose display details of the caller's outstanding subscription invoice."""
    row = await wallet(account_id(identity))
    customer = row.get("stripe_customer_id")
    subscription = row.get("stripe_subscription_id")
    if not customer or not subscription or row["subscription_status"] not in ("past_due", "unpaid"):
        return None
    account = row.get("stripe_account", stripe_accounts.LEGACY)
    sub = await asyncio.to_thread(stripe.Subscription.retrieve, subscription, api_key=stripe_key(account))
    if sub["customer"] != customer or sub.get("livemode") is not live_mode() or not sub.get("latest_invoice"):
        return None
    invoice = await asyncio.to_thread(stripe.Invoice.retrieve, object_id(sub["latest_invoice"]),
        expand=["payments.data.payment.payment_intent"], api_key=stripe_key(account))
    if (invoice.get("customer") != customer or invoice_subscription(invoice) != subscription
            or invoice.get("livemode") is not live_mode() or invoice.get("status") != "open"
            or not invoice.get("attempted") or invoice.get("currency") != "usd"):
        return None
    for payment in (invoice.get("payments") or {}).get("data", []):
        if payment.get("is_default") and payment.get("status") == "open":
            intent = (payment.get("payment") or {}).get("payment_intent")
            if isinstance(intent, dict):
                error = intent.get("last_payment_error") or {}
                return {"amount_due_cents": invoice["amount_remaining"], "card_declined": error.get("code") == "card_declined"}
    return {"amount_due_cents": invoice["amount_remaining"], "card_declined": False}


def invoice_price(line):
    return object_id(line.get("price") or (line.get("pricing") or {}).get("price_details", {}).get("price"))


async def finish_atlas_renewal(user_id, subscription, source, plan, price, start, end, invoice, version):
    schedule = object_id(subscription.get("schedule"))
    if (not isinstance(schedule, str) or not schedule.startswith("sub_sched_")
            or not isinstance(source, str) or not source.startswith("sub_") or subscription.status != "active"
            or invoice.get("amount_paid") != plan["monthly_cents"] or invoice.get("currency") != "usd"
            or not start or not end):
        return
    paid_period = any(
        invoice_price(line) == price.id
        and line.get("period", {}).get("start") == start
        and line.get("period", {}).get("end") == end
        and line.get("amount") == plan["monthly_cents"]
        for line in invoice.get("lines", {}).get("data", [])
    )
    if not paid_period:
        return
    # The original Stripe account must have ended service at the same boundary.
    # A later delivery can retry after the legacy cancellation has landed.
    legacy = await asyncio.to_thread(stripe.Subscription.retrieve, source, expand=["latest_invoice"],
                                     api_key=stripe_key(stripe_accounts.LEGACY))
    if (legacy.get("livemode") is not True or legacy.get("customer") != subscription.customer
            or (legacy.get("metadata") or {}).get("brickbuilder_user_id") != user_id):
        raise ValueError("Atlas renewal source belongs to a different account")
    previous_invoice = legacy.get("latest_invoice") or {}
    if (legacy.status != "canceled" or legacy.get("ended_at") != start
            or not isinstance(previous_invoice, dict) or previous_invoice.get("status") != "paid"
            or invoice_subscription(previous_invoice) != source
            or not previous_invoice.get("period_end") or previous_invoice["period_end"] > start):
        raise ValueError("Atlas renewal is waiting for the verified legacy cancellation")
    completed = await rpc(
        "billing_finish_atlas_renewal", p_user_id=user_id, p_customer=subscription.customer,
        p_legacy_subscription=source, p_atlas_schedule=schedule, p_atlas_subscription=subscription.id, p_version=version,
        p_plan=plan["key"], p_start=datetime.fromtimestamp(start, timezone.utc).isoformat(),
        p_end=datetime.fromtimestamp(end, timezone.utc).isoformat(),
        p_invoice=invoice.id, p_allowance=plan["credits"], p_cancel=bool(subscription.get("cancel_at_period_end")),
    )
    if completed is not True:
        raise ValueError("Atlas renewal is waiting for the registered BrickBuilder handoff")


async def sync_subscription(subscription_id, *, account=None):
    account = account or stripe_accounts.webhook_account.get()
    version = int(time.time() * 1000)
    sub = await asyncio.to_thread(stripe.Subscription.retrieve, subscription_id,
        expand=["latest_invoice"], api_key=stripe_key(account))
    metadata = sub.get("metadata") or {}
    if metadata.get("integration") != BILLING_TAG:
        return
    user_id = str(UUID(metadata["brickbuilder_user_id"]))
    row = await wallet(user_id)
    current_account = row.get("stripe_account", stripe_accounts.LEGACY)
    source = metadata.get(ATLAS_RENEWAL_SOURCE)
    adopting = (current_account == stripe_accounts.LEGACY and account == stripe_accounts.ATLAS
                and live_mode() and source and source == row.get("stripe_subscription_id"))
    if current_account != account and not adopting:
        return  # A previous account must never overwrite the current subscription.
    if sub.get("livemode") is not live_mode() or sub["customer"] != row.get("stripe_customer_id"):
        raise ValueError("Subscription identity or mode mismatch")
    if (account == stripe_accounts.LEGACY and live_mode() and sub.status == "canceled"
            and sub.id == row.get("stripe_subscription_id")
            and (sub.get("cancellation_details") or {}).get("comment") == ATLAS_PREPAID_CUTOVER):
        pending = await execute_query(client().table("stripe_atlas_prepaid_cutovers").select("atlas_subscription")
            .eq("legacy_subscription", sub.id).eq("user_id", user_id).eq("stripe_customer", sub.customer)
            .limit(1))
        if pending.data and pending.data[0]["atlas_subscription"]:
            return  # The customer has already paid for this period on the legacy account.
    if row.get("stripe_subscription_id") not in (None, sub.id) and sub.status in ("canceled", "incomplete_expired"):
        return  # An old subscription's delayed deletion must not end its replacement.
    items = sub["items"]["data"]
    if len(items) != 1 or items[0].get("quantity") != 1:
        raise ValueError("Unexpected subscription items")
    item = items[0]
    price = item["price"]
    plan = next((p for k, p in SUBSCRIPTION_PLANS.items() if price.get("lookup_key") == lookup_key(k)), None)
    expected_cents = plan["monthly_cents"] if plan else None
    # Retired v3 prices still reconcile and renew existing subscriptions.
    if plan is None:
        plan = next((p for k, p in PAID_PLANS.items()
                     if price.get("lookup_key") == f"brickbuilder_{k}_monthly_v3"), None)
        expected_cents = {"builder": 900, "creator": 1900}.get(plan["key"]) if plan else None
    recurring = price.get("recurring") or {}
    if (not plan or price.get("unit_amount") != expected_cents or price.get("currency") != "usd"
            or recurring.get("interval") != "month" or recurring.get("interval_count") != 1):
        raise ValueError("Unexpected subscription price")
    start = item.get("current_period_start") or sub.get("current_period_start")
    end = item.get("current_period_end") or sub.get("current_period_end")
    invoice = sub.get("latest_invoice")
    if isinstance(invoice, str):
        invoice = await asyncio.to_thread(stripe.Invoice.retrieve, invoice, api_key=stripe_key(account))
    paid = (isinstance(invoice, dict) and invoice.get("status") == "paid"
            and invoice.get("livemode") is live_mode() and invoice_subscription(invoice) == sub.id
            and any(invoice_price(line) == price.id for line in invoice.get("lines", {}).get("data", [])))
    if adopting:
        if paid and sub.get("schedule"):
            await finish_atlas_renewal(user_id, sub, source, plan, price, start, end, invoice, version)
        return  # Renewals moved between accounts are kept out of acquisition reporting.
    status = sub.status
    if account == stripe_accounts.ATLAS and source and sub.id == row.get("stripe_subscription_id"):
        if status == "trialing":
            status = "active"  # Stripe uses the trial period to carry over time already paid on legacy.
            paid = False
        elif paid and invoice.get("billing_reason") == "subscription_create" and invoice.get("amount_due") == 0:
            paid = False  # A late event for the initial zero-dollar invoice never resets credits.
    await rpc("billing_sync_subscription", p_user_id=user_id, p_live=live_mode(), p_customer=sub["customer"],
        p_subscription=sub.id, p_status=status, p_cancel=bool(sub.get("cancel_at_period_end")),
        p_version=version, p_plan=plan["key"], p_start=datetime.fromtimestamp(start, timezone.utc).isoformat(),
        p_end=datetime.fromtimestamp(end, timezone.utc).isoformat(), p_invoice=invoice.id if paid else None,
        p_allowance=plan["credits"] if paid else None)
    if paid and sub.status == "active" and not (account == stripe_accounts.ATLAS and source):
        return {"invoice": invoice, "plan": plan, "subscription_metadata": metadata}
    return None


async def sync_checkout(identity, session_id=None):
    user_id = account_id(identity)
    if session_id:
        account_name, session = await stripe_accounts.retrieve_session(session_id)
        if (session.get("client_reference_id") != user_id or session.get("metadata", {}).get("integration") not in (BILLING_TAG, "brickbuilder_credit_pack_v1")
                or session.get("livemode") is not live_mode()):
            raise HTTPException(403, "This checkout belongs to another account.")
        total = {"checkout_total": session.get("amount_total"), "checkout_currency": session.get("currency")}
        if (session.get("metadata") or {}).get("integration") == "brickbuilder_credit_pack_v1":
            from . import credit_packs
            paid = bool(session.get('payment_intent')) and await credit_packs.reconcile(object_id(session['payment_intent']), user_id, account=account_name)
            pack = credit_packs.PURCHASE_PACKS.get(session["metadata"].get("pack_key"))
            return {**await account(identity), "purchase_confirmed": paid, **total,
                    "checkout_credits": pack["credits"] if pack else None}
        subscription_id = object_id(session.get("subscription"))
        receipt = await sync_subscription(subscription_id, account=account_name) if subscription_id else None
        if session.get("mode") == "subscription":
            confirmed = bool(receipt and session.get("status") == "complete"
                             and session.get("payment_status") in ("paid", "no_payment_required"))
            result = {**await account(identity), "subscription_checkout_confirmed": confirmed, **total}
            if confirmed and session.get("payment_status") == "paid":
                invoice = receipt["invoice"]
                if (invoice.id == object_id(session.get("invoice"))
                        and invoice.get("billing_reason") == "subscription_create"
                        and (invoice.get("amount_paid") or 0) > 0):
                    result["subscription_transaction_id"] = invoice.id
            return result
    else:
        row = await wallet(user_id)
        if not row.get("external_tester") and row.get("stripe_subscription_id"):
            await sync_subscription(row["stripe_subscription_id"], account=row.get("stripe_account", stripe_accounts.LEGACY))
    return await account(identity)


async def handle_billing_event(event):
    """Return True for billing events; physical orders retain their existing handler."""
    from . import credit_packs
    if await credit_packs.event(event):
        return True
    obj = event.data.object
    related = (event.type.startswith(("customer.subscription.", "invoice.")) or
        (event.type in ("checkout.session.completed", "checkout.session.async_payment_succeeded") and obj.get("mode") == "subscription"))
    if not related:
        return False
    if event.get("livemode") is not live_mode():
        raise ValueError("Stripe webhook mode mismatch")
    if event.type.startswith("customer.subscription."):
        await sync_subscription(obj.id)
        return True
    if event.type.startswith("invoice."):
        subscription_id = invoice_subscription(obj)
        if subscription_id:
            receipt = await sync_subscription(subscription_id)
            if isinstance(receipt, dict) and event.type == "invoice.paid" and receipt["invoice"]["id"] == obj.id:
                from .purchase_email import send_plan_confirmation
                await send_plan_confirmation(receipt)
                if live_mode():
                    await meta_subscription.send(receipt, api_key=stripe_key(),
                        delivery=lambda: client().table("meta_subscription_delivery"))
        return True
    if event.type in ("checkout.session.completed", "checkout.session.async_payment_succeeded") and obj.get("mode") == "subscription":
        subscription_id = object_id(obj.get("subscription"))
        if subscription_id:
            # The paid invoice sends the confirmation. Checkout can finish
            # concurrently and only needs to synchronize the subscription.
            await sync_subscription(subscription_id)
        return True
    return False


async def redeem_promo(identity, code):
    user_id = account_id(identity)
    result = await rpc("redeem_promocode", p_user_id=user_id,
                       p_live=live_mode(), p_code=code.strip().lower())
    if result == "verification_required":
        raise HTTPException(403, "Verify your email before redeeming a promo code.")
    if result == "trial_expired":
        raise HTTPException(400, "Your Builder trial has ended. Explore plans to keep building.")
    if result != "builder":
        raise HTTPException(400, "That promo code is not valid.")
    return {"type": result, "account": await account(identity)}
