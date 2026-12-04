"""Check Stripe's card-copy mapping and current BrickBuilder renewal state, read only."""
import argparse
import csv
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import stripe
from dotenv import load_dotenv
from supabase import create_client

INTEGRATION = "brickbuilder_credits_v3"
PLAN_PRICES = {"builder": 299, "creator": 1999}
MAPPING_FIELDS = {"customer_id_old", "source_id_old", "customer_id_new", "source_id_new"}


def load_mapping(path):
    pairs = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if set(reader.fieldnames or []) != MAPPING_FIELDS:
            raise ValueError("Expected Stripe's customer and payment-method mapping CSV.")
        destinations = set()
        for row in reader:
            source, destination = row["source_id_old"], row["source_id_new"]
            customer = row["customer_id_old"]
            if (not source or not source.startswith("pm_") or not destination or not destination.startswith("pm_")
                    or not customer or not customer.startswith("cus_") or customer != row["customer_id_new"]):
                raise ValueError("Mapping contains an unexpected customer or payment method.")
            if source in pairs or destination in destinations:
                raise ValueError("Mapping contains duplicate payment methods.")
            pairs[source] = (customer, destination)
            destinations.add(destination)
    if not pairs:
        raise ValueError("Mapping contains no payment methods.")
    return pairs


def invoice_subscription(invoice):
    raw = invoice.get("subscription") or (
        (invoice.get("parent") or {}).get("subscription_details") or {}
    ).get("subscription")
    return raw.get("id") if isinstance(raw, dict) else raw


def candidate(subscription, mapping, now):
    metadata = subscription.get("metadata") or {}
    if (subscription.get("status") != "active" or subscription.get("cancel_at_period_end")
            or subscription.get("cancel_at") or subscription.get("schedule")):
        return None, "subscription is already ending, inactive, or scheduled"
    if subscription.get("livemode") is not True or metadata.get("integration") != INTEGRATION:
        return None, "outside BrickBuilder live billing"
    parts = subscription["items"]["data"]
    if len(parts) != 1 or parts[0].get("quantity") != 1:
        return None, "nonstandard subscription items"
    item = parts[0]
    price = item["price"]
    plan = next((name for name in PLAN_PRICES if price.get("lookup_key") == f"brickbuilder_{name}_monthly_v4"), None)
    recurring = price.get("recurring") or {}
    if (plan is None or price.get("unit_amount") != PLAN_PRICES[plan] or price.get("currency") != "usd"
            or recurring.get("interval") != "month" or recurring.get("interval_count") != 1):
        return None, "nonstandard plan or price"
    if (subscription.get("collection_method") != "charge_automatically" or subscription.get("discounts")
            or item.get("discounts") or item.get("tax_rates") or subscription.get("default_tax_rates")
            or (subscription.get("automatic_tax") or {}).get("enabled")):
        return None, "nonstandard collection, discount, or tax"
    customer = subscription["customer"]
    payment_method = subscription.get("default_payment_method")
    match = mapping.get(payment_method)
    if not match or match[0] != customer:
        return None, "no verified mapping for the default card"
    end = item.get("current_period_end") or subscription.get("current_period_end")
    if not end or end <= now:
        return None, "next renewal is due or past"
    invoice = subscription.get("latest_invoice") or {}
    if (not isinstance(invoice, dict) or invoice.get("status") != "paid" or invoice.get("currency") != "usd"
            or invoice_subscription(invoice) != subscription["id"]
            or not (invoice.get("amount_paid") or 0) > 0):
        return None, "current invoice is unpaid or has a nonstandard amount"
    needs_preview = invoice.get("amount_paid") != PLAN_PRICES[plan]
    if needs_preview and invoice.get("billing_reason") != "subscription_update":
        return None, "current invoice is unpaid or has a nonstandard amount"
    try:
        owner = str(UUID(metadata.get("brickbuilder_user_id", "")))
    except (ValueError, TypeError, AttributeError):
        return None, "missing BrickBuilder subscription owner"
    return {"user_id": owner, "customer": customer, "legacy_subscription": subscription["id"],
            "atlas_payment_method": match[1], "plan": plan, "needs_preview": needs_preview,
            "renewal_at": datetime.fromtimestamp(end, timezone.utc)}, None


