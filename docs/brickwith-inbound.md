# Brickwith shipping notices

Railway accepts Resend's signed `email.received` events at `POST /webhooks/brickwith`.
Gmail must automatically forward the original message. A manual forward with a new
subject or a modified body cannot prove the supplier sent the notice.

## Activation

1. Apply the shipping notices migration after the existing shipping tracking migration.
2. In Resend, choose a dedicated receiving address. Verify that address in the Gmail
   inbox that receives supplier mail. Leave global forwarding off. Filter only
   `from:noreply@email.send.brickwith.com {subject:shipped subject:delivered}`.
3. Set Railway's `BRICKWITH_INBOUND_ADDRESS` to the Resend recipient,
   `BRICKWITH_MAILBOX` to the original supplier account email, and
   `BRICKWITH_HELD_SUPPLIER_IDS` to the comma-separated supplier IDs on hold.
   Preserve both original and replacement IDs for any unresolved address dispute.
   Set `BRICKWITH_WEBHOOK_SECRET` to the endpoint signing secret. The existing
   `RESEND_API_KEY` needs receiving and sending permission.
4. Deploy the backend. Before enabling the webhook and forwarding filter, stop
   overlapping scheduled shipment emails. Reconcile any already emailed stages
   from Gmail Sent. A previously sent stage can be recorded in shipping_notices
   with its exact order, supplier, stage and a provider_id prefixed with gmail/.
5. Confirm the first forwarded notice retains the original DKIM signature and
   is routed to the configured recipient. Verify the Orders badge and check
   the Resend delivery log. Replay the event to confirm no duplicate send.

## Recovery

The order update and pending notification commit together. The signed supplier
date orders observations. An email failure does not roll back the dashboard.
The receiver uses the stored buyer, kit IDs and verified 17TRACK URL. It never
publishes the merchant account link. A missing link or preview leaves delivery
pending. Add the verified URL through record_brickwith_shipping, then replay
the original event in Resend. Review pending rows with null provider_id against
current order status and provider logs. After 23 hours automatic sending stops
to avoid duplicates outside the provider's idempotency window. Resolve uncertain
sends manually before retrying. A later stage supersedes an older pending notice.

The supplier emails do not supply public tracking numbers or out-for-delivery
scans. Keep carrier checks separate. Delivery links use the standard instructions
page because purchase access keys are stored as hashes. Do not replace printed keys.
