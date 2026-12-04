"""Move verified legacy subscriptions without charging for their remaining prepaid time."""
import argparse
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import stripe
from dotenv import load_dotenv
from supabase import create_client

from scripts.preflight_atlas_renewals import INTEGRATION, PLAN_PRICES, audit, candidate, load_mapping, verify_wallet

CUTOVER_TABLE = "stripe_atlas_prepaid_cutovers"
CANCEL_COMMENT = "BrickBuilder Atlas prepaid cutover"
SOURCE_KEY = "brickbuilder_atlas_renewal_source"
MINIMUM_PREPAID_SECONDS = 1800


def read_wallet(database, user_id):
    return database.table("billing_accounts").select("*").eq("user_id", user_id).eq(
        "livemode", True).single().execute().data


def get_source(row, legacy_key):
    return stripe.Subscription.retrieve(row["legacy_subscription"], expand=["latest_invoice"], api_key=legacy_key)


def verified_source(source, row, mapping, legacy_key):
    renewal = datetime.fromisoformat(row["renewal_at"])
    match, _ = candidate(source, mapping, time.time() + MINIMUM_PREPAID_SECONDS)
    if (not match or match["renewal_at"] != renewal or match["user_id"] != row["user_id"]
            or match["customer"] != row["stripe_customer"] or match["plan"] != row["plan_key"]
            or source.default_payment_method != row["legacy_payment_method"]
            or match["atlas_payment_method"] != row["atlas_payment_method"]
            or source.latest_invoice.id != row["legacy_invoice"] or source.get("pause_collection")):
        raise ValueError("Legacy plan, billing date, payment, or customer changed.")
    for status in ("open", "draft"):
        if stripe.Invoice.list(subscription=source.id, status=status, limit=1, api_key=legacy_key).data:
            raise ValueError("Legacy subscription has a collectible invoice.")
    return match


def verified_cancellation(source, row):
    return (source.get("status") == "canceled"
            and (source.get("cancellation_details") or {}).get("comment") == CANCEL_COMMENT
            and source.get("ended_at", 0) < datetime.fromisoformat(row["renewal_at"]).timestamp()
            and source.get("livemode") is True and source.get("customer") == row["stripe_customer"]
            and source.latest_invoice.get("id") == row["legacy_invoice"]
            and source.latest_invoice.get("status") == "paid")


def guarded_atlas_subscription(row, price, atlas_key):
    legacy = row["legacy_subscription"]
    customer = row["stripe_customer"]
    if row["atlas_subscription"]:
        return stripe.Subscription.retrieve(row["atlas_subscription"], expand=["latest_invoice"], api_key=atlas_key)
    subscriptions = list(stripe.Subscription.list(customer=customer, status="all", limit=100,
                                                 api_key=atlas_key).auto_paging_iter())
    live = [sub for sub in subscriptions if sub.status not in ("canceled", "incomplete_expired")]
    if live:
        if len(live) == 1 and (live[0].get("metadata") or {}).get(SOURCE_KEY) == legacy:
            return stripe.Subscription.retrieve(live[0].id, expand=["latest_invoice"], api_key=atlas_key)
        raise ValueError("Customer already has a different Atlas subscription.")
    if stripe.checkout.Session.list(customer=customer, status="open", limit=1, api_key=atlas_key).data:
        raise ValueError("Customer has an open Atlas checkout.")
    atlas_customer = stripe.Customer.retrieve(customer, api_key=atlas_key)
    if atlas_customer.get("balance", 0) or atlas_customer.get("discount"):
        raise ValueError("Atlas customer has a balance or discount that can change the first renewal.")
    card = stripe.PaymentMethod.retrieve(row["atlas_payment_method"], api_key=atlas_key)
    if card.customer != customer or card.type != "card" or card.livemode is not True:
        raise ValueError("Atlas card no longer matches the customer.")
    renewal = int(datetime.fromisoformat(row["renewal_at"]).timestamp())
    # Stripe cancels an unreleased replacement at the trial boundary without generating a renewal charge.
    return stripe.Subscription.create(
        customer=customer, items=[{"price": price.id}], trial_end=renewal, cancel_at=renewal,
        default_payment_method=card.id, collection_method="charge_automatically", proration_behavior="none",
        automatic_tax={"enabled": False},
        payment_settings={"payment_method_types": ["card"], "save_default_payment_method": "on_subscription"},
        metadata={"integration": INTEGRATION, "brickbuilder_user_id": row["user_id"],
                  "plan_key": row["plan_key"], SOURCE_KEY: legacy},
        expand=["latest_invoice"], idempotency_key=f"bb-atlas-prepaid:{legacy}:{renewal}", api_key=atlas_key,
    )


