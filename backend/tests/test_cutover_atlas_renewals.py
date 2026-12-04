from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
import stripe

from scripts import cutover_atlas_renewals as cutover


@pytest.fixture
def row():
    return {"legacy_subscription": "sub_old", "atlas_subscription": "sub_new", "user_id": "user",
            "stripe_customer": "cus_same", "legacy_invoice": "in_old", "legacy_payment_method": "pm_old",
            "atlas_payment_method": "pm_atlas", "plan_key": "builder",
            "renewal_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()}


def test_cutover_only_releases_atlas_after_legacy_is_canceled_and_wallet_bound(monkeypatch, row):
    operations = Mock()
    source = object()
    atlas = stripe.StripeObject.construct_from({"id": "sub_new", "cancel_at": 123}, None)
    released = stripe.StripeObject.construct_from({"id": "sub_new", "cancel_at": None}, None)
    operations.get_source.return_value = source
    operations.verified_cancellation.side_effect = [False, True]
    operations.verify_wallet.return_value = True
    operations.guarded_atlas_subscription.return_value = atlas
    operations.release.return_value = released
    operations.database.rpc.return_value.execute.return_value.data = True
    for method in ("get_source", "verified_cancellation", "verified_source", "verify_wallet", "read_wallet",
                   "guarded_atlas_subscription", "verify_atlas"):
        monkeypatch.setattr(cutover, method, getattr(operations, method))
    monkeypatch.setattr(stripe.Subscription, "cancel", operations.cancel)
    monkeypatch.setattr(stripe.Subscription, "modify", operations.release)

    cutover.cutover(operations.database, row, "price", {}, "legacy", "atlas")
    calls = [str(call) for call in operations.mock_calls]
    cancel = next(i for i, call in enumerate(calls) if call.startswith("call.cancel("))
    bind = next(i for i, call in enumerate(calls) if "billing_bind_atlas_prepaid_cutover" in call)
    release = next(i for i, call in enumerate(calls) if call.startswith("call.release("))
    assert cancel < bind < release
    assert operations.cancel.call_args.kwargs["invoice_now"] is False
    assert operations.cancel.call_args.kwargs["prorate"] is False


def test_failed_wallet_bind_leaves_atlas_cancellation_guard_in_place(monkeypatch, row):
    database = Mock()
    database.rpc.return_value.execute.side_effect = [Mock(data=True), Mock(data=False), Mock(data=True)]
    monkeypatch.setattr(cutover, "get_source", Mock())
    monkeypatch.setattr(cutover, "verified_cancellation", Mock(return_value=True))
    monkeypatch.setattr(cutover, "guarded_atlas_subscription", Mock())
    monkeypatch.setattr(cutover, "verify_atlas", Mock())
    release = Mock()
    monkeypatch.setattr(stripe.Subscription, "modify", release)
    with pytest.raises(ValueError, match="did not accept"):
        cutover.cutover(database, row, "price", {}, "legacy", "atlas")
    release.assert_not_called()