def verify_wallet(row, record):
    return (row is not None and row.get("stripe_account") == "legacy"
            and row.get("stripe_customer_id") == record["customer"]
            and row.get("stripe_subscription_id") == record["legacy_subscription"]
            and row.get("subscription_status") == "active" and row.get("plan_key") == record["plan"]
            and not row.get("cancel_at_period_end")
            and datetime.fromisoformat(row["period_end"]) == record["renewal_at"])


def audit(legacy_key, atlas_key, database, mapping, *, legacy_account, atlas_account):
    if legacy_account == atlas_account:
        raise ValueError("The legacy and Atlas accounts must be different.")
    if stripe.Account.retrieve(api_key=legacy_key).id != legacy_account:
        raise ValueError("Legacy Stripe key belongs to an unexpected account.")
    if stripe.Account.retrieve(api_key=atlas_key).id != atlas_account:
        raise ValueError("Atlas Stripe key belongs to an unexpected account.")
    now = datetime.now(timezone.utc).timestamp()
    statuses = Counter()
    eligible = []
    for subscription in stripe.Subscription.list(api_key=legacy_key, status="active", limit=100,
                                                  expand=["data.latest_invoice"]).auto_paging_iter():
        record, reason = candidate(subscription, mapping, now)
        if reason:
            statuses[reason] += 1
            continue
        if record["needs_preview"]:
            upcoming = stripe.Invoice.create_preview(subscription=record["legacy_subscription"], api_key=legacy_key)
            if (upcoming.currency != "usd" or upcoming.amount_due != PLAN_PRICES[record["plan"]]
                    or upcoming.subtotal != upcoming.amount_due or len(upcoming.lines.data) != 1):
                statuses["prorated change has a nonstandard next invoice"] += 1
                continue
        try:
            payment = stripe.PaymentMethod.retrieve(record["atlas_payment_method"], api_key=atlas_key)
        except stripe.InvalidRequestError as error:
            if error.code != "resource_missing":
                raise
            statuses["Atlas card is missing"] += 1
            continue
        if payment.type != "card" or payment.customer != record["customer"] or not payment.livemode:
            statuses["Atlas card is not attached to the expected customer"] += 1
            continue
        rows = (database.table("billing_accounts").select(
            "stripe_account,stripe_customer_id,stripe_subscription_id,subscription_status,plan_key,"
            "cancel_at_period_end,period_end"
        ).eq("user_id", record["user_id"]).eq("livemode", True).limit(1).execute()).data
        if not verify_wallet(rows[0] if rows else None, record):
            statuses["BrickBuilder wallet differs from Stripe"] += 1
            continue
        statuses["verified customer, card, plan and renewal"] += 1
        eligible.append(record)
    return statuses, sorted(eligible, key=lambda row: row["renewal_at"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping_csv", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--legacy-account", required=True)
    parser.add_argument("--atlas-account", required=True)
    args = parser.parse_args()
    if args.env_file:
        load_dotenv(args.env_file, override=True)
    database = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    results, eligible = audit(os.environ["STRIPE_SECRET_KEY_LIVE"], os.environ["STRIPE_ATLAS_SECRET_KEY_LIVE"],
                              database, load_mapping(args.mapping_csv),
                              legacy_account=args.legacy_account, atlas_account=args.atlas_account)
    for reason, count in sorted(results.items()):
        print(f"{count}: {reason}")
    if eligible:
        print(f"Earliest verified renewal UTC: {eligible[0]['renewal_at'].isoformat()}")


if __name__ == "__main__":
    main()
