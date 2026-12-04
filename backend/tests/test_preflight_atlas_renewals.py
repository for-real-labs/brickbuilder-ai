from datetime import datetime, timezone

import pytest

from scripts.preflight_atlas_renewals import candidate, load_mapping, verify_wallet


@pytest.fixture
def subscription():
    return {
        "id": "sub_old", "customer": "cus_stable", "livemode": True, "status": "active",
        "collection_method": "charge_automatically", "default_payment_method": "pm_old",
        "metadata": {"integration": "brickbuilder_credits_v3",
                     "brickbuilder_user_id": "00000000-0000-4000-8000-000000000001"},
        "items": {"data": [{"quantity": 1, "current_period_end": 1200, "price": {
            "lookup_key": "brickbuilder_builder_monthly_v4", "unit_amount": 299, "currency": "usd",
            "recurring": {"interval": "month", "interval_count": 1},
        }}]},
        "latest_invoice": {"status": "paid", "currency": "usd", "amount_paid": 299,
                           "parent": {"subscription_details": {"subscription": "sub_old"}}},
    }


@pytest.fixture
def mapping():
    return {"pm_old": ("cus_stable", "pm_atlas")}


def test_accepts_only_the_mapped_card_on_the_same_customer(subscription, mapping):
    row, error = candidate(subscription, mapping, 100)
    assert error is None
    assert row["atlas_payment_method"] == "pm_atlas"
    assert row["renewal_at"] == datetime.fromtimestamp(1200, timezone.utc)
    assert candidate(subscription, {"pm_old": ("cus_other", "pm_atlas")}, 100)[0] is None
    assert candidate(subscription, {}, 100)[0] is None


@pytest.mark.parametrize("change", [
    {"cancel_at_period_end": True},
    {"schedule": "sub_sched"},
    {"collection_method": "send_invoice"},
    {"latest_invoice": {"status": "open"}},
    {"automatic_tax": {"enabled": True}},
])
def test_excludes_renewals_that_need_separate_handling(change, subscription, mapping):
    assert candidate({**subscription, **change}, mapping, 100)[0] is None


def test_wallet_must_match_original_subscription_and_renewal(subscription, mapping):
    record, _ = candidate(subscription, mapping, 100)
    wallet = {"stripe_account": "legacy", "stripe_customer_id": "cus_stable", "stripe_subscription_id": "sub_old",
              "subscription_status": "active", "plan_key": "builder", "period_end": record["renewal_at"].isoformat()}
    assert verify_wallet(wallet, record)
    assert not verify_wallet({**wallet, "stripe_account": "atlas"}, record)
    assert not verify_wallet({**wallet, "cancel_at_period_end": True}, record)
    assert not verify_wallet({**wallet, "period_end": "2026-12-04T00:00:00Z"}, record)


def test_official_csv_rejects_duplicate_and_cross_customer_mappings(tmp_path):
    p = tmp_path / "mapping.csv"
    header = "customer_id_old,source_id_old,customer_id_new,source_id_new\n"
    matching = "cus_stable,pm_old,cus_stable,pm_atlas\n"
    p.write_text(header + matching)
    assert load_mapping(p) == {"pm_old": ("cus_stable", "pm_atlas")}
    p.write_text(header + matching + matching)
    with pytest.raises(ValueError, match="duplicate"):
        load_mapping(p)
    p.write_text(header + "cus_old,pm_old,cus_other,pm_atlas\n")
    with pytest.raises(ValueError, match="unexpected"):
        load_mapping(p)


def test_proration_requires_verification_of_the_next_invoice(subscription, mapping):
    subscription["latest_invoice"].update(amount_paid=141, billing_reason="subscription_update")
    record, reason = candidate(subscription, mapping, 100)
    assert reason is None
    assert record["needs_preview"]
    subscription["latest_invoice"]["billing_reason"] = "subscription_cycle"
    assert candidate(subscription, mapping, 100)[0] is None
