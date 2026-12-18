"""Retail kit pricing, independent of catalog cost and Stripe promotions."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import json
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from . import billing

# Standard-shipping quotes to Chicago, Oct 29, 2026: (parts weight in grams, cents).
# Use exact SKU weights, not the checkout's rounded kg display (100 pins = 16g).
US_SHIPPING_QUOTES = ((16, 408), (160, 641), (220, 721), (550, 1344),
                      (1100, 2268), (2200, 4157), (4400, 8129))
# Other destinations retain receipt-based estimates from Aug 29–Oct 29, 2026.
SHIPPING_RATES = {
    'AU': (400, 1583), 'DE': (400, 1601),
    'ES': (400, 1746), 'GB': (400, 842), 'LT': (400, 1975),
    'PL': (400, 2505),
}
DEFAULT_SHIPPING_RATE = (348, 2037)
COUNTRY_CODES = {row['code'] for row in json.loads(
    (Path(__file__).resolve().parents[1] / 'data/shipping_countries.json').read_text())}
FAST_RATES = json.loads(
    (Path(__file__).resolve().parents[1] / 'data/brickwith_fast_shipping.json').read_text())
FAST_ONLY = {'CN', 'HK'}
ShippingMethod = Literal['standard', 'fast']
CREATOR_DISCOUNT_PERCENT = 20
TARGET_BRICK_MARGIN = Decimal('0.20')


class OrderPricing(BaseModel):
    full_parts_cents: int
    parts_cents: int
    shipping_cents: int
    member_discount_cents: int
    member_discount_percent: int
    full_total_cents: int
    total_cents: int
    shipping_country: str
    shipping_estimated: bool = True
    shipping_method: ShippingMethod
    shipping_options: dict[ShippingMethod, int]

    def with_shipping(self, method: ShippingMethod):
        if method not in self.shipping_options:
            raise HTTPException(409, 'Shipping method unavailable. Refresh your quote.')
        cents = self.shipping_options[method]
        return self.model_copy(update={
            'shipping_method': method, 'shipping_cents': cents,
            'total_cents': self.parts_cents + cents, 'full_total_cents': self.full_parts_cents + cents,
        })


async def get_member_discount_percent(identity: dict) -> int:
    # Free-feature rollouts, purchased credits and developer access do not
    # constitute a paid subscription. Read the account owned by the token.
    if (not identity.get('authenticated') or identity.get('is_anonymous')
            or identity.get('is_developer')):
        return 0
    row = await billing.wallet(billing.account_id(identity))
    if not billing.has_paid_features(row):
        return 0
    return CREATOR_DISCOUNT_PERCENT if billing.effective_plan(row) == 'creator' else 0


def _shipping_cents(weight: Decimal, country: str) -> int:
    if country == 'US':
        grams = weight * 1000
        if grams <= US_SHIPPING_QUOTES[0][0]:
            return US_SHIPPING_QUOTES[0][1]
        # Interpolate measured quotes; above 4.4 kg extend the last segment.
        for (low_weight, low_cost), (high_weight, high_cost) in zip(US_SHIPPING_QUOTES, US_SHIPPING_QUOTES[1:]):
            if grams <= high_weight:
                break
        cents = low_cost + (grams - low_weight) * (high_cost - low_cost) / (high_weight - low_weight)
    else:
        base, per_kg = SHIPPING_RATES.get(country, DEFAULT_SHIPPING_RATE)
        cents = Decimal(base) + weight * per_kg
    return int(cents.to_integral_value(rounding=ROUND_HALF_UP))


def shipping_options(weight: Decimal, country: str) -> dict[ShippingMethod, int]:
    options = {} if country in FAST_ONLY else {'standard': _shipping_cents(weight, country)}
    # Brickwith's Dec 18, 2026 quote service adds 15% packaging before band selection.
    grams = weight * 1150
    for band in FAST_RATES.get(country, ()):
        if 0 < grams <= band['max_g']:
            billed = max(grams, Decimal(band.get('min_g', 0)))
            if step := band.get('step_g'):
                billed = (billed / step).to_integral_value(rounding=ROUND_CEILING) * step
            cents = band['fee_cents'] + billed * band['cents_per_kg'] / 1000
            options['fast'] = int(cents.to_integral_value(rounding=ROUND_HALF_UP))
            break
    return options


def price_order(cost: float, weight: float, country: str = 'US', *, member_discount_percent: int = 0) -> OrderPricing:
    if type(member_discount_percent) is not int or member_discount_percent not in (0, CREATOR_DISCOUNT_PERCENT):
        raise HTTPException(400, 'Invalid member discount')
    cost, weight = Decimal(str(cost)), Decimal(str(weight))
    if not cost.is_finite() or cost <= 0 or not weight.is_finite() or weight < 0:
        raise HTTPException(400, 'Kit pricing is unavailable')
    if country not in COUNTRY_CODES:
        raise HTTPException(400, 'Unsupported shipping country')
    # Apply the retail margin once; the 20% member discount removes it.
    # Supplier coupons are not assumed: fulfillment savings vary per purchase.
    full_parts = int((cost * 100 / (1 - TARGET_BRICK_MARGIN)).to_integral_value(rounding=ROUND_CEILING))
    multiplier = Decimal(100 - member_discount_percent) / 100
    parts = int((Decimal(full_parts) * multiplier).to_integral_value(rounding=ROUND_HALF_UP))
    options = shipping_options(weight, country)
    if not options:
        raise HTTPException(422, 'No shipping method available for this weight and destination.')
    method = next(iter(options))
    shipping = options[method]
    return OrderPricing(shipping_method=method, shipping_options=options,
        full_parts_cents=full_parts, parts_cents=parts, shipping_cents=shipping,
        member_discount_cents=full_parts-parts, member_discount_percent=member_discount_percent,
        full_total_cents=full_parts+shipping, total_cents=parts+shipping, shipping_country=country)
