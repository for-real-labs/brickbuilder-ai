# Order checkout

`/order` has two editable stages: Contact & delivery, and Payment.
Standard is the default where offered. The delivery country is part of the
address form, using Brickwith’s first/last name and address field order.
Address line 2 and State/Province are optional; no phone number is collected. The model preview stays visible above the form on mobile, with
only the price breakdown collapsible. Checkout previews hide ruler/explode controls.
It offers all 249 countries and regions listed in Brickwith’s checkout, verified
on October 9, 2026, with destination-specific shipping estimates. Kits are charged at full price without a launch discount.
The frontend/backend country snapshots are checked for parity by tests.

The delivery form shows the server's available shipping methods and prices for
the combined cart. The truck row displays the selected method's transit range.
The December 18, 2026 check used Brickwith's shipping_rules/find_list quote
service with a blank postal code for all 249 destinations at 16 g, 782.257 g
and 2,200 g. At 782.257 g, 152 destinations returned quotes and 18 offered Fast.
China and Hong Kong only offered Fast. The other 97 retain their previous
Standard estimates without a transit time. ZIP-specific availability can vary.

To refresh `backend/src/data/brickwith_fast_shipping.json`, start at 1 g of
parts in each Fast country, then quote the first whole gram above each returned
packed upper bound divided by 1.15 until Fast disappears. Use the Fast row's
upper bound, minimum billing weight and step in grams, plus weight price and
registration fee in USD cents. Compare results with shipping_cost. All current
bands exclude the lower bound, include the upper bound and have zero surcharge.
Select the band after adding 15% packaging, then apply the billing minimum and
round weight up to the billing step, if any. Round the final charge to cents.
Fast is omitted beyond the verified limit. No live supplier call or customer
address is needed to price a cart.

The server recalculates shipping from the purchased parts at session creation.
Stripe receives one shipping rate and the paid webhook stores the method in
`orders.shipping_info.shipping_method`. Legacy sessions have no recorded choice.
The owner email links only to each purchased model. It splits Stripe's combined
parts line in proportion to purchased catalog cost, assigning shared purchased
pieces in cart order for missing-parts purchases. Cumulative rounding keeps the
kit totals aligned with the payment. Shipping and postcards appear separately.