def verify_atlas(sub, row, price, *, require_guard):
    renewal = int(datetime.fromisoformat(row["renewal_at"]).timestamp())
    items = sub["items"].data
    invoice = sub.latest_invoice
    if (sub.livemode is not True or sub.customer != row["stripe_customer"] or sub.status != "trialing"
            or sub.trial_end != renewal or sub.billing_cycle_anchor != renewal
            or sub.metadata.get(SOURCE_KEY) != row["legacy_subscription"]
            or sub.metadata.get("brickbuilder_user_id") != row["user_id"]
            or sub.metadata.get("integration") != INTEGRATION
            or len(items) != 1 or items[0].quantity != 1 or items[0].price.id != price.id
            or sub.default_payment_method != row["atlas_payment_method"]
            or invoice.status != "paid" or invoice.amount_due != 0 or invoice.amount_paid != 0
            or (require_guard and (sub.get("cancel_at") != renewal or sub.get("cancel_at_period_end")))):
        raise ValueError("Atlas subscription did not preserve the exact prepaid terms.")


def register(database, record, legacy_key):
    legacy = record["legacy_subscription"]
    source = stripe.Subscription.retrieve(legacy, expand=["latest_invoice"], api_key=legacy_key)
    row = {"legacy_subscription": legacy, "user_id": record["user_id"], "stripe_customer": record["customer"],
           "renewal_at": record["renewal_at"].isoformat(), "plan_key": record["plan"],
           "legacy_invoice": source.latest_invoice.id, "legacy_payment_method": source.default_payment_method,
           "atlas_payment_method": record["atlas_payment_method"]}
    database.table(CUTOVER_TABLE).upsert(row, on_conflict="legacy_subscription", ignore_duplicates=True).execute()
    return row


def cutover(database, row, price, mapping, legacy_key, atlas_key):
    legacy = row["legacy_subscription"]
    lock = {"p_user_id": row["user_id"], "p_live": True}
    if not database.rpc("billing_checkout_lock", {**lock, "p_acquire": True}).execute().data:
        raise ValueError("BrickBuilder checkout is currently open.")
    try:
        source = get_source(row, legacy_key)
        canceled = verified_cancellation(source, row)
        if not canceled:
            record = verified_source(source, row, mapping, legacy_key)
            if not verify_wallet(read_wallet(database, row["user_id"]), record):
                raise ValueError("BrickBuilder wallet changed during migration.")
        atlas = guarded_atlas_subscription(row, price, atlas_key)
        verify_atlas(atlas, row, price, require_guard=not canceled)
        if not row["atlas_subscription"]:
            database.table(CUTOVER_TABLE).update({"atlas_subscription": atlas.id}).eq(
                "legacy_subscription", legacy).is_("atlas_subscription", "null").execute()
        if not canceled:
            verified_source(get_source(row, legacy_key), row, mapping, legacy_key)
            stripe.Subscription.cancel(legacy, prorate=False, invoice_now=False,
                cancellation_details={"comment": CANCEL_COMMENT}, api_key=legacy_key)
            source = get_source(row, legacy_key)
            if not verified_cancellation(source, row):
                raise ValueError("Stripe did not confirm the exact legacy cancellation.")
        args = {"p_legacy_subscription": legacy, "p_atlas_subscription": atlas.id}
        if database.rpc("billing_bind_atlas_prepaid_cutover", args).execute().data is not True:
            raise ValueError("BrickBuilder did not accept the replacement subscription.")
        if atlas.get("cancel_at") and not atlas.get("cancel_at_period_end"):
            atlas = stripe.Subscription.modify(atlas.id, cancel_at="", proration_behavior="none",
                expand=["latest_invoice"], idempotency_key=f"bb-atlas-prepaid-release:{legacy}", api_key=atlas_key)
            verify_atlas(atlas, row, price, require_guard=False)
            if atlas.get("cancel_at") and not atlas.get("cancel_at_period_end"):
                raise ValueError("The Atlas renewal was not enabled.")
        database.table(CUTOVER_TABLE).update({"completed_at": datetime.now(timezone.utc).isoformat()}).eq(
            "legacy_subscription", legacy).eq("atlas_subscription", atlas.id).execute()
    finally:
        database.rpc("billing_checkout_lock", {**lock, "p_acquire": False}).execute()


