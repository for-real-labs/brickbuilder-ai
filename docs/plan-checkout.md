# Plan checkout

Web plan selection opens `/checkout-plan?plan=builder` or `?plan=creator`.
The page uses the model checkout layout and shared `CheckoutPayment` component.
Guests create an account or sign in inline; email verification stays on the page,
and Google returns to the selected plan. Signed-in visitors go directly to payment.
There is no shipping, full-name, or delivery form. Stripe collects only necessary
payment information; the Payment Element uses minimal required billing address fields.
Card, Apple Pay and Google Pay follow the same configuration as model checkout.
Native iOS purchases continue using Apple.

The authenticated `/billing/checkout` endpoint accepts `ui_mode: elements`, uses
Stripe API `2026-09-30.endive`, and returns a session ID and client secret. Prices,
customer IDs, ownership metadata, and return URLs remain server-owned. Hosted
clients remain compatible. Existing subscriptions must be managed in Billing;
this page never creates a second subscription or redirects to hosted Stripe.
Session reuse requires matching plan and UI mode. Client secrets stay in memory,
are discarded when the account or plan changes, and are never persisted or tracked.
Completion returns to the existing `/billing` reconciliation and webhook flow.

# Example cards

The subscription popup shows eight-second, 360° rotations rendered from the saved LDraw
models. They start straight on and rotate counterclockwise. Each clip uses a square view, a `#f3ddd6` background, and a 640px H.264 MP4 at
30 fps. The first frame is the still poster for reduced-motion preferences or failed video loads.

Dimensions use rendered geometry bounds at 0.04 cm per LDraw unit, displayed as
W × D × H (X × Z × Y). Kit estimates use `getPrice.order_pricing.full_parts_cents`
and exclude shipping, tax, and member discounts.

| Model | Generation ID | Statistics verified |
| --- | --- | --- |
| Red Mustang | `84167665-0dc7-4088-a76f-96007dc98373` | December 17, 2026 |
| Lakehouse | `ae910b6e-6854-49a8-978b-1a50ec737eff` | December 17, 2026 |
| Tiger | `126a7995-3bfe-4744-8008-c9eb39d386f5` | November 4, 2026 |

## Promo access

The plans popup has a `promo` link below “Cancel anytime.” Signed-in users enter
codes through `/billing/promo`; the backend determines the user and billing mode.
The private `promocodes` table contains `code` and `type` (`builder` currently).
`friday13` grants the verified account email membership in `external_testers`.
Redemption is case-insensitive and repeat-safe, preserves spent credits, and
returns the activated wallet in the same response so plan, credits, and feature
access update immediately. The form is replaced by a confirmation and a
reduced-motion-aware confetti burst.

`promocodes.expires` is the exclusive redemption cutoff. `friday13` expires at
midnight November 16, 2026 in America/Chicago (the end of Sunday November 15).
`trial_duration_days` is 30. New redemptions set `external_testers.expires` to
30 days from redemption; a null tester expiry means permanent access. Existing
permanent testers are preserved. Repeat redemptions never extend a trial.
Expired trials lose their monthly allowance and paid features; purchased credits
remain. Trial dates appear in Billing and the plans popup, and Continue plan uses
the normal embedded plan checkout. Purchasing activates the paid subscription
immediately, using the existing credit-preservation rules. Existing paid
subscriptions retain their plan and billing on promo redemption.
The promo code and email are never included in promo analytics events.


## One-time credit checkout

Web Buy credits opens `/checkout-credits?amount=<integer cents>` and uses the same
embedded `CheckoutPayment` as plans. `/billing/credits/checkout` accepts
`ui_mode: elements`; the server still owns the rate, credit count and fulfillment.
The form requests no shipping information and returns to Billing for verified
payment reconciliation. Native Apple purchases are unchanged.