Sources: [Brickwith shipping policy](https://www.brickwith.com/en/about/help/article/shipping-and-delivery),
[Brickwith busy periods](https://www.brickwith.com/en/about/help/article/busy-periods-and-holidays-processing-updates),
and [China's 2027 public holidays](https://english.www.gov.cn/policies/latestreleases/202611/06/content_WS6aed74dcc6d00ca5f9a0e22e.html).

The order summary offers quantities from 1–99. Changing quantity refreshes the server quote using the combined parts and weight, including stock checks and one shipping estimate. Quantity is locked during payment; return to Contact & delivery to edit it. Multi-kit orders save a combined fulfillment CSV and record the model quantity in order shipping information.
Model data and quantity survive a reload; contact details and payment client secrets stay in memory.

Argentina orders require the recipient’s 11-digit CUIT or CUIL. Checkout links
to the official CUIL lookup. For fulfillment, read
`order_customs_ids.argentina_tax_id` for the paid order by joining
`orders.stripe_session_id` to `order_customs_ids.stripe_session_id` with
authorized database access. The ID stays out of Stripe and customer-facing
order data. Abandoned checkout IDs are removed after seven days.

## Stripe configuration

Set `VITE_STRIPE_PUBLISHABLE_KEY` on the frontend to enable payment on `/order`.
Use a `pk_test_...` key with the backend's test secret locally and a matching
`pk_live_...` key with `STRIPE_SECRET_KEY_LIVE` in production. Never put a secret
key in a `VITE_` variable. The backend still uses `SITE_URL` for the success URL.

With a publishable key, the backend creates a Checkout Session with
`ui_mode=custom`, and Stripe's Payment Element securely collects payment details.
`/order` always requests this embedded payment mode. Missing configuration or
payment initialization failures show a retryable error on the page, retaining
contact details. It never falls back to a separate hosted payment page.

Payment methods are determined by the Stripe account and customer eligibility.
Enable desired methods in Stripe's Dashboard. Apple Pay and Google Pay also
require HTTPS and the appropriate domain registration. The UI does not offer
unconfigured cryptocurrency, newsletter, or referral services.

Checkout computes the charged price from the stored model's parts list on the
server; it does not trust the amount supplied by the browser. The returned quote includes `order_pricing` in integer cents and updates the displayed total before payment. Catalog `total_price` remains the supplier cost, not a retail total. The address is validated on the backend and supplied through
`payment_intent_data.shipping`; the webhook reads that address from the expanded
PaymentIntent. This supports Brickwith entries omitted from Stripe’s address
selector without putting addresses in session metadata or analytics. Older
clients retain Stripe’s compatible address selector. Phone collection is disabled.
The existing
`checkout.session.completed` webhook and generation/cart/CSV metadata remain
in use for fulfillment.

## Validation

Run `npm --prefix frontend test`, `npm --prefix frontend run build`, and
`cd backend && uv run pytest tests/test_checkout_session.py`.
The checkout tests cover step navigation, missing price recovery, contact-data
retention during retries, payment readiness and terms gates, Stripe failures,
server pricing, authorization, and rejection of a hosted checkout response.

## Wallet choices

Payment methods appear as Card, Apple Pay, and Google Pay. Plan checkouts retain the top Back to plans navigation but omit the bottom back button next to Subscribe.

Apple Pay and Google Pay use a Checkout Express Checkout Element and the existing session confirmation and fulfillment path. Card wallets are suppressed in the Payment Element to avoid duplication. HTTPS, registered payment domains, and supported browsers/devices are required. Wallet availability follows Stripe readiness and availability-change events. Apple Pay uses the supported buy or subscribe button type (pay is not a valid Apple Pay type). The Express Checkout layout uses unlimited rows with no overflow menu, as Stripe disallows a positive maxRows with overflow set to never. Unavailable wallets remain disabled with an explanation; wallet loading failures are reported separately and do not block card payment. Card payment remains usable on local HTTP.

PayPal is omitted pending a separate PayPal integration: the current Stripe account is US based, while native Stripe PayPal processing supports European merchant accounts only (https://docs.stripe.com/payments/paypal). Do not enable the option without a real processing and fulfillment integration. Custom Checkout sessions restrict payment_method_types to card, which also covers Apple Pay and Google Pay, preventing unrelated installment methods from appearing.

Stripe.js v10 uses initCheckoutElementsSdk with ui_mode elements. Backend pins 2026-09-30.endive and uses allowed_payment_method_types for this mode and retains hosted, embedded, and custom compatibility for older clients.


## Instructions post card

Contact & delivery offers an unchecked `ship instructions post card` option.
The info button opens an accessible modal with the model name, its saved render
(or a fresh viewer capture), a theme based on the model’s subject, and a scannable
QR code linking to `https://brickbuilder.ai/instructions?id=<generation id>`.
When model data is available, the popup’s image area uses a transparent 3D viewer.
The model stays at the default print angle, and the viewer mounts only while the popup is open.

The landscape A6 preview uses the 1748 × 1240 print ratio on desktop and mobile. Fulfillment records the size as `6x4in`. If its model image is unavailable, the preview
shows that state rather than substituting another model.

The choice is sent as the boolean `shipInstructionsPostcard` in checkout creation.
Stripe metadata carries it through payment to the webhook, which saves
`instructions_postcard` and, when selected, `instructions_url` in the order’s
`shipping_info`. The owner notification itemizes the paid postcard.
Requests without a selection default to no postcard. Selecting it
adds a $4.99 USD line item once per order. Selection and preview analytics omit names,
contact details, and model images.

Postcard checks: `npm --prefix frontend test` and
`cd backend && uv run pytest tests/test_checkout_session.py tests/test_stripe_webhook.py`.
The frontend tests decode the rendered QR using an independent QR reader.

## Promotion codes

Physical-order sessions enable Stripe promotion codes. The payment step applies and
removes codes through Stripe, displays Stripe's returned total in both the payment
button and order summary, and blocks payment while the discount is changing.
Subscription and credit-pack checkout are unchanged. Member savings are already included in the kit line item. Shipping is a separate
Stripe shipping rate, so percentage promo discounts apply to model bricks only.

Live Stripe has the reusable `LINKEDIN` code backed by coupon
`brickbuilder_linkedin_20`: 20% off, forever, without expiration, a first-order
restriction, or a redemption limit. The coupon is not product-restricted in Stripe
because kit products are generated per order; code entry is enabled only in the
physical-order flow. Test-mode coupons must be configured separately.


## Paid plan savings and pricing

A verified active Creator subscription (Stripe or Apple) receives 20% off physical
LEGO® set bricks. Builder, legacy Master Builder, credit packs, guests, Free accounts
and developer access do not qualify. Cancellation at period
end keeps eligibility until the paid period ends; the existing paid-feature grace
policy applies. An entitlement lookup failure blocks a fresh quote rather than
silently charging a member full price.

`utils/order_pricing.py` owns the pricing policy. The regular price uses a 20% gross margin on catalog cost (`cost / 0.8`), rounded
up to whole cents. Creator pays 80% of the regular brick price, rounded half up
to cents. The discount rate comes from the verified
account’s active plan, including Apple subscriptions, never browser-supplied
plan claims. Supplier coupons are not assumed. Payment fees, postcard
costs and extra promotional discounts are outside this brick margin target.

Shipping is separate, has no added margin, and is excluded from the member discount.
US standard shipping uses direct Brickwith checkout quotes to the saved Chicago
destination, tested October 29, 2026. Prices interpolate between these measured
parts weights, rounding half up to cents:

| Parts weight | Standard shipping |
| --- | --- |
| 16 g | $4.08 |
| 160 g | $6.41 |
| 220 g | $7.21 |
| 550 g | $13.44 |
| 1.1 kg | $22.68 |
| 2.2 kg | $41.57 |
| 4.4 kg | $81.29 |

The two light samples used 100/1,000 medium-nougat 3673 pins (0.16 g each).
The remaining samples used 100/250/500/1,000/2,000 dark-tan 3001 bricks (2.2 g each).
Use exact catalog weights; the checkout rounds its displayed kg weight. Below
16 g, charge the smallest observed quote, $4.08. Above 4.4 kg, extrapolate the last
segment (about $18.05 per additional kg). These are estimates from one US
destination, not live carrier quotes; other ZIP codes and larger parcels may vary.

Other countries retain the previous two-month receipt calibration, matched by
supplier order ID with shared purchases counted once and cancelled purchases
excluded. Australia, Germany, Spain, the UK, Lithuania and Poland each have one
matched shipment; these use a $4 base plus a weight rate. Unmeasured countries
use the pooled receipt fit. US cart measurements do not establish international
rates. Recalibrate as more direct quotes become available, without committing
private addresses or order details.

The browser refreshes quotes when entering checkout, changing country or changing
identity. Cached catalog-only prices cannot be used as retail quotes. The server
rechecks the subscription and destination when creating payment. Legacy hosted
sessions without a supplied address are limited to the quoted US destination.
Modern on-page checkout still supports every listed destination.

Stripe receives the member price as the product's `unit_amount`, with a separate
fixed shipping rate. `allow_promotion_codes` remains enabled: a valid promo applies
on top of the member price without replacing member savings. The original regular
price and automatic savings remain visible when a promo is applied or removed.
Stripe session metadata records the regular brick price, membership savings and
quoted shipping for later reconciliation.

### Automatic instruction postcards

After applying migration `20261130020000_mypostcard_orders.sql`, set the Railway production backend secrets
`MYPOSTCARD_API_KEY`, `MYPOSTCARD_USERNAME`, `MYPOSTCARD_PASSWORD`
and `MYPOSTCARD_LINK_SECRET` (a stable random secret of at least 32 bytes).
Set `MYPOSTCARD_ENABLED=true` to start queuing new live, paid Stripe orders with the postcard option. The webhook verifies the selection and a positive post-discount amount on the Stripe postcard line item.
The worker requests an envelope with MyPostcard option `t6Ja0` on each submission. Live submissions use campaign 382 on BrickBuilder’s prepaid B2B account. The initial top-up covered 100 standard A6 postcards. MyPostcard accounts for the credit when it processes the API order. Sandbox submissions use campaign 377. If the supplier rejects a purchase, reconcile it against the B2B account before retrying. Retail checkout uses a separate balance. Keep the link secret stable across deployments.
Existing orders stay on their original fulfillment workflow.

The worker opens the paid order’s preview in headless Chromium, downloads its normal front export and decodes
the QR before sending the print file and delivery address. MyPostcard’s standard A6 image is 1748 × 1240 pixels.
The frontend renders at that size so the worker sends it without resizing or padding. The job ID and fixed $4 postcard cost are recorded on confirmation.
Parts fulfillment is tracked separately.

Check `orders.postcard_status` before fulfilling the kit. A null status uses manual postcard handling.
For `pending`, leave the postcard to the worker. For `sent`, use `postcard_job_id` as the supplier receipt.
For `review` or a stale `submitting` status, reconcile the provider’s order history, confirmation emails and
backend logs before taking further action. If a purchase is confirmed, save its job ID and mark the card sent.
Only after confirming no purchase occurred, reset the attempts to zero and status to pending on that order
to retry. Recording a job ID adds the $4 allowance once. Include it when recording the final combined kit cost.

### Owner failure alerts

Production sends operational alerts to `jake@brickbuilder.ai` using the backend’s `RESEND_API_KEY`.
Apply migration `20261130030000_owner_failure_alerts.sql` in the production database.
Subscribe the existing signed Stripe webhook to `payment_intent.payment_failed`, `charge.failed`,
`invoice.payment_failed`, and `checkout.session.async_payment_failed` alongside the successful-payment events.
Verified App Store renewal failures also generate alerts.

New generation failures, kit checkout errors, paid order processing errors and postcard failures feed the
owner email queue. The sender retries outstanding alerts. Replayed provider events reuse the original incident ID.
Postcard purchase and postage are tracked separately. The worker checks accepted jobs against MyPostcard’s
reported status every six hours and emails Jake about missing, failed or unrecognized statuses.
A supplier’s success status confirms the job exists. Physical delivery is visible only when the supplier reports it.