def atlas_prices(atlas_key):
    prices = {}
    for plan, cents in PLAN_PRICES.items():
        found = stripe.Price.list(active=True, lookup_keys=[f"brickbuilder_{plan}_monthly_v4"],
                                  limit=2, api_key=atlas_key).data
        if len(found) != 1:
            raise ValueError("Missing a unique Atlas price.")
        price = found[0]
        if (price.unit_amount != cents or price.currency != "usd" or price.livemode is not True
                or price.recurring.interval != "month" or price.recurring.interval_count != 1):
            raise ValueError("Atlas renewal price differs from legacy plan.")
        prices[plan] = price
    return prices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping_csv", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--legacy-account", required=True)
    parser.add_argument("--atlas-account", required=True)
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.limit <= 0:
        parser.error("--limit must be positive")
    if args.env_file:
        load_dotenv(args.env_file, override=True)
    stripe.max_network_retries = 1
    legacy_key = os.environ["STRIPE_SECRET_KEY_LIVE"]
    atlas_key = os.environ["STRIPE_ATLAS_SECRET_KEY_LIVE"]
    if not all(key.startswith(("sk_live_", "rk_live_")) for key in (legacy_key, atlas_key)):
        raise ValueError("Cutover requires the two verified live Stripe accounts.")
    database = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    mapping = load_mapping(args.mapping_csv)
    statuses, ready = audit(legacy_key, atlas_key, database, mapping, legacy_account=args.legacy_account,
                            atlas_account=args.atlas_account)
    prices = atlas_prices(atlas_key)
    pending = database.table(CUTOVER_TABLE).select("*").is_("completed_at", "null").order("renewal_at").execute().data
    existing = {row["legacy_subscription"] for row in pending}
    ready = [record for record in ready if record["legacy_subscription"] not in existing]
    print(f"Verified ready: {len(ready)}. In progress: {len(pending)}.", flush=True)
    for reason, count in sorted(statuses.items()):
        print(f"{count}: {reason}", flush=True)
    if not args.apply:
        return
    progress = Counter()
    selected = (pending + ready)[:args.limit]
    for record in selected:
        try:
            if "atlas_subscription" not in record:
                register(database, record, legacy_key)
            row = database.table(CUTOVER_TABLE).select("*").eq(
                "legacy_subscription", record["legacy_subscription"]).single().execute().data
            cutover(database, row, prices[row["plan_key"]], mapping, legacy_key, atlas_key)
            progress["moved"] += 1
            print(f"Moved {progress['moved']} of {len(selected)}.", flush=True)
        except Exception as error:
            # Stripe errors can contain customer data. Report only the safe error classification.
            print(f"Stopped after {progress['moved']} of {len(selected)}: {type(error).__name__}"
                  f" ({error if type(error) is ValueError else getattr(error, 'code', None)}).", flush=True)
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
